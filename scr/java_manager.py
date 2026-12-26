from __future__ import annotations

import json
import os
import platform
import subprocess
import shutil
from pathlib import Path
from typing import Optional, List

from loguru import logger
import minecraft_launcher_lib as mcll

from .settings import CONFIG_FILE
from .versions import required_java_for_mc
from .system_helpers import run_powershell_elevated_silent


class JavaManagerMixin:
    OPENJDK_WINGET_PACKAGES = {
        8: "Microsoft.OpenJDK.8", 17: "Microsoft.OpenJDK.17",
        21: "Microsoft.OpenJDK.21", 25: "Microsoft.OpenJDK.25",
    }

    def find_java(self) -> Optional[str]:
        return next(iter(self._scan_all_java_installs()), None)

    def required_java_for_mc(self, mc_version: str) -> int:
        return required_java_for_mc(mc_version)

    def find_java_for_version(self, mc_version: str) -> Optional[str]:
        target = self.required_java_for_mc(mc_version)
        graded = []
        for path in self._scan_all_java_installs():
            major = self.java_version(path)
            if major == target:
                return path
            if major is not None:
                graded.append((major, path))
        sufficient = [(v, jp) for v, jp in graded if v >= target]
        if sufficient:
            return min(sufficient, key=lambda pair: pair[0])[1]
        if graded:
            return max(graded, key=lambda pair: pair[0])[1]
        return None

    def _scan_all_java_installs(self) -> List[str]:
        candidates = []
        try:
            java_infos = mcll.java_utils.find_system_java_versions_information()
            for info in java_infos:
                p = info.get("path") if isinstance(info, dict) else getattr(info, "path", None)
                if p and Path(p).is_file():
                    candidates.append(str(p))
        except (ImportError, OSError, subprocess.SubprocessError) as e:
            logger.debug(f"mcll java_utils: {e}")

        jh = os.environ.get("JAVA_HOME")
        if jh:
            jp = Path(jh) / ("bin/java.exe" if platform.system() == "Windows" else "bin/java")
            if jp.is_file():
                candidates.append(str(jp))

        java_exe = "java.exe" if platform.system() == "Windows" else "java"
        found = shutil.which(java_exe)
        if found:
            candidates.append(found)

        if platform.system() == "Windows":
            prog_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            for base in [prog_files / "Microsoft", prog_files / "Eclipse Adoptium", prog_files / "Java"]:
                if base.is_dir():
                    for jdk_dir in sorted(base.iterdir(), reverse=True):
                        jp = jdk_dir / "bin" / "java.exe"
                        if jp.is_file():
                            candidates.append(str(jp))
            try:
                import winreg
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\JavaSoft\JDK") as key:
                    i = 0
                    while True:
                        try:
                            sub = winreg.EnumKey(key, i)
                            i += 1
                            try:
                                with winreg.OpenKey(key, sub) as subkey:
                                    home, _ = winreg.QueryValueEx(subkey, "JavaHome")
                                    jp = Path(home) / "bin" / "java.exe"
                                    if jp.is_file():
                                        candidates.append(str(jp))
                            except OSError:
                                pass
                        except OSError:
                            break
            except (ImportError, OSError) as e:
                logger.debug(f"Registry Java lookup failed: {e}")
        return list(dict.fromkeys(candidates))

    def java_version(self, java_path: str) -> Optional[int]:
        """Report only the requested runtime, never a different Java on PATH."""
        import re

        if not java_path or not Path(java_path).is_file():
            return None
        try:
            result = subprocess.run(
                [java_path, "-version"], capture_output=True, text=True, timeout=5,
                encoding="utf-8", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.SubprocessError) as exc:
            logger.warning(f"Cannot probe Java {java_path}: {exc}")
            return None
        output = (result.stderr or "") + (result.stdout or "")
        match = re.search(r'version\s+"(?:1\.)?(\d+)', output, re.I)
        return int(match[1]) if match and result.returncode == 0 else None

    def check_java(self, java_path: str = "") -> tuple[bool, str]:
        jp = java_path.strip() if java_path else ""
        if not jp:
            if CONFIG_FILE.exists():
                try:
                    cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                    if not isinstance(cfg, dict):
                        raise ValueError('Expected config.json to contain an object')
                    jp = str(cfg.get('java_path') or '').strip()
                except (OSError, ValueError) as e:
                    logger.warning(f"Config load error in check_java: {e}")
                    return False, f'Không đọc được config.json: {e}'

        if jp:
            if Path(jp).exists():
                v = self.java_version(jp)
                if v is None:
                    return False, f'Không xác định được phiên bản Java ({jp})'
                return True, f"✅ Java {v} (Tùy chỉnh) "
            else:
                logger.warning(f"Customized Java path not found: {jp}. Falling back to system Java.")

        jp = self.find_java()
        if not jp:
            return False, "❌ Không tìm thấy Java — Hãy cài đặt Java trong setting"
        v = self.java_version(jp)
        if v is None:
            return False, f"⚠️  Có Java nhưng phiên bản không thể xác định được ({jp})"
        return True, f"✅ Java {v} — {jp}"

    def get_available_java_runtimes(self) -> list:
        try:
            return mcll.runtime.get_available_runtimes()
        except (OSError, ValueError) as e:
            logger.error(f"get_available_java_runtimes failed: {e}")
            return []

    def install_openjdk_winget(
        self,
        java_version: int,
        cb_log=None,
    ) -> Optional[str]:
        pkg = self.OPENJDK_WINGET_PACKAGES.get(java_version)
        if not pkg:
            if cb_log:
                cb_log(f"❌ Không hỗ trợ cài đặt Java {java_version} qua Winget.")
            return None

        if platform.system() != "Windows":
            if cb_log:
                cb_log("⚠️ Winget chỉ khả dụng trên Windows. Đang thử tải Mojang runtime...")
            return self.install_java_runtime_mojang(java_version, cb_log=cb_log)

        if cb_log:
            cb_log(f"☕ Đang cài đặt OpenJDK {java_version} qua Winget ({pkg})…")
            cb_log("🔐 Cửa sổ UAC có thể xuất hiện — vui lòng chấp nhận để tiếp tục.")

        cmd = (
            f"winget install {pkg} --silent "
            f"--accept-package-agreements --accept-source-agreements"
        )

        try:
            rc, output = run_powershell_elevated_silent(cmd, cb_log=cb_log)
        except (OSError, subprocess.SubprocessError) as e:
            logger.error(f"install_openjdk_winget elevated powershell failed: {e}")
            if cb_log:
                cb_log(f"❌ Lỗi khi chạy Winget: {e}")
            return None

        if rc != 0:
            logger.error(f"winget install {pkg} failed with exit code {rc}")
            if cb_log:
                cb_log(f"❌ Winget cài đặt thất bại (mã lỗi {rc}).")
                cb_log(f"   Kiểm tra Log tab để biết chi tiết.")
            return None

        best = self._find_openjdk_by_major(java_version)
        if best:
            if cb_log:
                cb_log(f"✅ OpenJDK {java_version} đã được cài đặt thành công: {best}")
            self._update_java_path_in_config(best)
            return best

        if cb_log:
            cb_log("✅ Winget báo thành công nhưng chưa tìm thấy java.exe — thử làm mới PATH…")
        self._refresh_path_from_registry()
        best = self._find_openjdk_by_major(java_version)
        if best:
            if cb_log:
                cb_log(f"✅ OpenJDK {java_version} đã được cài đặt thành công: {best}")
            self._update_java_path_in_config(best)
            return best

        if cb_log:
            cb_log("⚠️ Không thể xác định đường dẫn Java mới — vui lòng kiểm tra thủ công.")
        return None

    def install_java_runtime_mojang(
        self, java_version: int, cb_log=None, cb_progress=None
    ) -> Optional[str]:
        runtime_map = {
            8: "java-runtime-legacy",
            17: "java-runtime-gamma",
            21: "java-runtime-delta",
            25: "java-runtime-epsilon",
        }
        runtime_name = runtime_map.get(java_version)
        if not runtime_name:
            if cb_log:
                cb_log(f"❌ Không hỗ trợ Java {java_version}.")
            return None

        if cb_log:
            cb_log(f"☕ Đang tải môi trường chạy Java (Mojang): {runtime_name}...")

        state = {"current": 0, "max": 0}

        def set_max(m):
            state["max"] = m
            if cb_progress:
                cb_progress(state["current"], m, "Đang tải...")

        def set_progress(c):
            state["current"] = c
            if cb_progress:
                cb_progress(c, state["max"], "Đang tải...")

        def set_status(s):
            if cb_log:
                cb_log(f"  {s}")

        try:
            mcll.runtime.install_jvm_runtime(
                runtime_name,
                self.game_dir,
                callback={
                    "setStatus": set_status,
                    "setProgress": set_progress,
                    "setMax": set_max,
                },
            )
            java_path = self._find_installed_java_path(self.game_dir, runtime_name)
            if java_path and cb_log:
                cb_log(f"✅ Cài đặt thành công: {java_path}")
            return java_path
        except (OSError, RuntimeError) as e:
            logger.error(f"install_java_runtime_mojang failed: {e}")
            if cb_log:
                cb_log(f"❌ Lỗi khi cài đặt môi trường chạy Java: {e}")
            return None

    def install_java_runtime(
        self,
        runtime_name: str,
        game_dir: str = None,
        cb_log=None,
        cb_progress=None,
    ) -> Optional[str]:
        name_to_ver = {
            "java-runtime-legacy": 8,
            "java-runtime-gamma": 17,
            "java-runtime-delta": 21,
            "java-runtime-epsilon": 25,
            "java-runtime-alpha": 8,
            "java-runtime-beta": 16,
        }
        java_version = name_to_ver.get(runtime_name)
        if java_version is None:
            try:
                java_version = int(runtime_name)
            except (TypeError, ValueError):
                java_version = None

        if java_version is None:
            if cb_log:
                cb_log(f"❌ Không xác định được phiên bản Java: {runtime_name}")
            return None

        return self.install_openjdk_winget(java_version, cb_log=cb_log)

    def _find_openjdk_by_major(self, java_version: int) -> Optional[str]:
        target = "java.exe" if platform.system() == "Windows" else "java"
        prog_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        search_dirs = []
        for base in [
            prog_files / "Microsoft",
            prog_files / "Eclipse Adoptium",
            prog_files / "Java",
            prog_files / "Eclipse Foundation",
        ]:
            if base.exists():
                search_dirs.append(base)
        for base in search_dirs:
            for jdk_dir in sorted(base.iterdir(), reverse=True):
                if jdk_dir.is_dir() and f"jdk-{java_version}" in jdk_dir.name.lower():
                    jp = jdk_dir / "bin" / target
                    if jp.exists():
                        return str(jp)
        runtime_base = Path(self.game_dir) / "runtime"
        if runtime_base.exists():
            for p in runtime_base.rglob(target):
                if p.is_file() and p.parent.name == "bin":
                    if f"jdk-{java_version}" in str(p).lower() or self.java_version(str(p)) == java_version:
                        return str(p)
        return None

    def _refresh_path_from_registry(self):
        if platform.system() != "Windows":
            return
        try:
            import winreg
            for hive, flag in [
                (winreg.HKEY_LOCAL_MACHINE, 0),
                (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
            ]:
                try:
                    with winreg.OpenKey(hive, r"SOFTWARE\JavaSoft\JDK", access=winreg.KEY_READ | flag) as key:
                        i = 0
                        while True:
                            try:
                                sub = winreg.EnumKey(key, i)
                                i += 1
                                try:
                                    with winreg.OpenKey(key, sub) as subkey:
                                        home, _ = winreg.QueryValueEx(subkey, "JavaHome")
                                        bin_dir = Path(home) / "bin"
                                        if bin_dir.exists():
                                            os.environ["PATH"] = (
                                                str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
                                            )
                                except OSError:
                                    pass
                            except OSError:
                                break
                except OSError:
                    pass
        except (ImportError, OSError) as e:
            logger.debug(f"Registry PATH refresh failed: {e}")

    def _update_java_path_in_config(self, java_path: str):
        from sidecar.services.core_service import save_settings
        save_settings({'java_path': java_path})

    def _find_installed_java_path(
        self, game_dir: str, runtime_name: str
    ) -> Optional[str]:
        runtime_dir = Path(game_dir) / "runtime" / runtime_name
        if not runtime_dir.exists():
            return None
        target = "java.exe" if platform.system() == "Windows" else "java"
        for p in runtime_dir.rglob(target):
            if p.is_file() and p.parent.name == "bin":
                return str(p)
        return None
