from __future__ import annotations

import uuid as _uuid_mod
from pathlib import Path

import minecraft_launcher_lib as mcll
from loguru import logger

from .settings import APP_NAME


class LaunchMixin:
    launcher_version: str

    def build_command(
        self,
        version_id: str,
        username: str,
        game_dir: str,
        max_ram: int,
        extra_jvm: str = "",
        java_path: str = "",
        uuid: str = "",
        token: str = "",
    ) -> list:
        java = java_path or self.find_java_for_version(version_id) or self.find_java() or "java"

        jvm_args = [
            f"-Xmx{max_ram}M",
            f"-Xms{min(512, max_ram // 4)}M",
            "-XX:+UseG1GC",
            "-XX:+ParallelRefProcEnabled",
            "-XX:MaxGCPauseMillis=200",
            "-XX:+UnlockExperimentalVMOptions",
            "-XX:+DisableExplicitGC",
            "-XX:+AlwaysPreTouch",
            "-XX:G1NewSizePercent=30",
            "-XX:G1MaxNewSizePercent=40",
            "-XX:G1HeapRegionSize=8M",
            "-XX:G1ReservePercent=20",
            "-XX:G1HeapWastePercent=5",
            "-XX:G1MixedGCCountTarget=4",
            "-XX:InitiatingHeapOccupancyPercent=15",
            "-XX:G1MixedGCLiveThresholdPercent=90",
            "-XX:G1RSetUpdatingPauseTimePercent=5",
            "-XX:SurvivorRatio=32",
            "-XX:+PerfDisableSharedMem",
            "-XX:MaxTenuringThreshold=1",
            "-Dusing.aikars.flags=https://mcflags.emc.gs",
            "-Dfile.encoding=UTF-8",
            "-Dstdout.encoding=UTF-8",
        ]
        if extra_jvm:
            jvm_args += extra_jvm.split()

        if not uuid:
            uuid = str(_uuid_mod.uuid3(_uuid_mod.NAMESPACE_DNS, username))

        options = {
            "username": username,
            "uuid": uuid,
            "token": token,
            "jvmArguments": jvm_args,
            "launcherName": APP_NAME,
            "launcherVersion": self.launcher_version,
        }
        cmd = mcll.command.get_minecraft_command(version_id, game_dir, options)

        if cmd:
            cmd[0] = java
        logger.debug(f"Launch command built ({len(cmd)} args), java={java}")
        return cmd

    def pre_launch_cleanup(self, game_dir: str, cb_log=None):
        removed = 0
        base = Path(game_dir)
        # World locks and temporary files may belong to Minecraft or mods.
        # Limit automatic housekeeping to old crash reports.
        crash_dir = base / "crash-reports"
        if crash_dir.exists():
            crashes = sorted(
                crash_dir.glob("crash-*.txt"),
                key=lambda f: f.stat().st_mtime,
                reverse=True,
            )
            for old in crashes[10:]:
                try:
                    old.unlink()
                    removed += 1
                except OSError as exc:
                    logger.warning(f'Cannot remove old crash report {old}: {exc}')
        if cb_log:
            cb_log(f"🧹 Pre-launch cleanup: removed {removed} old crash report(s)")
        logger.info(f"Pre-launch cleanup done ({removed} files) in {game_dir}")
