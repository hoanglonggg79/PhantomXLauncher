from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .models import JavaInfo

_VERSION = re.compile(r'^\s*(?:openjdk|java)\s+version\s+"?(?:1\.)?(\d+)', re.IGNORECASE)


def to_console_java_exe(path_str: str) -> str:
    path = (path_str or '').strip()
    if Path(path).name.lower() == 'javaw.exe':
        return str(Path(path).with_name('java.exe'))
    return path


def get_java_info(java_exe: str | Path) -> JavaInfo | None:
    exe = to_console_java_exe(str(java_exe))
    if not exe:
        return None
    try:
        result = subprocess.run(
            [exe, '-version'], capture_output=True, timeout=8,
            encoding='utf-8', errors='replace',
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None

    # JAVA_TOOL_OPTIONS warnings can precede the real version or use the other stream.
    output = f'{result.stderr or ""}\n{result.stdout or ""}'
    for line in output.splitlines():
        match = _VERSION.search(line)
        if match:
            return {
                'path': exe,
                'version_string': line.strip(),
                'major': int(match[1]),
                'arch': 'x64' if '64-bit' in output.lower() else (
                    'x86' if '32-bit' in output.lower() else 'unknown'
                ),
            }
    return None
