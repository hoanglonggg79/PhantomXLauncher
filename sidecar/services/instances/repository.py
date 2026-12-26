from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List

from loguru import logger

from sidecar.services.core_service import get_core
from sidecar.utils.file_ops import safe_write_text
from .errors import InstanceError
from .paths import CONFIG_NAME, validate_name
from .process_registry import preparation
from .serialization import serialize


def save_instance(inst) -> None:
    """Atomically replace metadata in an existing instance directory."""
    target = Path(inst.game_dir) / CONFIG_NAME
    payload = json.dumps(inst.to_dict(), indent=2, ensure_ascii=False)
    safe_write_text(target, payload, label="save instance.json").unwrap()


def _load(core, cfg: Path):
    inst = core.Instance.load(cfg)
    if inst is not None:
        # A copied or moved library can still contain the original absolute paths.
        inst.name = cfg.parent.name
        inst.game_dir = str(cfg.parent)
    return inst


def list_instances() -> List[Dict[str, Any]]:
    core = get_core()
    out: List[Dict[str, Any]] = []
    inst_dir = Path(core.INST_DIR).resolve()
    if not inst_dir.exists():
        return out

    for d in sorted(inst_dir.iterdir()):
        if not d.is_dir() or d.name.startswith('_staging_'):
            continue
        cfg = d / CONFIG_NAME
        if not cfg.exists():
            continue
        inst = _load(core, cfg)
        if inst is None:
            logger.warning(f"Skipping unreadable instance: {cfg}")
            continue
        out.append(serialize(inst))
    return out


def get_instance(name: str):
    core = get_core()
    clean = validate_name(name)
    cfg = Path(core.INST_DIR).resolve() / clean / CONFIG_NAME
    if not cfg.exists():
        raise InstanceError(f"Instance not found: {clean}")
    inst = _load(core, cfg)
    if inst is None:
        raise InstanceError(f"Instance config unreadable: {clean}")
    return inst


@contextmanager
def prepare_current(inst, *destinations: tuple[str, Path]):
    """Reload after acquiring the worker's reservation: a queued instance can move."""
    with preparation(inst, *destinations):
        current = get_instance(inst.name)
        if (Path(current.game_dir) != Path(inst.game_dir)
                or current.created_at != inst.created_at
                or current.version_id != inst.version_id or current.loader != inst.loader
                or current.loader_version != inst.loader_version):
            raise InstanceError(f"Instance changed while task was queued: {inst.name}", status=409)
        yield current
