"""Version and profile selection shared by the sidecar and desktop workers."""
import json
import re
from pathlib import Path
from typing import Dict, Optional, Tuple

from loguru import logger

# First year-based release. From 26.1 on, Mojang ships class file version 69.0,
# i.e. the game only runs on Java 25 (or newer).
YEAR_SCHEME_FIRST_RELEASE = 26

# Matrix exposed to the UI (GET /api/minecraft/java → version_matrix).
JAVA_VERSION_MATRIX: Dict[str, int] = {
    "lt_1.17": 8,
    "1.17_to_1.20.4": 17,
    "1.20.5_to_1.21": 21,
    "gte_26": 25,
}


def required_java_for_mc(mc_version: str) -> int:
    """
    Return the minimum Java major version required for a given MC version string.

    Matrix:
      MC < 1.17           → Java 8
      1.17 ≤ MC < 1.20.5  → Java 17
      1.20.5 ≤ MC < 26    → Java 21
      MC ≥ 26 (26.1, …)   → Java 25

    Since 2026 Mojang uses year-based version numbers: `26.3` is the third game
    drop of 2026 and is compiled for Java 25 (class file version 69.0). Running
    it on Java 21 fails with `UnsupportedClassVersionError`.
    """
    parsed = _parse_mc_version(mc_version)
    if parsed is None:
        return 21  # default for unparseable strings: modern installers need 21+

    release, drop = parsed
    if release >= YEAR_SCHEME_FIRST_RELEASE:
        return 25
    if release < 17:
        return 8
    if (release, drop) < (20, 5):
        return 17
    return 21


def _parse_mc_version(version: str) -> Optional[Tuple[int, int]]:
    """
    Parse a Minecraft version string into a comparable ``(release, drop)`` pair.

    Understands both numbering schemes:

    * legacy  : ``1.20.4``, ``1.21``, ``1.21.11``      → (20, 4), (21, 0), (21, 11)
    * year    : ``26.3``, ``26.1.2``                   → (26, 3), (26, 1)
    * snapshots: ``26.3-snapshot-10``, ``26.3-pre-1``, ``26.3-rc-2`` → (26, 3)
    * week snapshots: ``25w46a``, ``26w14a``           → (25, 0), (26, 0)

    Legacy minors never exceed 21 while the year scheme starts at 26, so the
    returned pair keeps both schemes correctly ordered against each other.
    """
    raw = (version or "").strip().lower()
    if not raw:
        return None

    # Week-based snapshots: "25w46a" / "26w14a"
    m = re.match(r"^(\d{2})w(\d+)[a-z]?$", raw)
    if m:
        return int(m.group(1)), 0

    # Drop tails ("-snapshot-10", "-pre-1", "-rc-2") do not change the Java need.
    raw = re.sub(r"-(?:snapshot|pre|rc)[-.]?\d+$", "", raw)

    m = re.match(r"^(\d+)\.(\d+)(?:\.(\d+))?", raw)
    if not m:
        return None

    first = int(m.group(1))
    if first == 1:  # legacy "1.20.4" / "1.21.11"
        return int(m.group(2)), int(m.group(3) or 0)
    if first >= YEAR_SCHEME_FIRST_RELEASE - 1:  # year-based "26.3"
        return first, int(m.group(2))
    return None


def resolve_launch_version(inst) -> str:
    """
    Pick the modded version folder the loader installer produced, mirroring the
    resolution the legacy launcher does before building the command.
    """
    versions_dir = Path(inst.game_dir) / "versions"
    if not versions_dir.exists():
        return inst.version_id

    if inst.loader in ("fabric", "forge", "quilt", "neoforge"):
        keyword = inst.loader.lower()
        loader_version = (getattr(inst, "loader_version", "") or "").strip()
        # NeoForge profiles can omit Minecraft's version from the folder name.
        # Match whole build IDs: 21.4.1 must not select 21.4.10.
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
