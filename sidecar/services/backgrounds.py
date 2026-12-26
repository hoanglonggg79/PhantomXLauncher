from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional

from sidecar.utils.path_resolver import get_executable_dir

IMAGE_SUFFIXES = {".webp", ".jpg", ".jpeg", ".png"}
ENV_OVERRIDE = "PHANTOMX_BACKGROUNDS_DIR"


def backgrounds_dirs() -> List[Path]:
    dirs: List[Path] = []
    override = (os.environ.get(ENV_OVERRIDE) or "").strip()
    if override:
        dirs.append(Path(override).expanduser())

    exe_dir = get_executable_dir()
    dirs.append(exe_dir / "backgrounds")
    dirs.append(exe_dir.parent / "backgrounds")
    dirs.append(exe_dir.parent.parent / "backgrounds")

    unique: List[Path] = []
    seen: set[str] = set()
    for path in dirs:
        key = str(path).lower()
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def list_backgrounds() -> List[str]:
    names: set[str] = set()
    for directory in backgrounds_dirs():
        if not directory.is_dir():
            continue
        for entry in directory.iterdir():
            if entry.is_file() and entry.suffix.lower() in IMAGE_SUFFIXES:
                names.add(entry.name)
    return sorted(names)


def safe_background_name(filename: str) -> Optional[str]:
    name = (filename or "").strip()
    if not name or name != Path(name).name or "\\" in name or "/" in name:
        return None
    if name.startswith("."):
        return None
    if Path(name).suffix.lower() not in IMAGE_SUFFIXES:
        return None
    return name


def resolve_background(filename: str) -> Optional[Path]:
    name = safe_background_name(filename)
    if name is None:
        return None
    for directory in backgrounds_dirs():
        candidate = (directory / name).resolve()
        if directory.is_dir() and candidate.is_relative_to(directory.resolve()):
            if candidate.is_file():
                return candidate
    return None
