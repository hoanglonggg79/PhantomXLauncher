from __future__ import annotations

import hashlib
import platform
import subprocess
import winreg
from functools import lru_cache

from loguru import logger


def _run_powershell_cmd(cmd: str) -> str:
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if platform.system() == "Windows" else 0,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError, UnicodeError) as e:
        logger.debug(f"PowerShell command '{cmd}' failed: {e}")
    return ""


def _get_cpu_id() -> str:
    out = _run_powershell_cmd("(Get-CimInstance Win32_Processor).ProcessorId")
    if out:
        lines = [line.strip() for line in out.splitlines() if line.strip()]
        if lines:
            return lines[0]
    return ""


def _get_motherboard_uuid() -> str:
    uuid_out = _run_powershell_cmd("(Get-CimInstance Win32_ComputerSystemProduct).UUID")
    if uuid_out and uuid_out.strip() and "ffffffff" not in uuid_out.lower():
        return uuid_out.strip()

    board_out = _run_powershell_cmd("(Get-CimInstance Win32_BaseBoard).SerialNumber")
    if board_out and board_out.strip():
        return board_out.strip()

    return ""


def _get_disk_serial() -> str:
    disk_out = _run_powershell_cmd(
        "(Get-CimInstance Win32_DiskDrive | Where-Object { $_.Index -eq 0 }).SerialNumber"
    )
    if disk_out and disk_out.strip():
        return disk_out.strip()
    return ""


def _get_machine_guid_registry() -> str:
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Cryptography",
            0,
            winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
        ) as key:
            val, _ = winreg.QueryValueEx(key, "MachineGuid")
            if val and isinstance(val, str):
                return val.strip()
    except OSError as e:
        logger.debug(f"Registry MachineGuid read failed: {e}")
    return ""


@lru_cache(maxsize=1)
def get_hwid_hash() -> str:
    cpu = _get_cpu_id()
    board = _get_motherboard_uuid()
    disk = _get_disk_serial()
    reg_guid = _get_machine_guid_registry()

    raw_components = [
        cpu or "NO_CPU",
        board or "NO_BOARD",
        disk or "NO_DISK",
        reg_guid or "NO_REG",
    ]

    combined = "|".join(raw_components)
    hwid_hash = hashlib.sha256(combined.encode("utf-8")).hexdigest().lower()

    logger.debug(f"Generated SHA-256 HWID: {hwid_hash[:8]}...{hwid_hash[-8:]}")
    return hwid_hash
