from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from loguru import logger

from sidecar.services.core_service import get_core
from sidecar.services.tasks import TaskContext, start_task
from sidecar.utils.file_ops import safe_copy, safe_copytree, safe_delete, safe_rename, safe_rmtree
from .errors import InstanceError
from .paths import CONFIG_NAME, assert_inside_instances, instance_path, require_instance_dir, validate_name
from .process_registry import registry, is_running
from .repository import get_instance, prepare_current, save_instance
from .serialization import serialize


CLONE_SKIP_ALWAYS = frozenset(
    {CONFIG_NAME, "logs", "crash-reports", "natives", ".fabric", ".mixin.out", "usercache.json"}
)
CLONE_SKIP_SAVES = frozenset({"saves"})
CLONE_SKIP_CONFIGS = frozenset(
    {"config", "options.txt", "optionsof.txt", "optionsshaders.txt", "shaderpacks",
     "resourcepacks", "servers.dat", "servers.dat_old"}
)
CLONE_SKIP_MODS = frozenset({"mods"})


def delete_instance(name: str, delete_files: bool = False) -> Dict[str, Any]:
    """
    Two modes, matching the confirmation dialog:

    * `delete_files=False` — unlink instance.json only. The folder stays on disk
      but stops being a listable instance. One file, so it runs synchronously.
    * `delete_files=True` — wipe the whole directory. That is multi-GB work, so it
      goes through `start_task` and the caller follows `/api/events/{task_id}`.
    """
    clean, target = require_instance_dir(name)
    if is_running(clean):
        raise InstanceError(f"'{clean}' is running — stop the game before deleting it")

    if not delete_files:
        with registry.exclusive((clean, target)):
            res = safe_delete(target / CONFIG_NAME, missing_ok=False, label="delete instance.json")
        if not res.ok:
            raise InstanceError(res.error or f"Could not remove '{clean}' from the list")
        logger.info(f"Instance removed from list, files kept: {clean}")
        return {
            "name": clean,
            "removed_from_list": True,
            "files_deleted": False,
            "path": str(target),
            "task_id": None,
        }

    # Even unreadable configs can be deleted. Bind the request to this file revision.
    config = target / CONFIG_NAME
    revision = config.stat()

    def delete(ctx):
        with registry.exclusive((clean, target)):
            require_instance_dir(clean)
            current = config.stat()
            if (current.st_dev, current.st_ino, current.st_mtime_ns) != (
                revision.st_dev, revision.st_ino, revision.st_mtime_ns
            ):
                raise InstanceError(f"Instance changed while deletion was queued: {clean}", status=409)
            return _delete_files(ctx, clean, target)

    task_id = start_task(delete, name=f"delete-{clean}")
    return {
        "name": clean,
        "removed_from_list": True,
        "files_deleted": True,
        "path": str(target),
        "task_id": task_id,
    }


def _delete_files(ctx: TaskContext, clean: str, target: Path) -> Dict[str, Any]:
    assert_inside_instances(target)
    ctx.log(f"Deleting '{clean}' — {target}")

    ctx.check_cancelled()
    # Keep metadata until final removal so a cancelled or locked delete can be retried.
    entries = sorted(entry for entry in target.iterdir() if entry != target / CONFIG_NAME)
    total = len(entries) + 1
    locked: List[str] = []

    for i, entry in enumerate(entries, start=1):
        ctx.check_cancelled()
        ctx.progress(i, total, f"Removing {entry.name}")
        res = safe_rmtree(entry) if entry.is_dir() else safe_delete(entry)
        if not res.ok:
            locked.append(entry.name)
            ctx.log(f"Could not remove {entry.name}: {res.error}", level="error")

    if locked:
        raise RuntimeError(
            f"{len(locked)} item(s) are locked and were left behind "
            f"({', '.join(locked[:5])}) — close Minecraft and try again"
        )

    ctx.check_cancelled()
    ctx.progress(total, total, "Removing instance folder")
    safe_rmtree(target).unwrap()
    ctx.log(f"'{clean}' deleted")
    logger.info(f"Instance deleted with files: {clean}")
    return {"name": clean, "files_deleted": True}


def _clone_skip_set(copy_saves: bool, copy_configs: bool, copy_mods: bool) -> frozenset:
    skip = set(CLONE_SKIP_ALWAYS)
    if not copy_saves:
        skip |= CLONE_SKIP_SAVES
    if not copy_configs:
        skip |= CLONE_SKIP_CONFIGS
    if not copy_mods:
        skip |= CLONE_SKIP_MODS
    return frozenset(n.lower() for n in skip)


def _clone_worklist(src: Path, dest: Path, skip: frozenset) -> List[Tuple[Path, Path]]:
    """
    Flatten the copy into depth-2 units. Handing `assets/` to copytree in one call
    would be a single opaque multi-hundred-MB step: no progress, and Cancel would
    appear dead until it finished (RULE 1 — cancellation is cooperative).
    """
    work: List[Tuple[Path, Path]] = []
    for entry in sorted(src.iterdir()):
        lowered = entry.name.lower()
        if lowered in skip or lowered.endswith((".log", ".log.gz", ".tmp")):
            continue
        if entry.is_dir():
            try:
                children = sorted(entry.iterdir())
            except OSError as e:
                logger.warning(f"clone: cannot list {entry}, copying wholesale: {e}")
                children = []
            if children:
                work.extend((child, dest / entry.name / child.name) for child in children)
            else:
                work.append((entry, dest / entry.name))
        else:
            work.append((entry, dest / entry.name))
    return work


