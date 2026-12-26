from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from urllib3.exceptions import HTTPError as StreamError
from loguru import logger

from sidecar.utils.file_ops import safe_write_text

MCL_DOWNLOAD_WORKERS = 8
MCL_DOWNLOAD_RETRIES = 4
MCL_DOWNLOAD_TIMEOUT = 30
MCL_CONNECT_TIMEOUT = 10
INSTALL_ATTEMPTS = 3

_download_session_local = threading.local()


def _download_session() -> requests.Session:
    session = getattr(_download_session_local, "session", None)
    if session is not None:
        return session

    session = requests.Session()
    adapter = HTTPAdapter(
        pool_connections=MCL_DOWNLOAD_WORKERS,
        pool_maxsize=MCL_DOWNLOAD_WORKERS * 4,
        max_retries=Retry(
            total=2,
            backoff_factor=0.5,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset(["GET"]),
        ),
    )
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    _download_session_local.session = session
    return session

MOJANG_MANIFEST_SOURCES = [
    "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json",
    "https://bmclapi2.bangbang93.com/mc/game/version_manifest_v2.json",
    "https://launchermeta.mojang.com/mc/game/version_manifest_v2.json",
]
MANIFEST_PATH_SUFFIX = "/mc/game/version_manifest_v2.json"
LEGACY_MANIFEST_HOST = "launchermeta.mojang.com"
CURRENT_MANIFEST_HOST = "piston-meta.mojang.com"
MANIFEST_ATTEMPTS = 2

ASSET_MIRROR = os.environ.get("PHANTOMX_ASSET_MIRROR", "").strip().rstrip("/")

MOJANG_UNREACHABLE_HINT = (
    "Không thể kết nối tới máy chủ của Mojang. Kiểm tra kết nối mạng, "
    "proxy/VPN hoặc phần mềm diệt virus đang chặn truy cập."
)

_mcll_resilience_applied = False


def _is_manifest_url(url: str) -> bool:
    return str(url).split("?")[0].endswith(MANIFEST_PATH_SUFFIX)


def _manifest_source_chain(url: str) -> list:
    if not _is_manifest_url(url):
        if LEGACY_MANIFEST_HOST in url:
            return [url.replace(LEGACY_MANIFEST_HOST, CURRENT_MANIFEST_HOST), url]
        return [url]
    ordered = list(MOJANG_MANIFEST_SOURCES)
    if url in ordered and LEGACY_MANIFEST_HOST not in url:
        ordered.remove(url)
        ordered.insert(0, url)
    return ordered


def _get_with_source_chain(url: str, attempts: int = MANIFEST_ATTEMPTS):
    last_error: Optional[BaseException] = None
    for source in _manifest_source_chain(url):
        for attempt in range(1, attempts + 1):
            try:
                response = _download_session().get(
                    source,
                    headers={"user-agent": "PhantomX-Sidecar/1.0"},
                    timeout=(MCL_CONNECT_TIMEOUT, MCL_DOWNLOAD_TIMEOUT),
                )
                if response.status_code == 200:
                    if source != url:
                        logger.info(f"Manifest served by fallback source: {source}")
                    return response
                last_error = RuntimeError(f"HTTP {response.status_code} from {source}")
            except requests.RequestException as exc:
                last_error = exc
            if attempt < attempts:
                time.sleep(min(0.5 * (2 ** (attempt - 1)), 3.0))
        logger.debug(f"Manifest source failed: {source} ({last_error})")

    raise requests.exceptions.ConnectionError(
        f"Không thể tải {url} từ bất kỳ nguồn nào (lỗi cuối: {last_error})"
    )


def _fetch_manifest() -> Optional[dict]:
    try:
        return _get_with_source_chain(MOJANG_MANIFEST_SOURCES[0]).json()
    except requests.RequestException as exc:
        logger.error(f"Mojang version manifest unavailable: {exc}")
        return None


def _apply_asset_mirror(data: dict) -> dict:
    if not ASSET_MIRROR:
        return data
    try:
        text = json.dumps(data)
        for original, mirrored in (
            ("https://resources.download.minecraft.net", f"{ASSET_MIRROR}/assets"),
            ("https://libraries.minecraft.net", f"{ASSET_MIRROR}/maven"),
        ):
            text = text.replace(original, mirrored)
        return json.loads(text)
    except ValueError as exc:
        logger.warning(f"Could not rewrite URLs onto asset mirror: {exc}")
        return data


def ensure_version_json(version_id: str, game_dir: str, _depth: int = 0) -> Optional[Path]:
    target = Path(game_dir) / "versions" / version_id / f"{version_id}.json"

    if target.is_file():
        try:
            cached = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and cached.get("id") == version_id:
                return target
        except ValueError:
            logger.warning(f"Version JSON unreadable, re-downloading: {target}")

    manifest = _fetch_manifest()
    if manifest is None:
        return None

    entry = next(
        (v for v in manifest.get("versions", []) if v.get("id") == version_id), None
    )
    if entry is None:
        logger.error(f"Version '{version_id}' not present in the Mojang manifest")
        return None

    data = None
    for candidate in (
        entry.get("url"),
        f"https://bmclapi2.bangbang93.com/version/{version_id}/json",
    ):
        if not candidate:
            continue
        try:
            payload = _get_with_source_chain(candidate).json()
            if isinstance(payload, dict) and payload.get("id") == version_id:
                data = payload
                break
        except requests.RequestException as exc:
            logger.debug(f"Version JSON source failed: {candidate} ({exc})")
    if data is None:
        logger.error(f"Could not download a valid version JSON for {version_id}")
        return None

    parent = data.get("inheritsFrom")
    if parent and _depth < 4:
        ensure_version_json(str(parent), game_dir, _depth + 1)

    try:
        safe_write_text(target, json.dumps(_apply_asset_mirror(data), ensure_ascii=False)).unwrap()
    except OSError as exc:
        logger.error(f"Could not write version JSON {target}: {exc}")
        return None

    logger.info(f"Version JSON ready: {target}")
    return target


