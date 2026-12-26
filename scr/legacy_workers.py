from __future__ import annotations

import platform
import subprocess
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Optional
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

import minecraft_launcher_lib.microsoft_account as msa
from loguru import logger

from .instances import Instance
from .versions import resolve_launch_version

if TYPE_CHECKING:
    from .core import MinecraftManager

try:
    from PyQt6.QtCore import QThread, pyqtSignal, QObject, QUrl
    from PyQt6.QtGui import QDesktopServices
    QT_AVAILABLE = True
except ImportError:
    QT_AVAILABLE = False
    class QObject:
        pass
    class QThread:
        def __init__(self):
            pass
        def start(self):
            pass
    def pyqtSignal(*args, **kwargs):
        return None
    class QUrl:
        def __init__(self, url):
            self.url = url
    class QDesktopServices:
        @staticmethod
        def openUrl(url):
            pass


class Signals(QObject):
    log = pyqtSignal(str, str)
    progress = pyqtSignal(int, int, str)
    java_status = pyqtSignal(bool, str)
    versions_ok = pyqtSignal(list)
    dl_done = pyqtSignal(bool, str)
    game_exited = pyqtSignal(int)
    status_msg = pyqtSignal(str)


class MicrosoftAuthWorker(QThread):
    login_finished = pyqtSignal(dict)
    login_failed = pyqtSignal(str)

    def __init__(self, client_id: str, port: int = 28345, timeout: int = 300):
        super().__init__()
        self.client_id = client_id
        self.port = port
        self.timeout = timeout
        self.httpd: Optional[HTTPServer] = None

    def run(self):
        redirect_url = f"http://localhost:{self.port}"
        try:
            login_data = msa.get_secure_login_data(self.client_id, redirect_url)

            if isinstance(login_data, tuple):
                login_url, state, code_verifier = login_data
            else:
                login_url = login_data["url"]
                state = login_data["state"]
                code_verifier = login_data["code_verifier"]

            QDesktopServices.openUrl(QUrl(login_url))

            auth_code = self._run_local_auth_server(state)

            if not auth_code:
                self.login_failed.emit("Quá thời gian đăng nhập hoặc phiên bị hủy.")
                return

            account_info = msa.complete_login(
                self.client_id,
                None,
                redirect_url,
                auth_code,
                code_verifier,
            )
            self.login_finished.emit(account_info)

        except Exception as e:
            self.login_failed.emit(str(e))

    def _run_local_auth_server(
        self, state: str
    ) -> Optional[str]:
        auth_code = {"value": None}

        class AuthHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                query = parse_qs(urlparse(self.path).query)
                if query.get("code") and query.get("state") == [state]:
                    auth_code["value"] = query["code"][0]
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    html = """
                    <html>
                    <body style="font-family: Arial, sans-serif; text-align: center; margin-top: 50px;">
                        <h1 style="color: #2e7d32;">Đăng nhập thành công!</h1>
                        <p>Bạn có thể đóng tab này và quay lại <b>PhantomX Launcher</b> để chơi game.</p>
                    </body>
                    </html>
                    """
                    self.wfile.write(html.encode("utf-8"))
                else:
                    self.send_response(400)
                    self.end_headers()

            def log_message(self, format, *args):
                pass

        try:
            self.httpd = HTTPServer(("localhost", self.port), AuthHandler)
            self.httpd.timeout = 0.5
            start_time = time.time()

            while auth_code["value"] is None and (time.time() - start_time) < self.timeout:
                if self.isInterruptionRequested():
                    break
                self.httpd.handle_request()

            return auth_code["value"]

        except OSError as e:
            logger.error(f"Lỗi khởi chạy server local: {e}")
            return None
        finally:
            if self.httpd:
                self.httpd.server_close()


class InstallWorker(QThread):
    done = pyqtSignal(bool, str)
    log = pyqtSignal(str)
    prog = pyqtSignal(int, int, str)

    def __init__(self, mgr: MinecraftManager, instance: Instance):
        super().__init__()
        self.mgr = mgr
        self.instance = instance

    def run(self):
        inst = self.instance
        gdir = inst.game_dir
        Path(gdir).mkdir(parents=True, exist_ok=True)

        vanilla_ok = self.mgr.is_version_installed(inst.version_id, gdir)
        if vanilla_ok:
            self.log.emit(f"✅ Vanilla {inst.version_id} đã được cài đặt — bỏ qua tải xuống (không tải lại)")
            ok = True
        else:
            ok = self.mgr.install_vanilla(
                inst.version_id,
                gdir,
                cb_progress=lambda c, t, s: self.prog.emit(c, t, s),
                cb_log=self.log.emit,
            )
            if not ok:
                self.done.emit(False, inst.name)
                return

        jp = (
            self.mgr.find_java_for_version(inst.version_id)
            or self.mgr.find_java()
            or "java"
        )
        if jp and jp.lower().endswith("javaw.exe"):
            jp = jp[:-9] + "java.exe"

        if inst.loader == "fabric":
            ok = self.mgr.install_fabric(
                inst.version_id, inst.loader_version, gdir, java_path=jp, cb_log=self.log.emit
            )
        elif inst.loader == "forge":
            ok = self.mgr.install_forge(
                inst.version_id, inst.loader_version, gdir, jp, cb_log=self.log.emit
            )
        elif inst.loader == "quilt":
            ok = self.mgr.install_quilt(
                inst.version_id, inst.loader_version, gdir, java_path=jp, cb_log=self.log.emit
            )
        elif inst.loader == "neoforge":
            jp = (
                self.mgr.find_java_for_version(inst.version_id)
                or self.mgr.find_java()
                or "java"
            )
            ok = self.mgr.install_neoforge(
                inst.version_id,
                inst.loader_version,
                gdir,
                java_path=jp,
                cb_log=self.log.emit,
            )

        if ok:
            inst.save()
            self.log.emit(f"✅ Phiên bản '{inst.name}' sẵn sàng!")
            self.done.emit(True, inst.name)
        else:
            self.done.emit(False, inst.name)


