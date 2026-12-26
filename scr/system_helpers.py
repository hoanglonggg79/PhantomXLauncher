from __future__ import annotations

import os
import platform
import shutil
import subprocess
import time
from pathlib import Path

from loguru import logger


def run_powershell_elevated_silent(command: str, cb_log=None) -> tuple[int, str]:
    if platform.system() != "Windows":
        try:
            r = subprocess.run(
                ["sh", "-c", command],
                capture_output=True, text=True, timeout=900,
            )
            return r.returncode, (r.stdout or "") + (r.stderr or "")
        except (OSError, subprocess.SubprocessError, UnicodeError) as e:
            logger.error(f"run_powershell_elevated_silent non-Windows failed: {e}")
            return -1, str(e)

    ps_cmd = (
        f"-NoProfile -NonInteractive -WindowStyle Hidden -Command "
        f"& {{ $ErrorActionPreference='Stop'; {command} | Out-String | Write-Output; "
        f"exit $LASTEXITCODE }}"
    )

    try:
        import ctypes
        if ctypes.windll.shell32.IsUserAnAdmin():
            if cb_log:
                cb_log("⚡ Đã có quyền Administrator — Vui lòng chờ cài đặt...")
            r = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", command],
                capture_output=True, text=True, timeout=900,
                encoding="utf-8", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            out = (r.stdout or "") + "\n" + (r.stderr or "")
            return r.returncode, out

        if cb_log:
            cb_log("🔐 Yêu cầu quyền Administrator… (Cửa sổ UAC sẽ xuất hiện) - Vui lòng cho phép UAC và chờ cài đặt")

        class _SHELLEXECUTEINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.c_ulong),
                ("fMask", ctypes.c_ulong),
                ("hwnd", ctypes.c_void_p),
                ("lpVerb", ctypes.c_wchar_p),
                ("lpFile", ctypes.c_wchar_p),
                ("lpParameters", ctypes.c_wchar_p),
                ("lpDirectory", ctypes.c_wchar_p),
                ("nShow", ctypes.c_int),
                ("hInstApp", ctypes.c_void_p),
                ("lpIDList", ctypes.c_void_p),
                ("lpClass", ctypes.c_wchar_p),
                ("hkeyClass", ctypes.c_void_p),
                ("dwHotKey", ctypes.c_ulong),
                ("hIcon", ctypes.c_void_p),
                ("hProcess", ctypes.c_void_p),
            ]

        SEE_MASK_NOCLOSEPROCESS = 0x00000040
        SW_HIDE = 0
        sei = _SHELLEXECUTEINFO()
        sei.cbSize = ctypes.sizeof(_SHELLEXECUTEINFO)
        sei.fMask = SEE_MASK_NOCLOSEPROCESS
        sei.lpVerb = "runas"
        sei.lpFile = "powershell.exe"
        sei.lpParameters = ps_cmd
        sei.nShow = SW_HIDE

        ok = ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei))
        if not ok:
            err = ctypes.GetLastError() or -1
            if err == 1223:
                if cb_log:
                    cb_log("❌ UAC bị hủy — không cài đặt được Java.")
                return 1223, "UAC cancelled by user"
            if cb_log:
                cb_log(f"❌ ShellExecuteExW thất bại (mã {err}).")
            return err, f"ShellExecuteExW failed with code {err}"

        hProc = sei.hProcess
        if hProc:
            try:
                handle = ctypes.c_void_p(hProc)
                if ctypes.windll.kernel32.WaitForSingleObject(handle, 0xFFFFFFFF) != 0:
                    raise ctypes.WinError()
                exit_code = ctypes.c_ulong(0)
                if not ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    raise ctypes.WinError()
                return int(exit_code.value), ""
            finally:
                ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(hProc))

        return -1, 'Cannot confirm elevated process exit status'

    except (OSError, subprocess.SubprocessError) as e:
        logger.error(f"run_powershell_elevated_silent failed: {e}")
        if cb_log:
            cb_log(f"❌ Lỗi khi chạy PowerShell nâng cao: {e}")
        return -1, str(e)


def open_path(path: str):
    try:
        if platform.system() == "Windows":
            os.startfile(path)
        elif platform.system() == "Darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except (OSError, subprocess.SubprocessError) as e:
        logger.error(f"open_path({path}): {e}")


def _safe_remove(path: Path, retries: int = 3, delay: float = 1.5):
    for attempt in range(retries):
        try:
            if path.exists():
                path.unlink()
            return
        except PermissionError:
            if attempt < retries - 1:
                time.sleep(delay)
            else:
                raise


def _safe_rmtree(path: Path, retries: int = 3, delay: float = 1.5):
    for attempt in range(retries):
        try:
            if path.exists():
                shutil.rmtree(path)
            return
        except PermissionError:
            if attempt < retries - 1:
                time.sleep(delay)
            else:
                raise


def _safe_move(src: Path, dst: Path, retries: int = 3, delay: float = 1.5):
    for attempt in range(retries):
        try:
            shutil.move(str(src), str(dst))
            return
        except PermissionError:
            if attempt < retries - 1:
                time.sleep(delay)
            else:
                raise
