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

MCL_DOWNLOAD_WORKERS = 8      # was up to 32 concurrent TLS connections
MCL_DOWNLOAD_RETRIES = 4      # attempts per single file
MCL_DOWNLOAD_TIMEOUT = 30     # seconds, per request (stock passes none at all)
MCL_CONNECT_TIMEOUT = 10      # seconds to establish the TCP/TLS connection
INSTALL_ATTEMPTS = 3          # whole-install retries in install_vanilla()

# mcll shares ONE `requests.session()` between all download workers
# (`install.py` creates it, then fans out over ThreadPoolExecutor). requests'
# default adapter caps the pool at 10 connections per host, so 8 workers plus the
# extra socket a redirect keeps open overflow it and urllib3 starts logging
# "Connection pool is full, discarding connection: piston-data.mojang.com".
# We cannot resize mcll's session from the outside, so every download goes
# through a thread-local session of our own with a pool big enough for the
# worker count — which also gives us keep-alive (no TLS handshake per file).
_download_session_local = threading.local()


def _download_session() -> requests.Session:
    """Thread-local download session: keep-alive + a pool sized for the workers."""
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

# ── Mojang version manifest sources ──────────────────────────────────────────
#
# mcll hard-codes the legacy `launchermeta.mojang.com` host. Mojang migrated it
# to `piston-meta.mojang.com`, and a number of ISPs / antivirus products block
# the legacy host outright. Worse, the manifest request is issued *inline* by
# `mcll.install.install_minecraft_version()` as a bare `requests.get()` with no
# timeout, so it is NOT covered by the `download_file` patches below: on a
# blocked network it hangs for the OS TCP timeout (~21s on Windows) on every one
# of the INSTALL_ATTEMPTS retries and then surfaces an opaque
# "Failed to install Minecraft X".
#
# Two mitigations, in order of strength:
#   1. `ensure_version_json()` pre-seeds <game_dir>/versions/<v>/<v>.json, which
#      makes mcll skip the manifest request entirely (`install_minecraft_version`
#      short-circuits to `do_version_install` when that file exists).
#   2. Every remaining manifest URL is rewritten onto the source chain below, so
#      a blocked host falls through to a mirror instead of hanging.
MOJANG_MANIFEST_SOURCES = [
    "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json",
    "https://bmclapi2.bangbang93.com/mc/game/version_manifest_v2.json",
    "https://launchermeta.mojang.com/mc/game/version_manifest_v2.json",
]
MANIFEST_PATH_SUFFIX = "/mc/game/version_manifest_v2.json"
LEGACY_MANIFEST_HOST = "launchermeta.mojang.com"
CURRENT_MANIFEST_HOST = "piston-meta.mojang.com"
MANIFEST_ATTEMPTS = 2         # per source — keep total worst case bounded

# Optional CDN override for networks that cannot reach Mojang's asset/library
# hosts. Set PHANTOMX_ASSET_MIRROR=https://bmclapi2.bangbang93.com to serve
# assets from <mirror>/assets/<hash> and libraries from <mirror>/maven/<path>.
ASSET_MIRROR = os.environ.get("PHANTOMX_ASSET_MIRROR", "").strip().rstrip("/")

MOJANG_UNREACHABLE_HINT = (
    "Không thể kết nối tới máy chủ của Mojang. Kiểm tra kết nối mạng, "
    "proxy/VPN hoặc phần mềm diệt virus đang chặn truy cập."
)

_mcll_resilience_applied = False


def _is_manifest_url(url: str) -> bool:
    return str(url).split("?")[0].endswith(MANIFEST_PATH_SUFFIX)


def _manifest_source_chain(url: str) -> list:
    """Rewrite a manifest URL onto the preferred-source chain, legacy host last."""
    if not _is_manifest_url(url):
        if LEGACY_MANIFEST_HOST in url:
            return [url.replace(LEGACY_MANIFEST_HOST, CURRENT_MANIFEST_HOST), url]
        return [url]
    ordered = list(MOJANG_MANIFEST_SOURCES)
    if url in ordered and LEGACY_MANIFEST_HOST not in url:
        ordered.remove(url)
        # mcll always asks for the legacy host; do not let that put it first.
        ordered.insert(0, url)
    return ordered


def _get_with_source_chain(url: str, attempts: int = MANIFEST_ATTEMPTS):
    """
    GET `url`, falling through the alternative sources when it cannot be reached.

    Always passes an explicit connect/read timeout — the whole point being that
    mcll's own manifest request does not, and would otherwise hang for the OS
    TCP timeout on every retry.
    """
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
    """Version manifest from the first reachable source, or None."""
    try:
        return _get_with_source_chain(MOJANG_MANIFEST_SOURCES[0]).json()
    except requests.RequestException as exc:
        logger.error(f"Mojang version manifest unavailable: {exc}")
        return None


def _apply_asset_mirror(data: dict) -> dict:
    """Point every asset/library URL at ASSET_MIRROR, if one is configured."""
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
    """
    Make sure <game_dir>/versions/<version_id>/<version_id>.json exists.

    This is the fix for "cannot install instance" on networks that block Mojang's
    manifest host: `mcll.install.install_minecraft_version()` only hits the
    network for the manifest when this file is missing, so seeding it here means
    the install never depends on that request — and when it is missing we fetch
    it through `_get_with_source_chain()` (timeout + mirror fallback) instead of
    mcll's bare `requests.get()`.
    """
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

    # A version that inherits from another (Forge-style) needs its parent on disk
    # too, otherwise mcll recurses into — and dies on — the manifest request.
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
    """
    Drop-in replacement for `minecraft_launcher_lib._helper.download_file` that
    adds an explicit timeout and per-file retry with backoff.

    Behaviour mirrors the original otherwise: returns False when the file is
    already valid; raises on a non-200 response, checksum mismatch, or when
    every attempt fails (so the caller can retry the phase). Never return
    False for a failed download: nothing re-checks a silently skipped file
    later, and a missing asset object crashes the game at launch with
    NoSuchFileException (e.g. assets/objects/... on 1.21.4).
    """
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

    # Already present and valid → nothing to do (matches stock behaviour).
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
            # Deliberately ignore the `session` mcll passes in: it is one shared
            # session with the default 10-connection pool, used by 8 threads at
            # once (see `_download_session()` for why that logs "pool is full").
            getter = _download_session().get
            with getter(
                url,
                stream=True,
                headers={"user-agent": get_user_agent()},
                timeout=(MCL_CONNECT_TIMEOUT, MCL_DOWNLOAD_TIMEOUT),
            ) as response:
                if response.status_code != 200:
                    # A skipped file is worse than a failed install: nothing
                    # re-checks missing files later, so the game would crash
                    # at launch (NoSuchFileException on an assets/objects/...).
                    # Raise so the retry loop — and install-level retries —
                    # get a chance to recover.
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
    """
    Patch minecraft-launcher-lib so its installers inherit our timeout/retry and
    a bounded worker count. Applied once, and never fatal: if the library layout
    changes, we log a warning and fall back to stock behaviour.
    """
    global _mcll_resilience_applied
    if _mcll_resilience_applied:
        return

    try:
        import importlib

        # 1. Replace the download primitive wherever it was imported.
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

        # 2. Route every manifest / version-JSON request through the source chain
        #    so it inherits a real timeout and the mirror fallbacks. `utils` and
        #    `_helper` bind `get_requests_response_cache` by name at import time,
        #    so both modules must be re-bound for the patch to take effect.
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

        # 3. Cap the fan-out of the two parallel phases. install_minecraft_version
        #    does not expose max_workers, so we wrap the callees it resolves at
        #    call time.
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
