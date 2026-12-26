"""Compatibility interface for the sidecar and legacy launcher."""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path
from typing import Optional

import minecraft_launcher_lib as mcll
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

if not __package__:  # Older scripts put scr/ rather than the project on sys.path.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scr.downloads import ensure_version_json
from scr.instances import Instance
from scr.java_manager import JavaManagerMixin
from scr.launch import LaunchMixin
from scr.legacy_workers import (
    QT_AVAILABLE, Signals, MicrosoftAuthWorker, InstallWorker, LaunchWorker,
    ModSearchWorker, ModDownloadWorker, JavaRuntimeWorker,
)
from scr.loaders import LoaderMixin
from scr.minecraft import MinecraftMixin
from scr.mods import ModMixin
from scr.presence import DiscordPresence
from scr.settings import (
    APP_NAME, APP_AUTHOR, BASE_DIR, CONFIG_FILE, ICON_FILE, INST_DIR, KEYRING_AVAILABLE,
    KEYRING_SVC, LOG_DIR, MUSIC_FILE, PSUTIL_AVAILABLE, THEME_DIR, WATERMARK,
)
from scr.system_helpers import (
    _safe_move, _safe_remove, _safe_rmtree, open_path, run_powershell_elevated_silent,
)

APP_VERSION = "1.3.0"


class MinecraftManager(JavaManagerMixin, MinecraftMixin, LoaderMixin, ModMixin, LaunchMixin):
    launcher_version = APP_VERSION
    _session: Optional[requests.Session] = None

    def __init__(self, game_dir: str = ""):
        self.game_dir = game_dir or str(BASE_DIR / "default")
        Path(self.game_dir).mkdir(parents=True, exist_ok=True)
        self._cf_key = os.environ.get("CF_API_KEY", self.CURSEFORGE_KEY)
        self._install_state = threading.local()

    @property
    def session(self) -> requests.Session:
        if MinecraftManager._session is None:
            s = requests.Session()
            s.headers.update({"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
            # Shared across worker threads (loader lists, Forge promos, Modrinth):
            # the default pool of 10 is what produced "Connection pool is full".
            adapter = HTTPAdapter(
                pool_connections=10,
                pool_maxsize=20,
                max_retries=Retry(
                    total=2,
                    backoff_factor=0.4,
                    status_forcelist=(429, 500, 502, 503, 504),
                    allowed_methods=frozenset(["GET"]),
                ),
            )
            s.mount("https://", adapter)
            s.mount("http://", adapter)
            MinecraftManager._session = s
        return MinecraftManager._session