class LaunchWorker(QThread):
    done = pyqtSignal(int)
    log = pyqtSignal(str)

    def __init__(
        self,
        mgr: MinecraftManager,
        instance: Instance,
        username: str,
        max_ram: int,
        extra_jvm: str = "",
        java_path: str = "",
        uuid: str = "",
        token: str = "",
    ):
        super().__init__()
        self.mgr = mgr
        self.instance = instance
        self.username = username
        self.max_ram = max_ram
        self.extra_jvm = extra_jvm
        self.java_path = java_path
        self.uuid = uuid
        self.token = token
        self._process: Optional[subprocess.Popen] = None
        self._stop_flag = threading.Event()

    def run(self):
        inst = self.instance
        try:
            self.mgr.pre_launch_cleanup(inst.game_dir, cb_log=self.log.emit)

            launch_vid = self._resolve_version_id(inst)
            self.log.emit(f"🚀 Đang khởi chạy '{inst.name}' ({launch_vid}) với tên {self.username}…")

            cmd = self.mgr.build_command(
                launch_vid,
                self.username,
                inst.game_dir,
                self.max_ram,
                self.extra_jvm,
                self.java_path,
                uuid=self.uuid,
                token=self.token,
            )

            kwargs: dict = dict(
                cwd=inst.game_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            if platform.system() == "Windows":
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

            self._process = subprocess.Popen(cmd, **kwargs)
            logger.info(f"Game PID: {self._process.pid}")

            for line in iter(self._process.stdout.readline, ""):
                if self._stop_flag.is_set():
                    break
                line = line.rstrip()
                if line and any(
                    s in line
                    for s in ["[CHAT]", "INFO", "WARN", "ERROR", "Exception", "Caused by"]
                ):
                    self.log.emit(f"🎮 {line}")
                elif line:
                    logger.debug(f"MC: {line}")

            rc = self._process.wait()
            msg = "✅ Đã thoát bình thường" if rc == 0 else f"⚠️ Thoát với code {rc}"
            self.log.emit(msg)
            logger.info(f"Game exited: rc={rc}")
            self.done.emit(rc)

        except Exception as e:
            logger.exception(f"LaunchWorker error: {e}")
            self.log.emit(f"❌ Lỗi khởi chạy: {e}")
            self.done.emit(-1)

    def _resolve_version_id(self, inst: Instance) -> str:
        version = resolve_launch_version(inst)
        if inst.loader != "vanilla" and version == inst.version_id:
            raise RuntimeError(f"Missing {inst.loader} profile for {inst.version_id}")
        return version

    def terminate(self):
        self._stop_flag.set()
        proc = self._process
        if proc is None:
            return
        if proc.poll() is None:
            logger.info("Đang kết thúc tiến trình game…")
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                logger.warning("Tiến trình trò chơi đã bị buộc dừng (SIGKILL)")


class ModSearchWorker(QThread):
    results_ready = pyqtSignal(list)
    error = pyqtSignal(str)

    def __init__(
        self,
        mgr: MinecraftManager,
        query: str,
        mc_version: str = "",
        loader: str = "",
    ):
        super().__init__()
        self.mgr = mgr
        self.query = query
        self.mc_version = mc_version
        self.loader = loader

    def run(self):
        try:
            results = self.mgr.search_modrinth(
                self.query, self.mc_version, self.loader
            )
            self.results_ready.emit(results)
        except Exception as e:
            self.error.emit(str(e))


class ModDownloadWorker(QThread):
    done = pyqtSignal(bool, str)
    log = pyqtSignal(str)
    prog = pyqtSignal(int, int, str)

    def __init__(
        self, mgr: MinecraftManager, url: str, filename: str, mods_dir: Path
    ):
        super().__init__()
        self.mgr = mgr
        self.url = url
        self.filename = filename
        self.mods_dir = mods_dir

    def run(self):
        ok = self.mgr.download_mod(
            self.url,
            self.filename,
            self.mods_dir,
            cb_progress=lambda c, t, s: self.prog.emit(c, t, s),
            cb_log=self.log.emit,
        )
        self.done.emit(ok, self.filename)


class JavaRuntimeWorker(QThread):
    progress = pyqtSignal(int, int, str)
    log = pyqtSignal(str)
    done = pyqtSignal(object)

    def __init__(self, mgr: MinecraftManager, runtime_name: str):
        super().__init__()
        self.mgr = mgr
        self.runtime_name = runtime_name

    def run(self):
        java_version = None
        name_to_ver = {
            "java-runtime-legacy": 8,
            "java-runtime-gamma": 17,
            "java-runtime-delta": 21,
            "java-runtime-epsilon": 25,
            "java-runtime-alpha": 8,
            "java-runtime-beta": 16,
        }
        if self.runtime_name in name_to_ver:
            java_version = name_to_ver[self.runtime_name]
        else:
            try:
                java_version = int(self.runtime_name)
            except (TypeError, ValueError):
                java_version = None

        if java_version is not None and java_version in self.mgr.OPENJDK_WINGET_PACKAGES:
            java_path = self.mgr.install_openjdk_winget(
                java_version,
                cb_log=self.log.emit,
            )
        else:
            java_path = self.mgr.install_java_runtime_mojang(
                java_version or 0,
                cb_log=self.log.emit,
                cb_progress=lambda c, t, s: self.progress.emit(c, t, s),
            )
        self.done.emit(java_path)
