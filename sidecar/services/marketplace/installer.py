from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from loguru import logger

from sidecar.services.tasks import TaskContext
from sidecar.utils.file_ops import safe_file_operation

from .client import USER_AGENT, _SESSION
from .compatibility import validate_mod_compat


def install_mod_task(
    instance_name: str,
    filename: str,
    download_url: str,
    project_title: str,
    source: str,
    ctx: TaskContext,
    *,
    version_loaders: Optional[List[str]] = None,
    version_game_versions: Optional[List[str]] = None,
) -> Dict[str, Any]:
    from sidecar.services import instances as inst_svc

    instance = inst_svc.get_instance(instance_name)

    if inst_svc.is_running(instance_name):
        raise RuntimeError(
            f"Instance '{instance_name}' đang chạy game. "
            "Vui lòng tắt game Minecraft trước khi cài đặt mod mới vào thư mục mods/."
        )

    validate_mod_compat(instance, filename, version_loaders, version_game_versions)

    inst_dir = Path(instance.game_dir)
    mods_dir = inst_dir / "mods"
    mods_dir.mkdir(parents=True, exist_ok=True)
    target_file = mods_dir / filename

    ctx.mark_stage("download mod")
    ctx.log(f"Starting installation of '{project_title}' ({source}) into instance '{instance_name}'…")
    ctx.progress(0, 100, f"Preparing to download {filename}…")

    if not download_url:
        raise ValueError(f"No valid download URL provided for {filename}.")

    ctx.check_cancelled()

    logger.info(f"Downloading mod from {download_url} to {target_file}")
    ctx.log("Connecting to download server…")

    headers = {"User-Agent": USER_AGENT}

    resp = _SESSION.get(download_url, headers=headers, stream=True, timeout=(10, 30))
    temp_file = None

    downloaded = 0
    chunk_size = 65536

    try:
        resp.raise_for_status()
        total_size = int(resp.headers.get('content-length', 0))
        with tempfile.NamedTemporaryFile(dir=mods_dir, suffix='.part', delete=False) as f:
            temp_file = Path(f.name)
            for chunk in resp.iter_content(chunk_size=chunk_size):
                ctx.check_cancelled()
                if chunk:
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total_size > 0:
                        percent = int((downloaded / total_size) * 100)
                        ctx.progress(
                            downloaded,
                            total_size,
                            f"Downloading {filename} ({percent}%)",
                        )

        ctx.check_cancelled()
        if not downloaded or (total_size and not resp.headers.get('Content-Encoding') and downloaded != total_size):
            raise OSError(f'Incomplete mod download: {filename} ({downloaded}/{total_size} bytes)')
        ctx.progress(100, 100, "Finalizing file…")

        def _commit_file():
            ctx.check_cancelled()
            temp_file.replace(target_file)

        # Serialize replacement with launch/repair without holding a lock during HTTP.
        with inst_svc.preparation(instance):
            res = safe_file_operation(_commit_file, missing_ok=False)
        if not res.ok:
            raise OSError(f"Failed to move downloaded mod into place: {res.error}")

    finally:
        resp.close()
        try:
            if temp_file is not None:
                temp_file.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning(f'Cannot remove {temp_file}: {exc}')

    ctx.log(f"Successfully installed '{filename}' ({downloaded // 1024} KB) into '{instance_name}'.")
    logger.info(f"Mod installed: {target_file}")

    return {
        "success": True,
        "instance_name": instance_name,
        "filename": filename,
        "size": downloaded,
        "path": str(target_file),
    }
