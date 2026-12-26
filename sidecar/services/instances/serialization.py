from __future__ import annotations

from typing import Any, Dict

from loguru import logger

from scr.versions import resolve_launch_version
from sidecar.services.core_service import get_manager
from .process_registry import is_running


def serialize(inst) -> Dict[str, Any]:
    mgr = get_manager()
    try:
        installed = (mgr.is_version_installed(inst.version_id, inst.game_dir)
                     and (inst.loader == 'vanilla' or resolve_launch_version(inst) != inst.version_id))
    except OSError as exc:
        logger.warning(f'Cannot inspect installation {inst.name}: {exc}')
        installed = False

    return {
        "name": inst.name,
        "version_id": inst.version_id,
        "loader": inst.loader,
        "loader_version": inst.loader_version,
        "game_dir": inst.game_dir,
        "created_at": getattr(inst, "created_at", ""),
        "last_played": getattr(inst, "last_played", ""),
        "play_count": getattr(inst, "play_count", 0),
        "notes": getattr(inst, "notes", ""),
        "mod_count": len(getattr(inst, "mods", []) or []),
        "installed": installed,
        "running": is_running(inst.name),
    }
