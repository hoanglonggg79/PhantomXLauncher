from __future__ import annotations

import json
import os
from pathlib import Path
import platform
import subprocess
from typing import Any, Dict, Optional, Tuple

from loguru import logger
import psutil
import requests

from sidecar.services.core_service import get_core, get_manager
from sidecar.utils import path_resolver

BUG_REPORT_WORKER_URL = "https://bugs-report.hoanglonggg79.workers.dev/"


def _java_status() -> Dict[str, Any]:
    core = get_core()
    check_java = getattr(core, "check_java", None)
    if callable(check_java):
        try:
            return check_java()
        except (OSError, subprocess.SubprocessError) as e:
            logger.debug(f"core.check_java() failed, falling back to manager: {e}")

    try:
        mgr = get_manager()
        ok, message = mgr.check_java()
        path = mgr.find_java() or ""
        major = mgr.java_version(path) if path else None
        return {
            "ok": bool(ok),
            "message": message,
            "path": path,
            "major": major,
        }
    except (OSError, subprocess.SubprocessError) as e:
        logger.debug(f"Manager java check failed: {e}")
        return {"ok": False, "message": str(e), "path": "", "major": None}


GPU_DETECT_TIMEOUT = 8

_gpu_cache: Optional[str] = None


def _gpu_from_registry() -> str:
    try:
        import winreg
    except ImportError:
        return ""

    names: list = []
    base = r"SYSTEM\CurrentControlSet\Control\Video"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as video:
            index = 0
            while True:
                try:
                    adapter = winreg.EnumKey(video, index)
                except OSError:
                    break
                index += 1
                try:
                    with winreg.OpenKey(video, rf"{adapter}\0000") as key:
                        desc, _ = winreg.QueryValueEx(key, "DriverDesc")
                        if desc and desc not in names:
                            names.append(str(desc).strip())
                except OSError:
                    continue
    except OSError:
        return ""

    return ", ".join(n for n in names if n)


def get_gpu_info() -> str:
    global _gpu_cache
    if _gpu_cache is not None:
        return _gpu_cache

    try:
        cmd = ["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name"]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=GPU_DETECT_TIMEOUT)
        if res.returncode == 0:
            lines = [line.strip() for line in res.stdout.strip().splitlines() if line.strip()]
            if lines:
                _gpu_cache = ", ".join(lines)
                return _gpu_cache
    except (OSError, subprocess.SubprocessError, UnicodeError) as e:
        logger.debug(f"PowerShell GPU detection failed: {e}")

    registry_names = _gpu_from_registry()
    if registry_names:
        logger.debug("GPU detection served from registry")
        _gpu_cache = registry_names
        return _gpu_cache

    try:
        cmd = ["wmic", "path", "win32_VideoController", "get", "name"]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=GPU_DETECT_TIMEOUT)
        if res.returncode == 0:
            lines = [line.strip() for line in res.stdout.strip().splitlines() if line.strip() and line.strip().lower() != "name"]
            if lines:
                _gpu_cache = ", ".join(lines)
                return _gpu_cache
    except (OSError, subprocess.SubprocessError, UnicodeError) as e:
        logger.debug(f"WMIC GPU detection failed: {e}")

    return "Unknown GPU"


def get_system_specs() -> Dict[str, str]:
    os_name = f"{platform.system()} {platform.release()} ({platform.architecture()[0]})"
    try:
        if platform.system() == "Windows":
            win_ver = platform.win32_ver()
            os_name = f"Windows {win_ver[0]} (Build {win_ver[1]} {win_ver[2]}) {platform.architecture()[0]}"
    except OSError as exc:
        logger.debug(f'Cannot read Windows build: {exc}')

    cpu_name = os.environ.get('PROCESSOR_IDENTIFIER') or platform.processor() or 'Unknown CPU'

    total_ram_gb = round(psutil.virtual_memory().total / (1024 ** 3), 1)
    ram_str = f"{total_ram_gb} GB"

    gpu_str = get_gpu_info()

    java_ver_str = "Not detected"
    try:
        java_status = _java_status()
        if java_status and java_status.get("ok") and java_status.get("major"):
            java_ver_str = f"Java {java_status.get('major')} ({java_status.get('path')})"
        elif java_status and java_status.get("ok"):
            java_ver_str = java_status.get("message") or "Java detected"
        elif java_status:
            java_ver_str = java_status.get("message", "Invalid Java")
    except (OSError, subprocess.SubprocessError) as e:
        logger.debug(f"Could not check Java status: {e}")

    return {
        "os": os_name,
        "cpu": cpu_name,
        "ram": ram_str,
        "gpu": gpu_str,
        "java_version": java_ver_str,
    }


