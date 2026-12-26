from __future__ import annotations

import hashlib
from pathlib import Path

import requests

from sidecar.services.tasks import TaskContext
from .models import DownloadSource
from .sources import HEADERS


def download_archive(source: DownloadSource, target: Path, ctx: TaskContext) -> None:
    digest = hashlib.sha256()
    downloaded = 0
    with requests.get(source.url, headers=HEADERS, stream=True, timeout=(15, 60)) as response:
        response.raise_for_status()
        length = response.headers.get('Content-Length', '')
        # requests decodes encoded bodies; Content-Length then describes the wire bytes.
        wire_size = int(length) if length.isdecimal() and not response.headers.get('Content-Encoding') else 0
        total = source.size or wire_size
        with target.open('wb') as output:
            for chunk in response.iter_content(1 << 17):
                ctx.check_cancelled()
                if not chunk:
                    continue
                output.write(chunk)
                digest.update(chunk)
                downloaded += len(chunk)
                percent = min(90, 5 + 85 * downloaded // total) if total else 50
                ctx.progress(percent, 100, f'Downloading Java… {downloaded // (1024 * 1024)} MB')

    if not downloaded or any(size and downloaded != size for size in (source.size, wire_size)):
        raise OSError(f'Incomplete Java archive: {downloaded} bytes, expected {total}')
    if source.sha256 and digest.hexdigest() != source.sha256.lower():
        raise OSError('Java archive SHA-256 mismatch')
