from __future__ import annotations

import os
import sys
from pathlib import Path

try:
    import keyring
    KEYRING_AVAILABLE = True
except ImportError:
    KEYRING_AVAILABLE = False

try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False

try:
    from platformdirs import user_data_dir
except ImportError:
    def user_data_dir(a, b):
        return os.path.expanduser(f"~/.{a}")

APP_NAME    = "PhantomX"
APP_AUTHOR  = "PhantomXTeam"
KEYRING_SVC = "PhantomXLauncher"
WATERMARK   = "Phát triển bởi HoangLong ❤️ 🇻🇳"

if getattr(sys, "frozen", False):
    _APP_BASE = Path(sys.executable).parent
else:
    _APP_BASE = Path(__file__).parent


def _resolve_base_dir() -> Path:
    try:
        from sidecar.utils.path_resolver import get_base_dir

        return get_base_dir()
    except ImportError:
        return Path(user_data_dir(APP_NAME, APP_AUTHOR))


BASE_DIR    = _resolve_base_dir()
LOG_DIR     = BASE_DIR / "logs"
INST_DIR    = BASE_DIR / "instances"
CONFIG_FILE = BASE_DIR / "config.json"

THEME_DIR   = _APP_BASE / "theme"
MUSIC_FILE  = THEME_DIR / "music.mp3"
ICON_FILE   = (_APP_BASE if getattr(sys, "frozen", False) else _APP_BASE.parent) / "icon.ico"

for _d in [BASE_DIR, LOG_DIR, INST_DIR]:
    _d.mkdir(parents=True, exist_ok=True)
