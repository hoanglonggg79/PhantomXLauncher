from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from typing import Any, Dict

from loguru import logger

from sidecar.logging_config import configure_logging
from sidecar.utils.file_ops import safe_write_text

_core = None
_manager = None
_lock = threading.Lock()
_config_lock = threading.Lock()

DEFAULT_SETTINGS: Dict[str, Any] = {
    "username": "Player",
    "ram": 2048,
    "java_path": "",
    "extra_jvm": "",
    "snapshots": False,
    "close_on_launch": False,
    "auth_mode": "offline",
    "bg_music_enabled": True,
    "bg_music_volume": 0.7,
    "discord_rpc_enabled": True,
}


def get_core():
    """
    Import core_bridge on first use. core.py calls logger.remove() at import time,
    so sidecar logging is re-applied immediately afterwards.
    """
    global _core
    if _core is None:
        with _lock:
            if _core is None:
                from sidecar import core_bridge

                configure_logging()
                _core = core_bridge
                logger.info(
                    f"core loaded (QT_AVAILABLE={core_bridge.QT_AVAILABLE}, "
                    f"BASE_DIR={core_bridge.BASE_DIR})"
                )
    return _core


def get_manager():
    """Shared MinecraftManager. Per-call game_dir arguments keep it stateless enough."""
    global _manager
    if _manager is None:
        core = get_core()
        with _lock:
            if _manager is None:
                _manager = core.MinecraftManager()
    return _manager


def load_settings() -> Dict[str, Any]:
    """config.json merged over defaults. Unknown keys from the legacy app are kept."""
    return {**DEFAULT_SETTINGS, **load_config_raw()}


def save_settings(patch: Dict[str, Any]) -> Dict[str, Any]:
    """Merge a partial update into config.json without dropping legacy keys."""
    with edit_config() as current:
        current.update({k: v for k, v in patch.items() if v is not None})
    logger.info(f"Settings saved: {sorted(patch.keys())}")

    merged = dict(DEFAULT_SETTINGS)
    merged.update(current)
    return merged


def load_config_raw() -> Dict[str, Any]:
    """
    Read config.json as-is (no defaults merged).
    Only a missing file represents a new installation.
    Used by modules (e.g., supporter badge) that need raw config access.
    """
    core = get_core()
    try:
        data = json.loads(core.CONFIG_FILE.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise ConfigError(f'Không đọc được {core.CONFIG_FILE}: {exc}') from exc
    if not isinstance(data, dict):
        raise ConfigError(f'{core.CONFIG_FILE} phải chứa một đối tượng JSON.')
    return data


class ConfigError(RuntimeError):
    """The existing config could not be read or safely replaced."""


@contextmanager
def edit_config():
    """Serialize read/modify/write across settings and supporter endpoints."""
    with _config_lock:
        data = load_config_raw()
        yield data
        result = safe_write_text(get_core().CONFIG_FILE, json.dumps(data, indent=2, ensure_ascii=False))
        if not result.ok:
            raise ConfigError(f'Không lưu được config.json: {result.error}')


def app_info() -> Dict[str, Any]:
    core = get_core()
    ok, java_msg = get_manager().check_java()
    return {
        "app_name": core.APP_NAME,
        "app_version": core.APP_VERSION,
        "app_author": core.APP_AUTHOR,
        "base_dir": str(core.BASE_DIR),
        "instances_dir": str(core.INST_DIR),
        "log_dir": str(core.LOG_DIR),
        "qt_available": core.QT_AVAILABLE,
        "keyring_available": core.KEYRING_AVAILABLE,
        "psutil_available": core.PSUTIL_AVAILABLE,
        "java_ok": ok,
        "java_status": java_msg,
    }
