from __future__ import annotations

from pathlib import Path

from scr.versions import required_java_for_mc
from sidecar.utils.path_resolver import get_runtimes_dir
from .discovery import scan_java_installations
from .probe import get_java_info, to_console_java_exe


def resolve_java_executable(mc_version: str = '', custom_path: str = '') -> str:
    """Prefer a compatible user choice, then the managed runtime, then system Java."""
    target = required_java_for_mc(mc_version) if mc_version else 0
    pinned = to_console_java_exe(custom_path)
    pinned_major = 0
    if pinned and Path(pinned).is_file():
        info = get_java_info(pinned)
        if info:
            pinned_major = info['major']
            if pinned_major >= target:
                return pinned

    if target:
        managed = get_runtimes_dir() / f'jre-{target}' / 'bin' / 'java.exe'
        if managed.is_file():
            info = get_java_info(managed)
            if info and info['major'] == target:
                return str(managed)

    installs = scan_java_installations()
    if target:
        compatible = [item for item in installs if item['major'] >= target]
        if compatible:
            return min(compatible, key=lambda item: item['major'])['path']
    # Preserve the launcher's diagnostic for an installed but too-old Java.
    newest = max(installs, key=lambda item: item['major'], default=None)
    if newest and newest['major'] > pinned_major:
        return newest['path']
    return pinned if pinned_major else ''
