from __future__ import annotations

import platform
import subprocess
from typing import Any, Dict, Optional

from loguru import logger

from scr.versions import resolve_launch_version
from sidecar.services.core_service import get_manager, load_settings
from sidecar.services.tasks import TaskContext, start_task
from .errors import InstanceError
from .paths import validate_name
from .process_registry import registry, is_running
from .repository import get_instance, prepare_current, save_instance
from .serialization import serialize


GAME_LOG_KEYWORDS = ("[CHAT]", "INFO", "WARN", "ERROR", "Exception", "Caused by")


def launch_instance(
    name: str,
    username: Optional[str] = None,
    ram: Optional[int] = None,
) -> Dict[str, Any]:
    inst = get_instance(name)
    if is_running(inst.name):
        raise InstanceError(f"'{inst.name}' is already running")

    settings = load_settings()
    auth_mode = str(settings.get("auth_mode") or "offline").lower()
    extra_jvm = str(settings.get("extra_jvm") or "")
    java_path = str(settings.get("java_path") or "")
    resolved_ram = int(ram or settings.get("ram") or 2048)

    session_uuid = ""
    session_token = ""

    if auth_mode == "elyby":
        from sidecar.services import elyby_auth, minecraft_runtime

        creds = elyby_auth.get_session_credentials()
        if not creds:
            raise InstanceError(
                "Chưa đăng nhập Ely.by. Mở Cài đặt → Tài khoản để đăng nhập.",
                status=401,
            )
        try:
            elyby_auth.refresh_session()
        except elyby_auth.ElybyAuthError as exc:
            raise InstanceError(str(exc), status=exc.status) from exc
        creds = elyby_auth.get_session_credentials()
        if not creds:
            raise InstanceError('Không đọc được phiên Ely.by sau khi làm mới.', status=401)

        minecraft_runtime.ensure_authlib_injector()
        extra_jvm = minecraft_runtime.prepend_authlib_jvm(extra_jvm)
        resolved_user = creds["username"]
        session_uuid = creds["uuid"]
        session_token = creds["access_token"]
    else:
        resolved_user = (username or settings.get("username") or "Player").strip() or "Player"

    def launch(ctx):
        with prepare_current(inst) as current:
            return _launch(
                ctx, current, resolved_user, resolved_ram, extra_jvm, java_path,
                session_uuid, session_token,
            )

    task_id = start_task(launch, name=f"launch-{inst.name}")
    return {"instance": serialize(inst), "task_id": task_id, "username": resolved_user}


def _launch(ctx: TaskContext, inst, *args, **kwargs) -> Dict[str, Any]:
    from sidecar.services.repair import check_files

    ctx.progress(0, 4, 'Kiểm tra và khôi phục file Minecraft...')
    check_files(ctx, inst)
    return _run_game(ctx, inst, *args, **kwargs)


def _run_game(
    ctx: TaskContext,
    inst,
    username: str,
    ram: int,
    extra_jvm: str,
    java_path: str,
    session_uuid: str = "",
    session_token: str = "",
) -> Dict[str, Any]:
    mgr = get_manager()
    mgr.pre_launch_cleanup(inst.game_dir, cb_log=ctx.log)

    launch_vid = resolve_launch_version(inst)
    ctx.log(f"Launching '{inst.name}' ({launch_vid}) as {username}")
    ctx.progress(1, 4, "Building launch command")

    try:
        from sidecar.services.java import (
            get_java_info,
            required_java_for_mc,
            resolve_java_executable,
        )

        effective_java = resolve_java_executable(inst.version_id, java_path)
        required_major = required_java_for_mc(inst.version_id)
        ctx.log(
            f"Java: {effective_java or 'java (PATH)'} "
            f"(Minecraft {inst.version_id} cần Java {required_major}+)"
        )
        if (effective_java or "").strip().lower() != (java_path or "").strip().lower():
            ctx.log(
                f"Java trong cài đặt ({java_path or 'trống'}) không phù hợp "
                f"với Minecraft {inst.version_id} — đã tự động chọn: {effective_java}",
                level="warning",
            )

        actual_major = (get_java_info(effective_java) or {}).get("major") if effective_java else None
        if actual_major and actual_major < required_major:
            raise RuntimeError(
                f"Java {actual_major} không thể chạy Minecraft {inst.version_id} "
                f"(class file cần Java {required_major}+). Mở Cài đặt → Java "
                f"Runtime rồi tải Java {required_major} để chơi phiên bản này."
            )
    except OSError as exc:
        raise RuntimeError(f'Không kiểm tra được Java: {exc}') from exc

    cmd = mgr.build_command(
        launch_vid,
        username,
        inst.game_dir,
        ram,
        extra_jvm,
        effective_java,
        uuid=session_uuid,
        token=session_token,
    )

    kwargs: Dict[str, Any] = dict(
        cwd=inst.game_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    if platform.system() == "Windows":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

    ctx.progress(2, 4, "Starting game process")
    ctx.check_cancelled()
    proc = subprocess.Popen(cmd, **kwargs)
    try:
        with registry.track(inst.name, proc) as game:
            rc = _monitor_game(ctx, inst, proc)
    finally:
        if proc.stdout is not None:
            proc.stdout.close()
        try:
            from sidecar.services.discord_rpc import get_discord_rpc_service
            get_discord_rpc_service().update_presence(status="idle")
        except Exception:
            logger.exception('Discord RPC idle update failed')

    ctx.progress(4, 4, "Game exited")
    ctx.log(f"Game exited with code {rc}")
    logger.info(f"Game exited: instance={inst.name} rc={rc}")
    return {"exit_code": rc, "stopped": game.stopped, "instance": serialize(inst)}


def _monitor_game(ctx: TaskContext, inst, proc: subprocess.Popen) -> int:
    ctx.log(f"Game started (pid {proc.pid})")
    ctx.progress(3, 4, "Game running")
    _touch_last_played(inst)

    try:
        from sidecar.services.discord_rpc import get_discord_rpc_service
        from sidecar.services import supporter
        sup_status = supporter.get_supporter_status()
        is_sup = bool(sup_status.get("valid", False))
        loader = getattr(inst, "loader", "vanilla") or "vanilla"
        mc_ver = getattr(inst, "version_id", "") or ""
        get_discord_rpc_service().update_presence(
            status="in_game",
            instance_name=inst.name,
            loader=loader,
            mc_version=mc_ver,
            is_supporter=is_sup,
        )
    except Exception:
        logger.exception('Discord RPC in_game update failed')

    if proc.stdout is not None:
        for line in iter(proc.stdout.readline, ""):
            line = line.rstrip()
            if not line:
                continue
            if any(k in line for k in GAME_LOG_KEYWORDS):
                ctx.log(line)
            else:
                logger.debug(f"MC: {line}")
    return proc.wait()


def _touch_last_played(inst) -> None:
    from datetime import datetime

    try:
        inst.last_played = datetime.now().isoformat()
        inst.play_count = int(getattr(inst, "play_count", 0) or 0) + 1
        save_instance(inst)
    except (OSError, ValueError, TypeError) as e:
        logger.warning(f"Could not update last_played for {inst.name}: {e}")


def stop_instance(name: str) -> Dict[str, Any]:
    clean = validate_name(name)
    registry.stop(clean)
    return {"name": clean, "stopped": True}
