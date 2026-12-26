from __future__ import annotations

import sys
import socket
import secrets
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from loguru import logger

from sidecar import session
from sidecar.logging_config import configure_logging


def get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))
        s.listen(1)
        port = s.getsockname()[1]
    return port


def start_parent_watchdog(check_interval: float = 2.5) -> None:
    import os
    import time
    import threading
    try:
        import psutil
    except ImportError:
        logger.warning("psutil not available, skipping parent process watchdog")
        return

    parent_pid = os.getppid()
    if parent_pid <= 1 or os.environ.get("PHANTOMX_DEV_MODE") == "1":
        logger.debug(f"Parent watchdog bypassed (parent_pid={parent_pid})")
        return

    try:
        parent_proc = psutil.Process(parent_pid)
        parent_name = parent_proc.name().lower()
        parent_create_time = parent_proc.create_time()
    except (psutil.NoSuchProcess, psutil.AccessDenied) as e:
        logger.warning(f"Could not inspect parent process {parent_pid}: {e}")
        return

    dev_parents = {"cmd.exe", "powershell.exe", "pwsh.exe", "bash.exe", "code.exe", "py.exe", "python.exe", "conhost.exe"}
    if parent_name in dev_parents:
        logger.info(f"Sidecar started from dev environment ({parent_name}, pid={parent_pid}), watchdog running in permissive mode")
        return

    logger.info(f"Parent process watchdog started for PID {parent_pid} ({parent_name})")

    def _watchdog_loop():
        while True:
            time.sleep(check_interval)
            try:
                if not psutil.pid_exists(parent_pid):
                    logger.warning(f"Parent process {parent_pid} died. Terminating sidecar.")
                    os._exit(0)

                proc = psutil.Process(parent_pid)
                if proc.name().lower() != parent_name or abs(proc.create_time() - parent_create_time) > 1.0:
                    logger.warning(f"Parent PID {parent_pid} was recycled ({proc.name()} != {parent_name}). Terminating sidecar.")
                    os._exit(0)

                if proc.status() in (psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD):
                    logger.warning(f"Parent process {parent_pid} is zombie/dead. Terminating sidecar.")
                    os._exit(0)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                logger.warning(f"Parent process {parent_pid} no longer accessible. Terminating sidecar.")
                os._exit(0)
            except (psutil.Error, OSError) as e:
                logger.debug(f"Watchdog check warning: {e}")

    t = threading.Thread(target=_watchdog_loop, daemon=True, name="ParentWatchdog")
    t.start()


def main():
    _SIDECAR_ROOT = Path(__file__).parent
    _PROJECT_ROOT = _SIDECAR_ROOT.parent
    if str(_PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(_PROJECT_ROOT))

    _SCR_ENV = _PROJECT_ROOT / "scr" / ".env"
    if _SCR_ENV.exists():
        load_dotenv(_SCR_ENV, override=True)

    _LOG_FILE = configure_logging()

    logger.info(f"PhantomX Sidecar starting - log: {_LOG_FILE}")

    start_parent_watchdog(2.5)

    try:
        import minecraft_launcher_lib._helper as _mcll_helper
        import minecraft_launcher_lib.utils as _mcll_utils
        if getattr(_mcll_helper, "_user_agent_cache", None) is None:
            _mcll_helper._user_agent_cache = "minecraft-launcher-lib/8.0"
        if getattr(_mcll_utils, "_version_cache", None) is None:
            _mcll_utils._version_cache = "8.0"
    except ImportError as exc:
        logger.warning(f'Cannot initialize launcher library compatibility defaults: {exc}')

    SESSION_TOKEN = secrets.token_hex(32)
    session.set_token(SESSION_TOKEN)

    PORT = get_free_port()
    logger.info(f"Allocated port: {PORT}")

    print(f"PHANTOMX_READY:{PORT}:{SESSION_TOKEN}", flush=True)
    logger.info("Handshake sent to Tauri")

    try:
        from sidecar.app import create_app

        app = create_app()
        uvicorn.run(
            app,
            host="127.0.0.1",
            port=PORT,
            log_level="info",
            log_config=None,
            access_log=False,
            reload=False,
        )
    except KeyboardInterrupt:
        logger.info("Sidecar shutting down (KeyboardInterrupt)")
    except Exception as e:
        logger.exception(f"Sidecar crashed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
