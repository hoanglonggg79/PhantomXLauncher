from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import time
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, Optional

import requests
from loguru import logger

from minecraft_launcher_lib.command import get_library_path
from minecraft_launcher_lib.install import get_natives, parse_rule_list
from sidecar.services.instances import get_instance, preparation, resolve_launch_version, incomplete_marker
from sidecar.services.tasks import TaskCancelled, TaskContext
from sidecar.utils import file_ops, path_resolver

MOJANG_MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
# Asset object base — honours the same mirror override as the installer
# (scr/downloads.py: ASSET_MIRROR / PHANTOMX_ASSET_MIRROR) so repair downloads from
# the same source the install used.
_ASSET_MIRROR = os.environ.get("PHANTOMX_ASSET_MIRROR", "").strip().rstrip("/")
ASSETS_BASE = f"{_ASSET_MIRROR}/assets" if _ASSET_MIRROR else "https://resources.download.minecraft.net"
MAX_WORKERS = 6


def sha1_file(path: Path) -> str:
    """Compute SHA-1 hash of a file efficiently using 64KB chunks."""
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _child(root: Path, name: str) -> Path:
    path = root / name
    if not path.resolve().is_relative_to(root.resolve()) or path == root:
        raise RuntimeError(f'Đường dẫn file Minecraft không hợp lệ: {name}')
    return path


def _healthy(path: Path, meta: dict, deep: bool) -> bool:
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        return False
    expected = meta.get('size')
    if (expected is None and not size) or (expected is not None and size != expected):
        return False
    if deep and meta.get('sha1'):
        return sha1_file(path) == meta['sha1'].lower()
    if deep and meta.get('checksums'):
        return sha1_file(path) in meta['checksums']
    if deep and meta.get('loader_jar'):
        # Some loader repositories publish no checksum. At least reject HTML,
        # truncated archives and damaged ZIP members before replacing the JAR.
        try:
            with zipfile.ZipFile(path) as jar:
                return bool(jar.filelist) and jar.testzip() is None
        except (zipfile.BadZipFile, zlib.error, EOFError):
            return False
    return True


def _loader_artifact(lib: dict) -> dict:
    """Resolve explicit Forge artifacts and Fabric/Quilt Maven coordinates."""
    artifact = lib.get('downloads', {}).get('artifact') or {}
    relative = artifact.get('path')
    if not relative:
        name = lib.get('name', '')
        if not isinstance(name, str) or not re.fullmatch(r'[\w.-]+(?::[\w.+-]+){2,3}(?:@[\w.-]+)?', name):
            raise RuntimeError(f'Tọa độ Maven không hợp lệ: {name}')
        relative = Path(get_library_path(name, '')).relative_to('libraries').as_posix()
    # An explicitly empty URL denotes an installer-generated file (e.g. Forge patches).
    url = artifact.get('url')
    if url is None:
        repo = lib.get('url', 'https://libraries.minecraft.net')
        url = f"{repo.rstrip('/')}/{relative}" if repo else ''
    checksums = lib.get('checksums') or []
    legacy_sha1 = [value.lower() for value in checksums if isinstance(value, str)
                   and re.fullmatch('[a-fA-F0-9]{40}', value)]
    return {**artifact, 'path': relative, 'url': url,
            'size': artifact.get('size', lib.get('size')),
            'sha1': artifact.get('sha1') or lib.get('sha1'), 'checksums': legacy_sha1,
            'loader_jar': relative.lower().endswith('.jar')}


def _restore(ctx: TaskContext, path: Path, meta: dict) -> None:
    """Keep the previous file until the complete replacement passes verification."""
    if not meta.get('url'):
        raise RuntimeError(f"Thiếu URL tải {path.name}")
    url = meta['url']
    if _ASSET_MIRROR and url.startswith('https://libraries.minecraft.net/'):
        url = url.replace('https://libraries.minecraft.net/', f'{_ASSET_MIRROR}/maven/', 1)
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        ctx.check_cancelled()
        tmp = None
        try:
            with requests.get(url, timeout=20, stream=True) as r:
                if r.status_code != 200:
                    raise OSError(f'HTTP {r.status_code}')
                with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
                    tmp = Path(f.name)
                    for chunk in r.iter_content(chunk_size=65536):
                        ctx.check_cancelled()
                        f.write(chunk)
            if not _healthy(tmp, meta, True):
                raise OSError('Sai kích thước, SHA-1 hoặc cấu trúc JAR')
            ctx.check_cancelled()
            tmp.replace(path)
            return
        except (OSError, requests.RequestException) as exc:
            if attempt == 2:
                raise RuntimeError(f"Không thể khôi phục {path.name}: {exc}") from exc
            time.sleep(0.5)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)


