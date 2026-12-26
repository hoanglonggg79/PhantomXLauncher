from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

import minecraft_launcher_lib as mcll
from loguru import logger
from urllib3.exceptions import HTTPError as StreamError

from .downloads import (
    INSTALL_ATTEMPTS, MOJANG_UNREACHABLE_HINT, _apply_mcll_resilience,
    _fetch_manifest, ensure_version_json,
)


class MinecraftMixin:
    def get_versions(self, include_snapshots: bool = False) -> list:
        keep_types = {"release"}
        if include_snapshots:
            keep_types.add("snapshot")

        try:
            all_v = mcll.utils.get_version_list()
            res = [v for v in all_v if v.get("type") in keep_types]
            if res:
                return res
            logger.warning("mcll.utils.get_version_list returned 0 matching versions, attempting fallback.")
        except (OSError, ValueError, KeyError) as e:
            logger.warning(f"mcll.utils.get_version_list failed: {e}. Attempting direct Mojang manifest fallback.")

        # Fallback used to re-request the *same* legacy `launchermeta` host that
        # mcll just failed on, so it could never help. Go through the source
        # chain instead (piston-meta first, then mirrors).
        data = _fetch_manifest()
        if data:
            fallback_versions = [
                {
                    "id": item.get("id"),
                    "type": item.get("type"),
                    "releaseTime": item.get("releaseTime"),
                    "complianceLevel": item.get("complianceLevel", 0),
                }
                for item in data.get("versions", [])
                if item.get("type") in keep_types
            ]
            logger.info(f"Loaded {len(fallback_versions)} versions via manifest source chain.")
            return fallback_versions

        return []

    def is_version_installed(self, version_id: str, game_dir: str) -> bool:
        ver_dir = Path(game_dir) / "versions" / version_id
        jar = ver_dir / f"{version_id}.jar"
        json_f = ver_dir / f"{version_id}.json"
        ok = (not (Path(game_dir) / '.phantomx-incomplete').exists()
              and jar.is_file() and jar.stat().st_size > 0
              and json_f.is_file() and json_f.stat().st_size > 0)
        logger.debug(f"is_version_installed({version_id}): {ok}")
        return ok

    def install_vanilla(
        self, version_id: str, game_dir: str, cb_progress=None, cb_log=None
    ) -> bool:
        """
        Install (or repair) a vanilla version.

        mcll is idempotent — it skips every file whose SHA-1 already matches — so
        a transient network failure can simply be retried, and the retry resumes
        instead of starting over. Each attempt also benefits from the bounded
        concurrency and per-file retry installed by `_apply_mcll_resilience()`.
        """
        _apply_mcll_resilience()

        if cb_log:
            cb_log(f"📦 Đang cài đặt Minecraft {version_id}…")

        # Seed the version JSON ourselves. mcll only fetches the manifest when
        # this file is missing, and its fetch is a bare requests.get() with no
        # timeout against a single (often blocked) legacy host — which is what
        # made installs hang ~21s per attempt and then fail. Failing fast here
        # also avoids three pointless retries of a request we know cannot work.
        if ensure_version_json(version_id, game_dir) is None:
            logger.error(f"install_vanilla: cannot obtain version JSON for {version_id}")
            if cb_log:
                cb_log(f"❌ {MOJANG_UNREACHABLE_HINT}")
            return False

        def _cb(current, maximum, label):
            s = str(label or 'Đang tải…')
            if cb_progress:
                cb_progress(int(current or 0), int(maximum or 0), s)
            if cb_log and s:
                cb_log(f'  {s}')

        last_error: Optional[BaseException] = None

        for attempt in range(1, INSTALL_ATTEMPTS + 1):
            try:
                mcll.install.install_minecraft_version(
                    version_id, game_dir, callback={'setStatus': lambda s: _cb(0, 0, s)},
                )
                logger.info(f"Vanilla {version_id} đã được cài đặt vào {game_dir}")
                return True

            except (OSError, StreamError, RuntimeError) as e:
                last_error = e

            logger.warning(
                f"install_vanilla attempt {attempt}/{INSTALL_ATTEMPTS} failed: {last_error}"
            )

            if attempt < INSTALL_ATTEMPTS:
                # 1s/2s was far too short to outlive any real network hiccup.
                delay = min(3 * attempt, 15)
                if cb_log:
                    cb_log(f"⚠️ Lỗi khi tải (lần {attempt}/{INSTALL_ATTEMPTS}): {last_error}")
                    cb_log(f"🔄 Đang thử lại sau {delay}s…")
                time.sleep(delay)

        if last_error is None:
            last_error = RuntimeError("Install did not complete")

        logger.error(f"install_vanilla failed after {INSTALL_ATTEMPTS} attempts: {last_error}")
        if cb_log:
            cb_log(f"❌ Lỗi cài đặt: {last_error}")
        return False
