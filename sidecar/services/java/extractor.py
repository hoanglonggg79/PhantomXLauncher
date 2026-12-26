from __future__ import annotations

import zipfile
from pathlib import Path, PurePosixPath

from sidecar.services.tasks import TaskContext


def extract_runtime(archive: Path, dest: Path, ctx: TaskContext) -> None:
    """Accept flat runtimes or a JRE/JDK wrapped in one distribution directory."""
    with zipfile.ZipFile(archive) as zf:
        files = [entry for entry in zf.infolist() if not entry.is_dir()]
        names = zf.namelist()
        roots = {
            name.split('/', 1)[0] for name in names
            if name.count('/') == 2 and name.endswith('/bin/java.exe')
        }
        if 'bin/java.exe' in names:
            prefix = ''
        elif len(roots) == 1:
            prefix = roots.pop() + '/'
        else:
            raise zipfile.BadZipFile('Expected a single Java runtime with bin/java.exe')
        base = dest.resolve()
        for entry in files:
            ctx.check_cancelled()
            path = PurePosixPath(entry.filename)
            if path.is_absolute() or '..' in path.parts or '\\' in entry.filename or ':' in entry.filename:
                raise zipfile.BadZipFile(f'Invalid Java archive entry: {entry.filename}')
            if not entry.filename.startswith(prefix):
                continue
            if entry.flag_bits & 1 or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise zipfile.BadZipFile(f'Unsupported Java archive entry: {entry.filename}')
            target = (base / entry.filename.removeprefix(prefix)).resolve()
            if base not in target.parents:
                raise zipfile.BadZipFile('Invalid Java archive layout')
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(entry) as src, target.open('xb') as out:
                while chunk := src.read(1 << 20):
                    ctx.check_cancelled()
                    out.write(chunk)
    if not (dest / 'bin' / 'java.exe').is_file():
        raise zipfile.BadZipFile('Missing bin/java.exe in Java archive')