def _metadata(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def _version(ctx, path, version, deep):
    def valid(data):
        return (data.get('id') == version and isinstance(data.get('downloads'), dict)
                and isinstance(data['downloads'].get('client'), dict) and data['downloads']['client'].get('url')
                and isinstance(data.get('libraries'), list)
                and ('assets' not in data or data.get('assetIndex')))

    data = _metadata(path)
    if not deep and valid(data):
        return data, 0
    try:
        with requests.get(MOJANG_MANIFEST, timeout=10) as r:
            r.raise_for_status()
            info = next(v for v in r.json()['versions'] if v['id'] == version)
    except (requests.RequestException, ValueError, KeyError, StopIteration) as exc:
        if not valid(data):
            raise RuntimeError(f'Không thể lấy thông tin Minecraft {version} từ Mojang.') from exc
        ctx.log('Không lấy được manifest Mojang, dùng thông tin phiên bản cục bộ.', level='warning')
        return data, 0
    if valid(data) and _healthy(path, info, True):
        return data, 0
    _restore(ctx, path, info)
    data = _metadata(path)
    if not valid(data):
        raise RuntimeError(f'File {path.name} không hợp lệ.')
    return data, 1


def verify_and_repair(ctx: TaskContext, instance_name: str) -> Dict[str, Any]:
    inst = get_instance(instance_name)
    with preparation(inst):
        return check_files(ctx, inst, deep=True)


def check_files(ctx: TaskContext, inst, *, deep: bool = False) -> Dict[str, Any]:
    marker = incomplete_marker(inst)
    try:
        result = _check_files(ctx, inst, deep=deep)
        ctx.check_cancelled()
    except TaskCancelled:
        raise
    except Exception:
        try:
            marker.touch()
        except OSError as exc:
            logger.error(f'Không thể đánh dấu cài đặt chưa hoàn tất: {exc}')
        raise
    marker.unlink(missing_ok=True)
    ctx.log(f"Kiểm tra hoàn tất trong {result['elapsed']}s. Đã khôi phục {result['restored']} file.")
    return result


def _check_files(ctx: TaskContext, inst, *, deep: bool) -> Dict[str, Any]:
    """Play uses local metadata and sizes. Explicit Repair also checks SHA-1."""
    start_time = time.monotonic()
    game_dir = Path(inst.game_dir)
    mc_ver = inst.version_id

    ctx.log(f"Bắt đầu kiểm tra toàn vẹn cho '{inst.name}' (phiên bản: {mc_ver})")
    ctx.mark_stage('Kiểm tra file Minecraft')
    if deep:
        ctx.progress(1, 4, 'Kiểm tra phiên bản Minecraft...')

    summary = {
        "instance": inst.name,
        "version": mc_ver,
        "scanned_jar": 0,
        "scanned_libs": 0,
        "scanned_loader_libs": 0,
        "scanned_assets": 0,
        "restored_jar": 0,
        "restored_libs": 0,
        "restored_assets": 0,
        "rebuilt_natives": False,
        "elapsed": 0.0,
    }

    if not mc_ver or Path(mc_ver).name != mc_ver or mc_ver == '..':
        raise RuntimeError('Mã phiên bản Minecraft không hợp lệ.')
    ver_dir = _child(game_dir / 'versions', mc_ver)
    data, summary['restored_json'] = _version(ctx, ver_dir / f'{mc_ver}.json', mc_ver, deep)
    launch_id = resolve_launch_version(inst)
    if inst.loader != 'vanilla' and launch_id == mc_ver:
        raise RuntimeError(f'Thiếu cấu hình {inst.loader}. Chọn Tiếp tục cài đặt trên thẻ instance.')

    pending = {}
    natives = []

    def scan(path, meta, kind):
        ctx.check_cancelled()
        summary[f'scanned_{kind}'] += 1
        if not _healthy(path, meta, deep):
            if meta.get('loader_jar') and not meta.get('url'):
                raise RuntimeError(f'{inst.loader}: {path.name} bị thiếu hoặc hỏng. Chọn Tiếp tục cài đặt để tạo lại thư viện.')
            pending[path] = (meta, kind)

    scan(ver_dir / f'{mc_ver}.jar', data['downloads']['client'], 'jar')
    lib_dir = game_dir / 'libraries'
    loader_libs = []
    if launch_id != mc_ver:
        profile = _metadata(game_dir / 'versions' / launch_id / f'{launch_id}.json')
        loader_libs = profile.get('libraries')
        if not isinstance(loader_libs, list) or not loader_libs:
            raise RuntimeError(f'Cấu hình {launch_id} thiếu danh sách thư viện. Chọn Tiếp tục cài đặt.')
    seen_libs = {}
    for position, lib in enumerate(loader_libs + data['libraries']):
        is_loader = position < len(loader_libs)
        if 'rules' in lib and not parse_rule_list(lib['rules'], {}):
            continue
        downloads = lib.get('downloads', {})
        artifact = downloads.get('artifact')
        if is_loader and (artifact or not downloads.get('classifiers')):
            artifact = _loader_artifact(lib)
        if artifact and artifact.get('path'):
            path = _child(lib_dir, artifact['path'])
            if path not in seen_libs:
                seen_libs[path] = artifact
                if is_loader:
                    summary['scanned_loader_libs'] += 1
            else:
                # Keep the loader repository but retain stronger inherited metadata.
                previous = seen_libs[path]
                for key in ('sha1', 'size'):
                    if previous.get(key) is None and artifact.get(key) is not None:
                        previous[key] = artifact[key]
        native = get_natives(lib) if 'natives' in lib else ''
        if native:
            meta = downloads.get('classifiers', {}).get(native)
            if is_loader and lib.get('name'):
                name, _, extension = lib['name'].partition('@')
                meta = _loader_artifact({'name': f'{name}:{native}@{extension or "jar"}',
                                         'url': lib.get('url', 'https://libraries.minecraft.net'),
                                         'downloads': {'artifact': meta or {}}})
            if not meta:
                raise RuntimeError(f"Thiếu thông tin thư viện native {native}: {lib.get('name')}")
            archive = _child(lib_dir, meta['path'])
            scan(archive, meta, 'libs')
            natives.append((archive, tuple(lib.get('extract', {}).get('exclude', []))))

    for path, artifact in seen_libs.items():
        scan(path, artifact, 'libs')
    if loader_libs:
        ctx.log(f"Đã kiểm tra {summary['scanned_loader_libs']} thư viện của {launch_id}.")

    if deep:
        ctx.progress(2, 4, 'Kiểm tra tài nguyên...')
    index = data.get('assetIndex')
    if index:
        index_file = _child(game_dir / 'assets' / 'indexes', f"{index['id']}.json")
        objects = _metadata(index_file).get('objects')
        if not isinstance(objects, dict) or not _healthy(index_file, index, True):
            _restore(ctx, index_file, index)
            summary['restored_assets'] += 1
            objects = _metadata(index_file).get('objects')
        if not isinstance(objects, dict) or not objects:
            raise RuntimeError(f'Danh sách tài nguyên {index_file.name} không hợp lệ.')
        seen = set()
        for position, obj in enumerate(objects.values(), 1):
            if deep and position % 250 == 0:
                ctx.progress(2, 4, f'Kiểm tra tài nguyên ({position}/{len(objects)})')
            h = obj['hash']
            if not re.fullmatch('[a-f0-9]{40}', h):
                raise RuntimeError(f'Mã tài nguyên không hợp lệ trong {index_file.name}.')
            if h in seen:
                continue
            seen.add(h)
            path = game_dir / 'assets' / 'objects' / h[:2] / h
            scan(path, {'size': obj.get('size'), 'sha1': h, 'url': f'{ASSETS_BASE}/{h[:2]}/{h}'}, 'assets')
    log_config = data.get('logging', {}).get('client', {}).get('file')
    if log_config:
        scan(_child(game_dir / 'assets' / 'log_configs', log_config['id']), log_config, 'assets')

    if pending:
        ctx.log(f'Cần khôi phục {len(pending)} file Minecraft.')
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            futures = {pool.submit(_restore, ctx, path, meta): kind for path, (meta, kind) in pending.items()}
            try:
                for count, future in enumerate(as_completed(futures), 1):
                    ctx.check_cancelled()
                    future.result()
                    summary[f'restored_{futures[future]}'] += 1
                    if deep and (count % 25 == 0 or count == len(pending)):
                        ctx.progress(3, 4, f'Khôi phục file ({count}/{len(pending)})')
            finally:
                for future in futures:
                    future.cancel()

    native_dir = game_dir / 'versions' / launch_id / 'natives'
    for archive, excluded in natives:
        ctx.check_cancelled()
        with zipfile.ZipFile(archive) as zf:
            for entry in zf.infolist():
                if entry.is_dir() or entry.filename.startswith(excluded):
                    continue
                if not entry.filename.lower().endswith(('.dll', '.so', '.dylib', '.jnilib')):
                    continue
                if deep or archive in pending or not _healthy(native_dir / entry.filename, {'size': entry.file_size}, False):
                    zf.extract(entry, native_dir)
                    summary['rebuilt_natives'] = True

    summary['restored'] = sum(v for k, v in summary.items() if k.startswith('restored_'))
    summary['elapsed'] = round(time.monotonic() - start_time, 2)
    if deep:
        ctx.progress(4, 4, 'Hoàn tất kiểm tra!')
    return summary


# ── Crash Log Analyzer (80/20 Rule Regex Pattern Matching) ───────────────────


def analyze_latest_crash(instance_name: str) -> Dict[str, Any]:
    """Classify the newest readable session log or crash report."""
    inst = get_instance(instance_name)
    game_dir = Path(inst.game_dir)

    crash_dir = game_dir / "crash-reports"
    latest_log = game_dir / "logs" / "latest.log"

    target_log: Optional[Path] = None

    newest = -1
    for candidate in [*crash_dir.glob('crash-*.txt'), latest_log]:
        try:
            if not candidate.is_file():
                continue
            modified = candidate.stat().st_mtime_ns
        except OSError as exc:
            logger.warning(f'Cannot inspect {candidate}: {exc}')
            continue
        if modified > newest:
            target_log, newest = candidate, modified

    if target_log is None:
        return {
            "has_crash": False,
            "source_file": "None",
            "full_path": "",
            "category": "none",
            "title": "Chưa có dữ liệu Crash",
            "suggestion": "Không tìm thấy file crash-reports hoặc latest.log trong thư mục instance.",
            "matched_detail": "",
            "raw_snippet": "",
            "full_log": "",
        }

    # Crash reports usually put the cause first; latest.log ends with the current session's failure.
    window = 1024 * 1024
    try:
        with target_log.open('rb') as stream:
            size = stream.seek(0, os.SEEK_END)
            if target_log.parent == crash_dir and size > 2 * window:
                stream.seek(0)
                head = stream.read(window) + b'\n...\n'
                stream.seek(-window, os.SEEK_END)
            else:
                head = b''
                stream.seek(max(0, size - 2 * window))
            content = (head + stream.read(2 * window)).decode('utf-8', errors='replace')
    except OSError as e:
        return {
            "has_crash": False,
            "source_file": target_log.name,
            "full_path": str(target_log),
            "category": "unknown",
            "title": "Không thể đọc file log",
            "suggestion": f"Lỗi đọc file: {e}",
            "matched_detail": "",
            "raw_snippet": "",
            "full_log": "",
        }

    if target_log.parent == crash_dir:
        # Keep the exception at the top even when the mod list spans megabytes.
        full_log_capped = content if len(content) <= 60000 else content[:30000] + '\n...\n' + content[-29995:]
        snippet = '\n'.join(full_log_capped.splitlines()[:150])
    else:
        full_log_capped = content[-60000:]
        snippet = '\n'.join(full_log_capped.splitlines()[-150:])

    # 1. Out of Memory (OOM)
    heap_error = 'java.lang.OutOfMemoryError' in content
    native_error = 'There is insufficient memory for the Java Runtime Environment' in content
    if heap_error or native_error:
        return {
            "has_crash": True,
            "source_file": target_log.name,
            "full_path": str(target_log),
            "category": "oom",
            "title": "Thiếu bộ nhớ RAM (Out of Memory)",
            "suggestion": ("Hệ thống không đủ bộ nhớ cho Java. Hãy đóng ứng dụng khác hoặc giảm mức RAM cấp cho Minecraft."
                           if native_error else "Kiểm tra mức RAM cấp cho JVM trong Cài đặt → Bộ nhớ và số lượng mod đang dùng."),
            "matched_detail": ("There is insufficient memory for the Java Runtime Environment"
                               if native_error else "java.lang.OutOfMemoryError"),
            "raw_snippet": snippet,
            "full_log": full_log_capped,
        }

    # A loader can wrap a Java error. Read the required major, not the runtime's maximum.
    java_match = re.search(r'UnsupportedClassVersionError|has been compiled by a more recent version of the Java Runtime', content)

    # 2. Mod Conflicts / Missing Dependencies
    # Fabric / Forge / NeoForge common missing dependency patterns
    mod_match = re.search(
        r"(?:Missing or unsupported mandatory dependencies|Mod '[^'\r\n]+'(?: \([^\r\n)]*\))?(?: [\w.+-]+)? requires|Incompatible mod set|Incompatible mods found)[^\r\n]{0,300}",
        content,
        re.IGNORECASE,
    )
    if mod_match and not java_match:
        matched_text = mod_match.group(0).strip()
        return {
            "has_crash": True,
            "source_file": target_log.name,
            "full_path": str(target_log),
            "category": "mod_conflict",
            "title": "Xung đột hoặc thiếu Mod (Missing Dependencies)",
            "suggestion": "Trò chơi bị crash do thiếu mod phụ thuộc bắt buộc (ví dụ: Fabric API, Architectury, Cloth Config) hoặc hai mod không tương thích với nhau. Hãy kiểm tra các mod được liệt kê trong thông tin chi tiết.",
            "matched_detail": matched_text[:300],
            "raw_snippet": snippet,
            "full_log": full_log_capped,
        }

    # 3. Java Runtime Mismatch
    if java_match:
        context = content[java_match.start():java_match.start() + 2048]
        detail = context[:300].splitlines()[0]
        required = re.search(r'class file version (\d{2,3})\.0', context)
        suggested_java = 'bản Java theo yêu cầu của Minecraft và mod'
        if required and int(required[1]) >= 52:
            suggested_java = f'Java {int(required[1]) - 44} trở lên'

        return {
            "has_crash": True,
            "source_file": target_log.name,
            "full_path": str(target_log),
            "category": "java_mismatch",
            "title": "Sai phiên bản Java (Java Runtime Mismatch)",
            "suggestion": f"Phiên bản Java đang dùng không tương thích với Minecraft hoặc Mod hiện tại. Khuyến nghị sử dụng: {suggested_java}. Bạn có thể vào Cài đặt -> Java Runtime để tải và đổi bản Java tương ứng.",
            "matched_detail": detail,
            "raw_snippet": snippet,
            "full_log": full_log_capped,
        }

    # 4. Fallback / Other Errors
    has_error_lines = target_log.parent == crash_dir or any(
        err in content
        for err in ("FATAL", "Exception in thread", "Crash Report UUID", "Minecraft has crashed", "net.fabricmc.loader.impl.FormattedException:")
    )
    return {
        "has_crash": has_error_lines,
        "source_file": target_log.name,
        "full_path": str(target_log),
        "category": "unknown" if has_error_lines else "none",
        "title": "Lỗi không xác định" if has_error_lines else "Log bình thường",
        "suggestion": ("Chưa xác định được nguyên nhân. Hãy xem đoạn log bên dưới hoặc gửi cho đội ngũ hỗ trợ."
                       if has_error_lines else "Không tìm thấy dấu hiệu crash trong log này."),
        "matched_detail": "",
        "raw_snippet": snippet,
        "full_log": full_log_capped,
    }


# ── Clean Cache & Reset Options ──────────────────────────────────────────────


def reset_options(instance_name: str) -> Dict[str, Any]:
    """
    Backs up options.txt to options.txt.bak and resets options.txt
    to vanilla defaults to fix graphic/display driver crash issues.
    """
    inst = get_instance(instance_name)
    with preparation(inst):
        return _reset_options(inst)


def _reset_options(inst) -> Dict[str, Any]:
    game_dir = Path(inst.game_dir)
    options_file = game_dir / "options.txt"
    bak_file = game_dir / "options.txt.bak"

    if options_file.exists():
        try:
            shutil.copy2(options_file, bak_file)
        except OSError as exc:
            raise RuntimeError(f"Không thể sao lưu options.txt: {exc}") from exc

    default_options = (
        "version:3465\n"
        "fov:0.0\n"
        "gamma:1.0\n"
        "renderDistance:8\n"
        "simulationDistance:8\n"
        "guiScale:0\n"
        "soundCategory_master:1.0\n"
        "soundCategory_music:0.7\n"
        "fullscreen:false\n"
        "vsync:true\n"
        "pauseOnLostFocus:true\n"
    )

    res = file_ops.safe_write_text(options_file, default_options)
    if not res.ok:
        raise RuntimeError(f"Không thể ghi options.txt: {res.error}")
    return {
        "success": res.ok,
        "instance": inst.name,
        "path": str(options_file),
        "backup": str(bak_file) if bak_file.exists() else None,
        "message": "Đã khôi phục options.txt về mặc định thành công!",
    }


def clean_cache() -> Dict[str, Any]:
    """
    Cleans temp folders, .tmp download chunks, and cached logs
    under %LOCALAPPDATA% (or portable data directory).
    """
    base_dir = path_resolver.get_base_dir()
    cleaned_items = 0
    cleaned_bytes = 0
    failed_items = 0

    cache_dirs = [
        base_dir / "cache",
        base_dir / ".tmp",
    ]

    for cdir in cache_dirs:
        if cdir.exists():
            for item in cdir.glob("**/*"):
                if item.is_file():
                    try:
                        size = item.stat().st_size
                        item.unlink(missing_ok=True)
                        cleaned_items += 1
                        cleaned_bytes += size
                    except OSError as exc:
                        failed_items += 1
                        logger.warning(f'Cannot remove {item}: {exc}')

    # Also clean .tmp_dl or .tmp files in instances/
    inst_dir = path_resolver.get_instances_dir()
    if inst_dir.exists():
        # Avoid active writes and unrelated names such as world.tmp.backup.
        cutoff = time.time() - 86400
        for tmp_file in inst_dir.glob("**/*.tmp*"):
            if tmp_file.suffix.lower() in ('.tmp', '.tmp_dl') and tmp_file.is_file():
                try:
                    stat = tmp_file.stat()
                    if stat.st_mtime > cutoff:
                        continue
                    size = stat.st_size
                    tmp_file.unlink(missing_ok=True)
                    cleaned_items += 1
                    cleaned_bytes += size
                except OSError as exc:
                    failed_items += 1
                    logger.warning(f'Cannot remove {tmp_file}: {exc}')

    return {
        "cleaned_items": cleaned_items,
        "failed_items": failed_items,
        "cleaned_bytes": cleaned_bytes,
        "cleaned_mb": round(cleaned_bytes / (1024 * 1024), 2),
        "message": f"Đã dọn dẹp {cleaned_items} file tạm ({round(cleaned_bytes / (1024 * 1024), 2)} MB)"
                   + (f'. Không xóa được {failed_items} file.' if failed_items else ''),
    }