def clone_instance(
    name: str,
    new_name: str,
    copy_saves: bool = True,
    copy_configs: bool = True,
    copy_mods: bool = True,
) -> Dict[str, Any]:
    """
    Duplicate an instance as a physical copy, independent of the original.
    """
    clean, src = require_instance_dir(name)
    target_name = validate_name(new_name)
    if target_name.lower() == clean.lower():
        raise InstanceError(
            "The clone needs a name different from the source", status=409
        )

    dest = instance_path(target_name)
    if dest.exists():
        raise InstanceError(f"Instance already exists: {target_name}")
    if is_running(clean):
        raise InstanceError(f"'{clean}' is running — stop the game before cloning it")

    skip = _clone_skip_set(copy_saves, copy_configs, copy_mods)
    original = get_instance(clean)

    def clone(ctx):
        with prepare_current(original, (target_name, dest)) as current:
            return _clone(ctx, current, src, target_name, dest, skip)

    task_id = start_task(clone, name=f"clone-{clean}")
    logger.info(
        f"Clone queued: {clean} → {target_name} "
        f"(saves={copy_saves} configs={copy_configs} mods={copy_mods})"
    )
    return {"source": clean, "name": target_name, "path": str(dest), "task_id": task_id}


def _clone(
    ctx: TaskContext, inst, src: Path, new_name: str, dest: Path, skip: frozenset
) -> Dict[str, Any]:
    core = get_core()
    assert_inside_instances(src)
    assert_inside_instances(dest)

    ctx.log(f"Cloning '{inst.name}' → '{new_name}' (physical copy)")
    work = _clone_worklist(src, dest, skip)
    total = len(work) + 1
    dest.mkdir(parents=True, exist_ok=False)

    try:
        for i, (source, target) in enumerate(work, start=1):
            ctx.check_cancelled()
            ctx.progress(i, total, f"Copying {source.relative_to(src)}")
            res = safe_copytree(source, target) if source.is_dir() else safe_copy(source, target)
            if not res.ok:
                raise RuntimeError(f"Copy failed at {source.relative_to(src)}: {res.error}")
        clone = core.Instance(
            name=new_name, version_id=inst.version_id, loader=getattr(inst, 'loader', 'vanilla'),
            loader_version=getattr(inst, 'loader_version', ''), game_dir=str(dest),
        )
        clone.notes = getattr(inst, 'notes', '')
        clone.mods = [] if 'mods' in skip else list(getattr(inst, 'mods', []) or [])
        clone.last_played = ''
        clone.play_count = 0
        ctx.check_cancelled()
        ctx.progress(total, total, 'Writing instance.json')
        save_instance(clone)
    except Exception:
        ctx.log('Rolling back the partial clone', level='warning')
        rollback = safe_rmtree(dest)
        if not rollback.ok:
            logger.error(f'Failed to roll back clone: {rollback.error}')
        raise
    ctx.log(f"Clone ready: '{new_name}'")
    logger.info(f"Instance cloned: {inst.name} → {new_name} ({len(work)} items)")
    return {"instance": serialize(clone), "source": inst.name, "items_copied": len(work)}


def update_instance(
    name: str, new_name: Optional[str] = None, notes: Optional[str] = None
) -> Dict[str, Any]:
    """
    Edit the title and/or notes. Renaming moves the directory, which on one volume
    is an atomic metadata operation — fast enough to answer synchronously.
    """
    clean, src = require_instance_dir(name)
    requested = (new_name or '').strip()
    dest = instance_path(requested) if requested and requested != clean else None
    targets = [(clean, src)]
    if dest is not None:
        targets.append((requested, dest))
    with registry.exclusive(*targets):
        return _update_instance(clean, src, dest, notes)


def _update_instance(clean: str, src: Path, dest: Optional[Path], notes: Optional[str]) -> Dict[str, Any]:
    inst = get_instance(clean)
    changed: List[str] = []

    if dest is not None:
        target_name = dest.name
        if dest.exists():
            raise InstanceError(f"Instance already exists: {target_name}")
        res = safe_rename(src, dest, label="rename instance folder")
        if not res.ok:
            raise InstanceError(res.error or f"Could not rename '{clean}'")
        inst.name = target_name
        inst.game_dir = str(dest)
        changed.append("name")

    if notes is not None:
        inst.notes = notes
        changed.append("notes")

    if changed:
        try:
            save_instance(inst)
        except OSError as exc:
            if dest is not None:
                rollback = safe_rename(dest, src, label='undo instance rename')
                if not rollback.ok:
                    raise InstanceError(f'Cannot save metadata ({exc}) or restore {src}: {rollback.error}') from exc
            raise InstanceError(f'Cannot save instance {clean}: {exc}') from exc
    return {"instance": serialize(inst), "changed": changed}
