from __future__ import annotations

import os
from pathlib import Path
from shutil import which
from typing import Iterator

from loguru import logger

from sidecar.utils.path_resolver import get_runtimes_dir
from .models import JavaInstall
from .probe import get_java_info, to_console_java_exe

_SCAN_ROOTS = (
    r'C:\Program Files\Java', r'C:\Program Files\Eclipse Adoptium',
    r'C:\Program Files\Microsoft', r'C:\Program Files\Zulu',
    r'C:\Program Files\BellSoft\LibericaJDK', r'C:\Program Files (x86)\Java',
)
_REGISTRY_KEYS = (
    r'SOFTWARE\JavaSoft\Java Runtime Environment', r'SOFTWARE\JavaSoft\JRE',
    r'SOFTWARE\JavaSoft\Java Development Kit', r'SOFTWARE\JavaSoft\JDK',
    r'SOFTWARE\WOW6432Node\JavaSoft\Java Runtime Environment', r'SOFTWARE\WOW6432Node\JavaSoft\JRE',
    r'SOFTWARE\Eclipse Adoptium\JRE', r'SOFTWARE\Eclipse Foundation\JDK',
)


def _registry_homes() -> Iterator[Path]:
    try:
        import winreg
    except ImportError:
        return
    for key in _REGISTRY_KEYS:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as root:
                for index in range(winreg.QueryInfoKey(root)[0]):
                    try:
                        with winreg.OpenKey(root, winreg.EnumKey(root, index)) as entry:
                            home, _ = winreg.QueryValueEx(entry, 'JavaHome')
                            if isinstance(home, str) and home:
                                yield Path(home)
                    except OSError:
                        continue
        except OSError:
            continue


def _executables(root: Path) -> Iterator[Path]:
    try:
        if not root.is_dir():
            return
        yield root / 'bin' / 'java.exe'
        for child in sorted(root.iterdir()):
            if child.is_dir() and not child.name.startswith('.'):
                yield child / 'bin' / 'java.exe'
    except OSError as exc:
        logger.debug(f'Cannot scan {root}: {exc}')


def _candidates() -> Iterator[tuple[Path, str]]:
    home = os.environ.get('JAVA_HOME', '').strip()
    if home:
        for exe in _executables(Path(home)):
            yield exe, 'env_java_home'
    on_path = which('java')
    if on_path:
        yield Path(to_console_java_exe(on_path)), 'system_path'
    for root in _registry_homes():
        for exe in _executables(root):
            yield exe, 'registry'
    for root in _SCAN_ROOTS:
        for exe in _executables(Path(root)):
            yield exe, 'system'
    runtimes = get_runtimes_dir()
    try:
        for child in sorted(runtimes.iterdir()):
            if not child.name.startswith('.'):
                for exe in _executables(child):
                    yield exe, 'phantomx'
    except OSError as exc:
        logger.debug(f'Cannot scan managed runtimes: {exc}')


def scan_java_installations() -> list[JavaInstall]:
    seen: set[Path] = set()
    results: list[JavaInstall] = []
    for exe, source in _candidates():
        try:
            if not exe.is_file():
                continue
            key = exe.resolve()
        except OSError:
            continue
        if key in seen:
            continue
        seen.add(key)
        info = get_java_info(exe)
        if info:
            results.append({**info, 'source': source})
    logger.info(f'Java scan found {len(results)} installation(s)')
    return results
