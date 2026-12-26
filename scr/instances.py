from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict

from loguru import logger
from sidecar.utils.file_ops import safe_write_text

from .settings import INST_DIR


class Instance:
    def __init__(
        self,
        name: str,
        version_id: str,
        loader: str = "vanilla",
        loader_version: str = "",
        game_dir: str = "",
    ):
        self.name = name
        self.version_id = version_id
        self.loader = loader
        self.loader_version = loader_version
        self.game_dir = game_dir or str(INST_DIR / name)
        self.mods: List[Dict] = []
        self.created_at = datetime.now().isoformat()
        self.last_played = ""
        self.play_count = 0
        self.notes = ""

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @classmethod
    def from_dict(cls, d: dict) -> "Instance":
        for key in ("name", "version_id"):
            if not isinstance(d.get(key), str) or not d[key].strip():
                raise ValueError(f"Missing or invalid instance field: {key}")
        obj = cls(d["name"], d["version_id"])
        for key, value in d.items():
            if key in vars(obj) and not isinstance(value, type(vars(obj)[key])):
                raise ValueError(f"Invalid instance field: {key}")
            if not key.startswith("_") and not hasattr(cls, key):
                vars(obj)[key] = value
        if not obj.game_dir.strip() or not obj.loader.strip():
            raise ValueError("Empty instance directory or loader")
        return obj

    @property
    def instance_dir(self) -> Path:
        return Path(self.game_dir)

    @property
    def mods_dir(self) -> Path:
        return self.instance_dir / "mods"

    @property
    def config_path(self) -> Path:
        return self.instance_dir / "instance.json"

    def save(self):
        self.instance_dir.mkdir(parents=True, exist_ok=True)
        safe_write_text(self.config_path, json.dumps(self.to_dict(), indent=2)).unwrap()
        logger.debug(f"Instance saved: {self.name}")

    @classmethod
    def load(cls, path: Path) -> Optional["Instance"]:
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(data, dict):
                raise ValueError('Expected an instance object')
            data.setdefault("game_dir", str(path.parent))
            # Legacy metadata has no creation date. Do not invent a new identity on each read.
            data.setdefault("created_at", "")
            return cls.from_dict(data)
        except (OSError, ValueError) as e:
            logger.error(f"Failed to load instance {path}: {e}")
            return None
