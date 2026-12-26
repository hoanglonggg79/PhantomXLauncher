from __future__ import annotations

import os
import platform
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, Tuple

from loguru import logger

from sidecar.services.core_service import get_core
from .errors import InstanceError


NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$")
WINDOWS_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", re.IGNORECASE)
CONFIG_NAME = "instance.json"
OPENABLE_SUBDIRS = frozenset(
    {"mods", "saves", "config", "resourcepacks", "shaderpacks", "screenshots", "logs",
     "crash-reports"}
)


def validate_name(name: str) -> str:
    """
    Instance names become directory names, so they are strictly whitelisted and the
    resolved path is confirmed to stay inside INST_DIR.
    """
    clean = (name or "").strip()
    if not NAME_PATTERN.fullmatch(clean):
        raise InstanceError(
            "Invalid name: use 1-64 chars from letters, digits, space, dot, dash, underscore"
        )

    if clean.endswith('.') or WINDOWS_DEVICE.fullmatch(clean.partition('.')[0].rstrip()):
        raise InstanceError('Invalid Windows folder name: reserved device or trailing dot')

    inst_dir = Path(get_core().INST_DIR)
    resolved = (inst_dir / clean).resolve()
    if resolved.parent != inst_dir.resolve():
        raise InstanceError("Invalid name: path escapes the instances directory")
    return clean


def instances_root() -> Path:
    return Path(get_core().INST_DIR).resolve()


def assert_inside_instances(path: Path) -> Path:
    """
    Last line of defence for destructive operations. `game_dir` comes out of
    instance.json, so a hand-edited or corrupted config could otherwise point a
    delete/rename at an arbitrary directory.
    """
    root = instances_root()
    resolved = Path(path).resolve()
    if root not in resolved.parents:
        raise InstanceError(f"Refusing to touch a path outside the instances directory: {resolved}")
    return resolved


def instance_path(name: str) -> Path:
    """Canonical directory for `name`, derived from INST_DIR — never from game_dir."""
    return assert_inside_instances(instances_root() / validate_name(name))


def require_instance_dir(name: str) -> Tuple[str, Path]:
    """Validated name plus its directory, asserting the instance actually exists."""
    clean = validate_name(name)
    path = instance_path(clean)
    if not (path / CONFIG_NAME).is_file():
        raise InstanceError(f"Instance not found: {clean}")
    return clean, path


def incomplete_marker(inst) -> Path:
    return Path(inst.game_dir) / '.phantomx-incomplete'


def _open_in_file_manager(path: Path) -> None:
    """Reveal `path` in the OS file manager. Raises OSError so the API can report it."""
    system = platform.system()
    if system == "Windows":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif system == "Darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def open_instance_folder(name: str, subdir: str = "") -> Dict[str, Any]:
    """Reveal the instance directory (or one whitelisted subfolder) in the file manager."""
    clean, target = require_instance_dir(name)

    wanted = (subdir or "").strip().lower()
    if wanted:
        if wanted not in OPENABLE_SUBDIRS:
            raise InstanceError(f"Unsupported subfolder: {subdir}")
        target = target / wanted
        target.mkdir(parents=True, exist_ok=True)

    assert_inside_instances(target)
    try:
        _open_in_file_manager(target)
    except OSError as e:
        raise InstanceError(f"Could not open the folder: {e}") from e

    logger.info(f"Opened folder for {clean}: {target}")
    return {"name": clean, "path": str(target), "opened": True}
