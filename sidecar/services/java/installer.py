from __future__ import annotations

import tempfile
import threading
import zipfile
import zlib
from pathlib import Path
from typing import Any

import requests
from loguru import logger

from sidecar.services.core_service import save_settings
from sidecar.services.tasks import TaskContext, start_task
from sidecar.utils.file_ops import safe_rename, safe_rmtree
from sidecar.utils.path_resolver import get_runtimes_dir
from .downloader import download_archive
from .extractor import extract_runtime
from .models import JavaInfo, SUPPORTED_JAVA_MAJORS
from .probe import get_java_info
from .sources import download_sources

_locks = {major: threading.Lock() for major in SUPPORTED_JAVA_MAJORS}


def _stage(major: int, work: Path, ctx: TaskContext) -> tuple[Path, JavaInfo]:
    ctx.mark_stage('resolve Java sources')
    ctx.progress(0, 100, f'Fetching Java {major} metadata…')
    sources = download_sources(major, ctx)
    archive = work / 'runtime.zip'
    last_error = ''
    for index, source in enumerate(sources, 1):
        staged = work / f'candidate-{index}'
        ctx.mark_stage(f'download Java {major}: {source.label}')
        ctx.log(f'Source {index}/{len(sources)}: {source.label}')
        ctx.progress(5, 100, f'Downloading Java {major}…')
        try:
            download_archive(source, archive, ctx)
            ctx.mark_stage('extract Java')
            ctx.progress(90, 100, 'Extracting Java…')
            extract_runtime(archive, staged, ctx)
            ctx.mark_stage('verify Java')
            ctx.progress(95, 100, 'Verifying Java…')
            info = get_java_info(staged / 'bin' / 'java.exe')
            if not info or info['major'] != major:
                raise OSError(f'Expected Java {major}, got {info["major"] if info else "unknown"}')
            return staged, info
        except (requests.RequestException, OSError, zipfile.BadZipFile, zlib.error, EOFError) as exc:
            ctx.check_cancelled()
            last_error = f'{source.label}: {exc}'
            ctx.log(last_error, level='warning')
            safe_rmtree(staged).unwrap()
    raise RuntimeError(f'Không thể cài Java {major}. Lỗi cuối: {last_error}')


def _activate(staged: Path, dest: Path, ctx: TaskContext) -> dict[str, Any]:
    # Keep the backup outside the temporary workspace so even failed rollback preserves it.
    backup = dest.with_name(f'{staged.parent.name}.previous')
    ctx.mark_stage('activate Java')
    had_previous = dest.exists()
    if had_previous:
        safe_rename(dest, backup).unwrap()
    installed = False
    try:
        safe_rename(staged, dest).unwrap()
        installed = True
        ctx.check_cancelled()
        settings = save_settings({'java_path': str(dest / 'bin' / 'java.exe')})
    except Exception:
        try:
            if installed:
                safe_rename(dest, staged).unwrap()
            if had_previous:
                safe_rename(backup, dest).unwrap()
        except OSError as exc:
            logger.error(f'Java rollback failed for {dest}, backup path: {backup}: {exc}')
            raise
        raise
    if had_previous:
        result = safe_rmtree(backup)
        if not result.ok:
            logger.warning(f'Could not remove old Java runtime {backup}: {result.error}')
    return settings


def _install(major: int, ctx: TaskContext) -> dict[str, Any]:
    lock = _locks[major]
    if not lock.acquire(blocking=False):
        raise RuntimeError(f'Java {major} đang được cài đặt.')
    try:
        root = get_runtimes_dir()
        root.mkdir(parents=True, exist_ok=True)
        dest = root / f'jre-{major}'
        with tempfile.TemporaryDirectory(dir=root, prefix=f'.jre-{major}-', ignore_cleanup_errors=True) as tmp:
            staged, info = _stage(major, Path(tmp), ctx)
            settings = _activate(staged, dest, ctx)
        ctx.log(f'Java {major} installed: {info["version_string"]}')
        ctx.progress(100, 100, f'Java {major} ready')
        return {
            'major': major, 'path': str(dest / 'bin' / 'java.exe'),
            'version_string': info['version_string'], 'dest': str(dest), 'settings': settings,
        }
    finally:
        lock.release()


def download_java(major: int) -> str:
    if major not in _locks:
        raise ValueError(f'Unsupported Java version: {major}')
    return start_task(lambda ctx: _install(major, ctx), name=f'java-download-{major}')
