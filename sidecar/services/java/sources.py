from __future__ import annotations

import re
from urllib.parse import urlsplit

import requests
from loguru import logger

from sidecar.services.tasks import TaskContext
from .models import DownloadSource

ADOPTIUM_API = 'https://api.adoptium.net/v3/assets/latest/{major}/hotspot'
ADOPTIUM_MIRRORS = (
    'https://mirrors.tuna.tsinghua.edu.cn/Adoptium',
    'https://mirrors.cernet.edu.cn/Adoptium',
)
MICROSOFT_JDK_URL = 'https://aka.ms/download-jdk/microsoft-jdk-{major}-windows-x64.zip'
HEADERS = {'User-Agent': 'PhantomX-Launcher/2.0'}


def _adoptium(major: int) -> tuple[str, DownloadSource] | None:
    try:
        response = requests.get(
            ADOPTIUM_API.format(major=major), headers=HEADERS, timeout=(15, 20),
            params={'os': 'windows', 'architecture': 'x64', 'image_type': 'jre', 'heap_size': 'normal'},
        )
        response.raise_for_status()
        package = response.json()[0]['binary']['package']
        name, url = package['name'], package['link']
        if not isinstance(name, str) or not name.endswith('.zip') or not isinstance(url, str) or not url:
            raise ValueError('Invalid Adoptium package')
        return name, DownloadSource(
            'Adoptium', url, int(package.get('size') or 0), str(package.get('checksum') or ''),
        )
    except (requests.RequestException, ValueError, IndexError, KeyError, TypeError) as exc:
        logger.warning(f'Cannot resolve Adoptium Java {major}: {exc}')
        return None


def _mirror_filename(major: int, ctx: TaskContext) -> str:
    pattern = rf'OpenJDK{major}U-jre_x64_windows_hotspot_[0-9A-Za-z._+\-]+\.zip'
    for base in ADOPTIUM_MIRRORS:
        ctx.check_cancelled()
        try:
            response = requests.get(f'{base}/{major}/jre/x64/windows/', headers=HEADERS, timeout=15)
            response.raise_for_status()
        except requests.RequestException as exc:
            logger.debug(f'Cannot read Java mirror index {base}: {exc}')
            continue
        names = re.findall(pattern, response.text)
        if names:
            return max(names, key=lambda name: tuple(map(int, re.findall(r'\d+', name))))
    return ''


def download_sources(major: int, ctx: TaskContext) -> list[DownloadSource]:
    sources: list[DownloadSource] = []
    asset = _adoptium(major)
    if asset:
        filename, official = asset
        sources.append(official)
        size, checksum = official.size, official.sha256
    else:
        ctx.log('Adoptium unavailable, checking mirrors…', level='warning')
        filename = _mirror_filename(major, ctx)
        size, checksum = 0, ''
    ctx.check_cancelled()
    if filename:
        for base in ADOPTIUM_MIRRORS:
            sources.append(DownloadSource(
                f'Mirror ({urlsplit(base).hostname})', f'{base}/{major}/jre/x64/windows/{filename}',
                size, checksum,
            ))
    # Microsoft distributes a different archive and does not need Adoptium metadata.
    if major in (17, 21, 25):
        sources.append(DownloadSource('Microsoft OpenJDK', MICROSOFT_JDK_URL.format(major=major)))
    if not sources:
        raise RuntimeError(f'Không tìm được nguồn tải Java {major}.')
    return sources
