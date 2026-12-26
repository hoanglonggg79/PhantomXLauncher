from __future__ import annotations

import subprocess
import time
from pathlib import Path

import minecraft_launcher_lib as mcll
import requests
from loguru import logger

from .instances import Instance
from .versions import resolve_launch_version


class LoaderMixin:
    FABRIC_META = "https://meta.fabricmc.net/v2/versions/loader/{mc_version}"
    FORGE_MAVEN = "https://files.minecraftforge.net/net/minecraftforge/forge/promotions_slim.json"
    QUILT_META = "https://meta.quiltmc.org/v3/versions/loader/{mc_version}"

    @property
    def last_fabric_loader_version(self) -> str:
        # The sidecar shares one manager between concurrent install tasks.
        return getattr(self._install_state, "fabric_version", "")

    def is_loader_installed(self, instance: "Instance") -> bool:
        if instance.loader == "vanilla":
            return self.is_version_installed(instance.version_id, instance.game_dir)
        return resolve_launch_version(instance) != instance.version_id

    def install_fabric(
        self,
        mc_version: str,
        loader_version: str,
        game_dir: str,
        java_path: str = "",
        cb_log=None,
    ) -> bool:
        try:
            # Resolve the loader version BEFORE installing, never hand mcll a bare
            # `None`: that made the log line read "loader=None" and left nothing
            # behind to persist or validate against.
            lv = (loader_version or "").strip() or self.resolve_fabric_loader(mc_version)
            if not lv:
                logger.warning(
                    f"install_fabric: no loader version could be resolved for MC {mc_version}; "
                    "letting minecraft-launcher-lib pick its own latest"
                )
            if cb_log:
                cb_log(f"🧵 Đang cài Fabric {lv or 'latest'} cho phiên bản {mc_version}…")
            jp = java_path.strip() or None
            if jp and jp.lower().endswith("javaw.exe"):
                jp = jp[:-9] + "java.exe"
            mcll.fabric.install_fabric(mc_version, game_dir, loader_version=lv or None, java=jp)
            logger.info(f"Fabric installed: mc={mc_version} loader={lv or '(mcll latest)'}")

            # Validate: the profile folder mcll writes is
            # versions/fabric-loader-<loader>-<mc>. If nothing like it exists the
            # install did not really land, so report failure instead of success.
            if lv and not self.fabric_profile_installed(mc_version, lv, game_dir):
                logger.error(
                    f"install_fabric: profile fabric-loader-{lv}-{mc_version} missing after install"
                )
                if cb_log:
                    # Single argument on purpose: the legacy PyQt path passes
                    # `signal.emit`, which takes exactly one str.
                    cb_log(f"❌ Không thấy profile fabric-loader-{lv}-{mc_version} sau khi cài.")
                return False
            self._install_state.fabric_version = lv
            return True
        except (OSError, RuntimeError, subprocess.SubprocessError) as e:
            logger.exception(f"install_fabric: {e}")
            if cb_log:
                cb_log(f"❌ Lỗi cài đặt Fabric: {e}")
            return False

    def resolve_fabric_loader(self, mc_version: str) -> str:
        """
        Concrete Fabric loader build for an MC version (newest first).

        Falls back to the global latest loader when Fabric's meta has no entry for
        this version, and to "" when the network is unreachable.
        """
        versions = self.get_fabric_loaders(mc_version)
        if versions:
            return versions[0]
        try:
            latest = mcll.fabric.get_latest_loader_version()
            logger.warning(
                f"resolve_fabric_loader: Fabric meta has no loader list for {mc_version}, "
                f"using global latest {latest}"
            )
            return latest or ""
        except (OSError, ValueError, KeyError, IndexError) as e:
            logger.warning(f"resolve_fabric_loader: {e}")
            return ""

    def fabric_profile_installed(self, mc_version: str, loader_version: str, game_dir: str) -> bool:
        profile = f"fabric-loader-{loader_version}-{mc_version}"
        metadata = Path(game_dir) / "versions" / profile / f"{profile}.json"
        return metadata.is_file() and metadata.stat().st_size > 0

    def install_forge(
        self,
        mc_version: str,
        forge_version: str,
        game_dir: str,
        java_path: str,
        cb_log=None,
    ) -> bool:
        try:
            if cb_log:
                cb_log(f"⚙️  Đang cài Forge {forge_version} cho phiên bản {mc_version}…")
            version_str = f"{mc_version}-{forge_version}" if forge_version else mc_version
            mcll.forge.install_forge_version(version_str, game_dir, java=java_path)
            logger.info(f"Forge đã được cài đặt: {version_str}")
            return True
        except PermissionError as pe:
            logger.warning(f"install_forge PermissionError (retrying): {pe}")
            if cb_log:
                cb_log(f"⚠️  Lỗi quyền — đang thử lại trong 2 giây…")
            time.sleep(2)
            try:
                mcll.forge.install_forge_version(version_str, game_dir, java=java_path)
                logger.info(f"Forge đã được cài đặt (thử lại): {version_str}")
                return True
            except (OSError, RuntimeError, subprocess.SubprocessError) as e2:
                logger.error(f"install_forge retry failed: {e2}")
                if cb_log:
                    cb_log(f"❌ Forge lỗi (thử lại): {e2}")
                return False
        except (OSError, RuntimeError, subprocess.SubprocessError) as e:
            logger.error(f"install_forge: {e}")
            if cb_log:
                cb_log(f"❌ Forge lỗi: {e}")
            return False

    def get_fabric_loaders(self, mc_version: str) -> list:
        try:
            url = self.FABRIC_META.format(mc_version=mc_version)
            r = self.session.get(url, timeout=10)
            r.raise_for_status()
            return [entry["loader"]["version"] for entry in r.json()]
        except (requests.RequestException, KeyError) as e:
            logger.warning(f"get_fabric_loaders: {e}")
            return []

    def get_forge_versions(self, mc_version: str) -> list:
        try:
            r = self.session.get(self.FORGE_MAVEN, timeout=10)
            r.raise_for_status()
            data = r.json().get("promos", {})
            versions = []
            for k, v in data.items():
                if k.startswith(mc_version + "-"):
                    versions.append(v)
            return sorted(set(versions), reverse=True)
        except requests.RequestException as e:
            logger.warning(f"get_forge_versions: {e}")
            return []

    def install_quilt(
        self,
        mc_version: str,
        loader_version: str,
        game_dir: str,
        java_path: str = "",
        cb_log=None,
    ) -> bool:
        try:
            if cb_log:
                cb_log(f"🪡 Đang cài đặt Quilt {loader_version or 'latest'} cho phiên bản {mc_version}…")
            lv = loader_version.strip() or None
            jp = java_path.strip() or None
            if jp and jp.lower().endswith("javaw.exe"):
                jp = jp[:-9] + "java.exe"
            installer = getattr(getattr(mcll, "quilt", None), "install_quilt", None)
            if installer is None:
                from minecraft_launcher_lib import mod_loader as _ml
                installer = _ml.get_mod_loader("quilt").install
            installer(mc_version, game_dir, loader_version=lv, java=jp)
            logger.info(f"Quilt đã được cài đặt: {mc_version}")
            return True
        except (OSError, RuntimeError, subprocess.SubprocessError) as e:
            logger.error(f"install_quilt failed: {e}")
            if cb_log:
                cb_log(f"❌ Quilt lỗi: {e}")
            return False

    def install_neoforge(
        self,
        mc_version: str,
        neoforge_version: str,
        game_dir: str,
        java_path: str = "",
        cb_log=None,
    ) -> bool:
        lv = neoforge_version.strip() or None
        full_neoforge = f"{mc_version}-{lv}" if lv else mc_version

        def install():
            installer = getattr(getattr(mcll, "neoforge", None), "install_neoforge_version", None)
            if installer is not None:
                return installer(full_neoforge, game_dir, java=java_path or None)
            from minecraft_launcher_lib import mod_loader
            return mod_loader.get_mod_loader("neoforge").install(
                mc_version, game_dir, loader_version=lv, java=java_path or None
            )

        try:
            if cb_log:
                cb_log(f"⚙️  Đang cài đặt NeoForge {neoforge_version} cho phiên bản {mc_version}…")
            install()
            logger.info(f"NeoForge đã được cài đặt: {full_neoforge}")
            return True
        except PermissionError as pe:
            logger.warning(f"install_neoforge PermissionError (retrying): {pe}")
            if cb_log:
                cb_log(f"⚠️  Lỗi quyền — đang thử lại trong 2 giây…")
            time.sleep(2)
            try:
                install()
                return True
            except (OSError, RuntimeError, subprocess.SubprocessError) as e2:
                logger.error(f"install_neoforge retry: {e2}")
                if cb_log:
                    cb_log(f"❌ NeoForge error (retry): {e2}")
                return False
        except (OSError, RuntimeError, subprocess.SubprocessError) as e:
            logger.error(f"install_neoforge failed: {e}")
            if cb_log:
                cb_log(f"❌ NeoForge lỗi: {e}")
            return False