def get_latest_log_info(max_lines: int = 40) -> Tuple[Optional[Path], str]:
    base_dir = path_resolver.get_base_dir()
    logs_dir = base_dir / "logs"
    sidecar_log = logs_dir / "sidecar.log"

    target_log = sidecar_log if sidecar_log.exists() else None

    instances_dir = path_resolver.get_instances_dir()
    if instances_dir.exists():
        recent_crashes = []
        for crash_file in instances_dir.glob("*/crash-reports/crash-*.txt"):
            try:
                recent_crashes.append((crash_file.stat().st_mtime, crash_file))
            except OSError as exc:
                logger.debug(f'Cannot inspect {crash_file}: {exc}')
        if recent_crashes:
            recent_crashes.sort(key=lambda x: x[0], reverse=True)
            target_log = recent_crashes[0][1]

    if not target_log or not target_log.exists():
        return None, "No logs available."

    try:
        with open(target_log, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
            snippet = "".join(lines[-max_lines:]) if lines else "Empty log file."
            return target_log, snippet
    except OSError as e:
        return target_log, f"Could not read log file: {e}"


def get_diagnostics_context() -> Dict[str, Any]:
    core = get_core()
    app_version = getattr(core, "APP_VERSION", "1.3.0")
    specs = get_system_specs()
    log_path, snippet = get_latest_log_info(40)

    return {
        "app_version": app_version,
        "specs": specs,
        "log_snippet": snippet,
        "log_file_name": target_log_name(log_path),
        "has_log_file": log_path is not None,
    }


def target_log_name(path: Optional[Path]) -> str:
    if not path:
        return ""
    return path.name


def submit_bug_report(
    title: str,
    description: str,
    steps: str = "",
    include_specs: bool = False,
    include_log: bool = True,
    website: str = "",
) -> Dict[str, Any]:
    if website != "":
        logger.warning("Bot honeypot triggered on submit_bug_report (website field populated).")
        return {"status": "error", "message": "Spam detected."}

    core = get_core()
    app_version = getattr(core, "APP_VERSION", "1.3.0")

    parts = []
    if title:
        parts.append(f"**Lỗi gặp phải:** {title}")
    if description:
        parts.append(f"**Mô tả chi tiết:**\n{description}")
    if steps:
        parts.append(f"**Các bước dẫn đến lỗi:**\n{steps}")

    full_message = "\n\n".join(parts) if parts else description
    if len(full_message.strip()) < 10:
        raise ValueError("Mô tả lỗi phải có tối thiểu 10 ký tự.")

    specs = get_system_specs() if include_specs else {}
    log_path, log_snippet = get_latest_log_info(40) if include_log else (None, "")

    payload = {
        "message": full_message,
        "app_version": app_version,
        "website": "",
        "include_specs": include_specs,
        "specs": specs,
        "include_log": include_log,
        "log_content": log_snippet if include_log else "",
    }

    logger.info(f"Submitting bug report to Worker: {BUG_REPORT_WORKER_URL} (include_specs={include_specs}, include_log={include_log})")

    if include_log and log_path and log_path.exists():
        try:
            with open(log_path, "rb") as lf:
                files = {
                    "log_file": (log_path.name, lf, "text/plain"),
                }
                data = {
                    "payload_json": json.dumps(payload, ensure_ascii=False),
                }
                resp = requests.post(BUG_REPORT_WORKER_URL, data=data, files=files, timeout=20)
        except OSError as e:
            logger.error(f"Error sending multipart bug report: {e}")
            raise RuntimeError(f"Không thể kết nối đến máy chủ báo cáo lỗi: {e}")
    else:
        try:
            headers = {"Content-Type": "application/json"}
            resp = requests.post(BUG_REPORT_WORKER_URL, headers=headers, json=payload, timeout=20)
        except requests.RequestException as e:
            logger.error(f"Error sending JSON bug report: {e}")
            raise RuntimeError(f"Không thể kết nối đến máy chủ báo cáo lỗi: {e}")

    logger.info(f"Bug report response: {resp.status_code} - {resp.text[:200]}")

    if resp.status_code == 200:
        try:
            return resp.json()
        except ValueError as exc:
            raise RuntimeError('Máy chủ không trả về xác nhận gửi báo cáo hợp lệ.') from exc
    else:
        try:
            err_data = resp.json()
            return {"status": "error", "message": err_data.get("message") or resp.text}
        except ValueError:
            return {"status": "error", "message": f"Máy chủ phản hồi mã lỗi HTTP {resp.status_code}."}
