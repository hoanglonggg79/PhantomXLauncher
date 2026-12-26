import json
import re
from pathlib import Path
from typing import Dict, Optional, Tuple

from loguru import logger

YEAR_SCHEME_FIRST_RELEASE = 26

JAVA_VERSION_MATRIX: Dict[str, int] = {
    "lt_1.17": 8,
    "1.17_to_1.20.4": 17,
    "1.20.5_to_1.21": 21,
    "gte_26": 25,
}


def required_java_for_mc(mc_version: str) -> int:
    parsed = _parse_mc_version(mc_version)
    if parsed is None:
        return 21

    release, drop = parsed
    if release >= YEAR_SCHEME_FIRST_RELEASE:
        return 25
    if release < 17:
        return 8
    if (release, drop) < (20, 5):
        return 17
    return 21


def _parse_mc_version(version: str) -> Optional[Tuple[int, int]]:
    raw = (version or "").strip().lower()
    if not raw:
        return None

    m = re.match(r"^(\d{2})w(\d+)[a-z]?$", raw)
    if m:
        return int(m.group(1)), 0

    raw = re.sub(r"-(?:snapshot|pre|rc)[-.]?\d+$", "", raw)

    m = re.match(r"^(\d+)\.(\d+)(?:\.(\d+))?", raw)
    if not m:
        return None

    first = int(m.group(1))
    if first == 1:
        return int(m.group(2)), int(m.group(3) or 0)
    if first >= YEAR_SCHEME_FIRST_RELEASE - 1:
        return first, int(m.group(2))
    return None


def resolve_launch_version(inst) -> str:
    versions_dir = Path(inst.game_dir) / "versions"
    if not versions_dir.exists():
        return inst.version_id

    if inst.loader in ("fabric", "forge", "quilt", "neoforge"):
        keyword = inst.loader.lower()
        loader_version = (getattr(inst, "loader_version", "") or "").strip()
        for d in sorted(versions_dir.iterdir(), reverse=True):
            if keyword not in d.name.lower() or (keyword == 'forge' and 'neoforge' in d.name.lower()):
                continue
            if keyword == 'fabric' and loader_version and d.name != f'fabric-loader-{loader_version}-{inst.version_id}':
                continue
            if loader_version and keyword != 'fabric':
                build = loader_version.removeprefix(f'{inst.version_id}-')
                if not re.search(rf'(?:^|-){re.escape(build)}(?:-|$)', d.name):
                    continue
            try:
                profile = json.loads((d / f'{d.name}.json').read_text(encoding='utf-8'))
            except FileNotFoundError:
                continue
            except ValueError as exc:
                logger.warning(f'Invalid loader profile {d.name}: {exc}')
                continue
            if not isinstance(profile, dict) or not profile.get('mainClass'):
                continue
            parent = profile.get('inheritsFrom')
            if parent == inst.version_id or (not parent and re.search(rf'(?:^|-){re.escape(inst.version_id)}(?:-|$)', d.name)):
                return d.name

    return inst.version_id
