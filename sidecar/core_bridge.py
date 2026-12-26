from __future__ import annotations
import os
from pathlib import Path
from loguru import logger

from scr.core import (
    MinecraftManager,
    Instance,
    DiscordPresence,
    APP_NAME,
    APP_VERSION,
    APP_AUTHOR,
    BASE_DIR,
    LOG_DIR,
    INST_DIR,
    CONFIG_FILE,
    KEYRING_SVC,
    KEYRING_AVAILABLE,
    PSUTIL_AVAILABLE,
    QT_AVAILABLE,
)


def check_java(java_path: str = "") -> dict:
    try:
        from sidecar.services.core_service import get_manager, load_config_raw

        manager = get_manager()

        path = (java_path or "").strip()

        if not path:
            path = str(load_config_raw().get('java_path') or '').strip()

        ok, message = manager.check_java(path)

        if not (path and Path(path).is_file()):
            path = manager.find_java() or ""

        major = manager.java_version(path) if path and Path(path).is_file() else None

        if not path:
            try:
                from sidecar.services.java import scan_java_installations

                installs = [i for i in scan_java_installations() if i.get("path") and i.get("major")]
                if installs:
                    best = max(installs, key=lambda i: i.get("major") or 0)
                    path, major = best["path"], best["major"]
                    ok, message = True, f"Java {major} — {path}"
            except OSError as exc:
                logger.warning(f'Cannot scan Java installations: {exc}')

        return {
            "ok": bool(ok),
            "message": message,
            "path": path or "",
            "major": major,
        }
    except Exception as exc:
        logger.exception('Java diagnostics failed')
        return {"ok": False, "message": str(exc), "path": "", "major": None}


if "_CF_API_KEY" in os.environ and "CF_API_KEY" not in os.environ:
    os.environ["CF_API_KEY"] = os.environ["_CF_API_KEY"]

if "_USER_AGENT" in os.environ and "USER_AGENT" not in os.environ:
    os.environ["USER_AGENT"] = os.environ["_USER_AGENT"]
if "_MAX_CONCURRENT" in os.environ and "MAX_CONCURRENT" not in os.environ:
    os.environ["MAX_CONCURRENT"] = os.environ["_MAX_CONCURRENT"]

__all__ = [
    "MinecraftManager",
    "Instance",
    "check_java",
    "DiscordPresence",
    "APP_NAME",
    "APP_VERSION",
    "APP_AUTHOR",
    "BASE_DIR",
    "LOG_DIR",
    "INST_DIR",
    "CONFIG_FILE",
    "KEYRING_SVC",
    "KEYRING_AVAILABLE",
    "PSUTIL_AVAILABLE",
    "QT_AVAILABLE",
]