def _resilient_download_file(
    url: str,
    path: str,
    callback: Optional[dict] = None,
    sha1: Optional[str] = None,
    lzma_compressed: bool = False,
    session=None,
    minecraft_directory=None,
    overwrite: bool = False,
) -> bool:
    import lzma
    from minecraft_launcher_lib._helper import (
        check_path_inside_minecraft_directory,
        get_sha1_hash,
        get_user_agent,
    )
    from minecraft_launcher_lib.exceptions import InvalidChecksum

    callback = callback or {}
    set_status = callback.get("setStatus") or (lambda *_: None)

    if minecraft_directory is not None:
        check_path_inside_minecraft_directory(minecraft_directory, path)

    if os.path.isfile(path) and not overwrite:
        if sha1 is None and os.path.getsize(path) > 0:
            return False
        try:
            if get_sha1_hash(path) == sha1:
                return False
        except OSError:
            pass

    parent = Path(path).parent
    parent.mkdir(parents=True, exist_ok=True)

    set_status("Download " + os.path.basename(path))

    last_error: Optional[BaseException] = None

    for attempt in range(1, MCL_DOWNLOAD_RETRIES + 1):
        tmp = None
        try:
            getter = _download_session().get
            with getter(
                url,
                stream=True,
                headers={"user-agent": get_user_agent()},
                timeout=(MCL_CONNECT_TIMEOUT, MCL_DOWNLOAD_TIMEOUT),
            ) as response:
                if response.status_code != 200:
                    raise requests.HTTPError(f"HTTP {response.status_code} for {url}")
                with tempfile.NamedTemporaryFile(dir=parent, delete=False) as fh:
                    tmp = Path(fh.name)
                    response.raw.decode_content = True
                    if lzma_compressed:
                        fh.write(lzma.decompress(response.content))
                    else:
                        shutil.copyfileobj(response.raw, fh)
            if sha1 is not None:
                checksum = get_sha1_hash(tmp)
                if checksum != sha1:
                    raise InvalidChecksum(url, path, sha1, checksum)
            elif not tmp.stat().st_size:
                raise requests.RequestException(f'Empty response for {url}')
            tmp.replace(path)
            return True
        except (InvalidChecksum, requests.RequestException, StreamError, lzma.LZMAError) as exc:
            last_error = exc
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)

        if attempt < MCL_DOWNLOAD_RETRIES:
            time.sleep(min(0.5 * (2 ** (attempt - 1)), 5.0))

    logger.debug(
        f"download_file gave up after {MCL_DOWNLOAD_RETRIES} attempts: {url} ({last_error})"
    )
    raise RuntimeError(
        f"Download failed after {MCL_DOWNLOAD_RETRIES} attempts: {url} ({last_error})"
    ) from last_error


def _apply_mcll_resilience() -> None:
    global _mcll_resilience_applied
    if _mcll_resilience_applied:
        return

    try:
        import importlib

        try:
            import minecraft_launcher_lib._helper as _helper_mod

            _helper_mod.download_file = _resilient_download_file
        except ImportError as exc:
            logger.debug(f"mcll _helper patch skipped: {exc}")

        for sub in ("install", "runtime", "natives"):
            try:
                module = importlib.import_module(f"minecraft_launcher_lib.{sub}")
            except ImportError as exc:
                logger.debug(f'mcll module {sub} unavailable: {exc}')
                continue
            if hasattr(module, "download_file"):
                module.download_file = _resilient_download_file

        try:
            import minecraft_launcher_lib._helper as _cache_helper_mod

            def _resilient_requests_response_cache(url: str):
                import datetime as _dt

                cache = getattr(_cache_helper_mod, "_requests_response_cache", {})
                now = _dt.datetime.now()
                entry = cache.get(url)
                if entry is not None and (now - entry["datetime"]).total_seconds() / 3600 < 1:
                    return entry["response"]

                response = _get_with_source_chain(url)
                if response.status_code == 200:
                    cache[url] = {"response": response, "datetime": now}
                return response

            _cache_helper_mod.get_requests_response_cache = _resilient_requests_response_cache

            try:
                _utils_mod = importlib.import_module("minecraft_launcher_lib.utils")
                _utils_mod.get_requests_response_cache = _resilient_requests_response_cache
            except ImportError as exc:
                logger.debug(f"mcll utils cache patch skipped: {exc}")
        except ImportError as exc:
            logger.debug(f"mcll manifest cache patch skipped: {exc}")

        install_mod = importlib.import_module("minecraft_launcher_lib.install")

        original_libraries = install_mod.install_libraries
        original_assets = install_mod.install_assets

        def _bounded_install_libraries(id, libraries, path, callback, max_workers=None):
            return original_libraries(
                id, libraries, path, callback, max_workers=MCL_DOWNLOAD_WORKERS
            )

        def _bounded_install_assets(data, path, callback, max_workers=None):
            return original_assets(
                data, path, callback, max_workers=MCL_DOWNLOAD_WORKERS
            )

        install_mod.install_libraries = _bounded_install_libraries
        install_mod.install_assets = _bounded_install_assets

        _mcll_resilience_applied = True
        logger.info(
            f"mcll download resilience applied "
            f"(workers={MCL_DOWNLOAD_WORKERS}, retries={MCL_DOWNLOAD_RETRIES}, "
            f"timeout={MCL_DOWNLOAD_TIMEOUT}s)"
        )
    except (ImportError, AttributeError) as exc:
        logger.warning(f"Could not apply mcll download resilience, using stock behaviour: {exc}")
