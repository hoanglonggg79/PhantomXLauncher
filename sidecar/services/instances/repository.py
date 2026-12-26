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


def list_instances() -> List[Dict[str, Any]]:
    core = get_core()
    out: List[Dict[str, Any]] = []
    inst_dir = Path(core.INST_DIR)
    if not inst_dir.exists():
        return out

    for d in sorted(inst_dir.iterdir()):
        if not d.is_dir() or d.name.startswith('_staging_'):
            continue
        cfg = d / CONFIG_NAME
        if not cfg.exists():
            continue
        inst = core.Instance.load(cfg)
        if inst is None:
            logger.warning(f"Skipping unreadable instance: {cfg}")
            continue
        out.append(serialize(inst))
    return out


def get_instance(name: str):
    core = get_core()
    clean = validate_name(name)
    cfg = Path(core.INST_DIR) / clean / CONFIG_NAME
    if not cfg.exists():
        raise InstanceError(f"Instance not found: {clean}")
    inst = core.Instance.load(cfg)
    if inst is None:
        raise InstanceError(f"Instance config unreadable: {clean}")
    return inst


@contextmanager
def prepare_current(inst):
    """Reload after acquiring the worker's reservation: a queued instance can move."""
    with preparation(inst):
        current = get_instance(inst.name)
        # Older configs generate a new created_at on every load.
        if (Path(current.game_dir) != Path(inst.game_dir)
                or current.version_id != inst.version_id or current.loader != inst.loader):
            raise InstanceError(f"Instance changed while task was queued: {inst.name}", status=409)
        yield current
