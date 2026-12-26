from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from loguru import logger

from sidecar.services.core_service import get_core, get_manager, load_settings
from sidecar.services.tasks import TaskContext, start_task
from .errors import InstanceError
from .paths import CONFIG_NAME, incomplete_marker, instance_path, validate_name
from .process_registry import preparation
from .repository import get_instance, prepare_current, save_instance
from .serialization import serialize


LOADERS = ("vanilla", "fabric", "forge", "quilt", "neoforge")


def create_instance(
    name: str,
    version_id: str,
    loader: str = "vanilla",
    loader_version: str = "",
) -> Dict[str, Any]:
    """
    Write instance.json, then install the version and loader on a worker thread.
    Returns the new instance plus the task id to subscribe to.
    """
    core = get_core()
    clean = validate_name(name)

    loader = (loader or "vanilla").lower().strip()
    if loader not in LOADERS:
        raise InstanceError(f"Unknown loader: {loader}. Expected one of {', '.join(LOADERS)}")
    if not (version_id or "").strip():
        raise InstanceError("version_id is required")

    inst = core.Instance(
        name=clean,
        version_id=version_id.strip(),
        loader=loader,
        loader_version=(loader_version or "").strip(),
        game_dir=str(instance_path(clean)),
    )
    with preparation(inst):
        if (Path(inst.game_dir) / CONFIG_NAME).exists():
            raise InstanceError(f"Instance already exists: {clean}")
        save_instance(inst)
    logger.info(f"Instance created: {clean} ({inst.version_id}/{loader})")

    return _queue_install(inst)


def install_instance(name: str) -> Dict[str, Any]:
    """Re-run installation for an existing instance: repair, or finish a failed create."""
    return _queue_install(get_instance(name))


def _queue_install(inst) -> Dict[str, Any]:
    def install(ctx):
        with prepare_current(inst) as current:
            return _install(ctx, current)

    task_id = start_task(install, name=f"install-{inst.name}")
    return {"instance": serialize(inst), "task_id": task_id}


def _install(ctx: TaskContext, inst) -> Dict[str, Any]:
    if inst.loader not in LOADERS:
        raise InstanceError(f"Unknown loader: {inst.loader}")
    Path(inst.game_dir).mkdir(parents=True, exist_ok=True)
    incomplete_marker(inst).touch()
    return _install_files(ctx, inst)


def _install_files(ctx: TaskContext, inst) -> Dict[str, Any]:
    mgr = get_manager()
    settings = load_settings()
    java_path = str(settings.get("java_path") or "")

    ctx.mark_stage(f"vanilla {inst.version_id}")
    ctx.log(f"Installing Minecraft {inst.version_id} for '{inst.name}'")
    if not mgr.install_vanilla(
        inst.version_id, inst.game_dir, cb_progress=ctx.progress, cb_log=ctx.log
    ):
        raise RuntimeError(f"Failed to install Minecraft {inst.version_id}")
    ctx.check_cancelled("after vanilla install")

    if inst.loader != "vanilla":
        if inst.loader == "fabric" and not (inst.loader_version or "").strip():
            resolved = mgr.resolve_fabric_loader(inst.version_id)
            if resolved:
                inst.loader_version = resolved
                save_instance(inst)
                ctx.log(f"Resolved Fabric loader version: {resolved}")

        ctx.log(f"Installing {inst.loader} {inst.loader_version or '(latest)'}")
        from sidecar.services.java import resolve_java_executable, to_console_java_exe
        java = resolve_java_executable(inst.version_id, java_path)
        if not java:
            java = to_console_java_exe(mgr.find_java_for_version(inst.version_id) or mgr.find_java() or "")

        if java:
            ctx.log(f"Using Java runtime: {java}")
        else:
            ctx.log("No explicit Java runtime found. Attempting system PATH fallback.", level="warning")

        ctx.mark_stage(f"{inst.loader} {inst.loader_version or 'latest'}")

        if inst.loader == "fabric":
            ok = mgr.install_fabric(
                inst.version_id, inst.loader_version, inst.game_dir, java_path=java, cb_log=ctx.log
            )
            if ok and not (inst.loader_version or "").strip() and mgr.last_fabric_loader_version:
                inst.loader_version = mgr.last_fabric_loader_version
                save_instance(inst)
                ctx.log(f"Recorded Fabric loader version: {inst.loader_version}")
        elif inst.loader == "quilt":
            ok = mgr.install_quilt(
                inst.version_id, inst.loader_version, inst.game_dir, java_path=java, cb_log=ctx.log
            )
        elif inst.loader == "forge":
            forge_version = inst.loader_version
            if not forge_version:
                candidates = mgr.get_forge_versions(inst.version_id)
                if not candidates:
                    raise RuntimeError(f"No Forge build found for {inst.version_id}")
                forge_version = candidates[0]
                inst.loader_version = forge_version
                save_instance(inst)
                ctx.log(f"Resolved Forge version: {forge_version}")
            ok = mgr.install_forge(
                inst.version_id, forge_version, inst.game_dir, java, cb_log=ctx.log
            )
        else:  # NeoForge
            if not inst.loader_version:
                raise RuntimeError("NeoForge requires an explicit loader_version")
            ok = mgr.install_neoforge(
                inst.version_id, inst.loader_version, inst.game_dir, java, cb_log=ctx.log
            )

        if not ok:
            raise RuntimeError(f"Failed to install {inst.loader} for {inst.version_id}")
        ctx.check_cancelled(f"after {inst.loader} install")

    ctx.mark_stage("finalizing")
    from sidecar.services.repair import check_files
    check_files(ctx, inst)
    ctx.log(f"'{inst.name}' is ready to play")
    return {"instance": serialize(inst)}
