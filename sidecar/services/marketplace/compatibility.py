from __future__ import annotations

import re
from typing import List, Optional

_LOADER_COMPAT = {
    "fabric": {"fabric"},
    "quilt": {"quilt", "fabric"},
    "forge": {"forge"},
    "neoforge": {"neoforge"},
    "vanilla": set(),
}

_MC_VERSION_RE = re.compile(r"(?:^|[^\d.])((?:1\.\d{1,2}|2\d\.\d{1,2})(?:\.\d{1,2})?)(?![\d.])")
_LOADER_TOKEN_RE = re.compile(r"(neoforge|forge|fabric|quilt)")


def _loader_from_filename(filename: str) -> str:
    match = _LOADER_TOKEN_RE.search((filename or "").lower())
    return match.group(1) if match else ""


def _mc_version_from_filename(filename: str) -> str:
    low = (filename or "").lower()
    match = re.search(r"mc(\d{1,2}\.\d{1,2}(?:\.\d{1,2})?)", low)
    if match:
        return match.group(1)
    match = _MC_VERSION_RE.search(low)
    return match.group(1) if match else ""


def _mc_minor(version: str) -> str:
    return ".".join(str(version).split(".")[:2])


def validate_mod_compat(
    instance,
    filename: str,
    loaders: Optional[List[str]] = None,
    game_versions: Optional[List[str]] = None,
    *,
    trust_filename_version: bool = True,
) -> None:
    loader = (getattr(instance, "loader", "") or "").lower()
    mc_version = (getattr(instance, "version_id", "") or "").strip()
    instance_label = f"{loader.capitalize() if loader else 'Vanilla'} {mc_version}".strip()

    if loader == "vanilla":
        raise ValueError(
            f"Instance '{instance.name}' là Vanilla nên không nạp được mod. "
            "Hãy tạo instance Fabric / Forge / NeoForge / Quilt rồi cài lại."
        )

    allowed = _LOADER_COMPAT.get(loader, {loader})

    declared = [str(l).lower() for l in (loaders or []) if l]
    if declared:
        if not (set(declared) & allowed):
            raise ValueError(
                f"Mod này chỉ có bản cho {', '.join(sorted(set(declared)))} — "
                f"instance '{instance.name}' đang dùng {instance_label}."
            )
    else:
        from_name = _loader_from_filename(filename)
        if from_name and from_name not in allowed:
            raise ValueError(
                f"File '{filename}' là bản {from_name} — "
                f"instance '{instance.name}' đang dùng {instance_label}."
            )

    supported = [str(v) for v in (game_versions or []) if v]
    if supported:
        if mc_version and mc_version not in supported:
            sample = ", ".join(supported[:6]) + ("…" if len(supported) > 6 else "")
            raise ValueError(
                f"Mod này không có bản cho Minecraft {mc_version} "
                f"(chỉ hỗ trợ: {sample})."
            )
    else:
        from_name = _mc_version_from_filename(filename)
        if (
            trust_filename_version
            and from_name
            and mc_version
            and _mc_minor(from_name) != _mc_minor(mc_version)
        ):
            raise ValueError(
                f"File '{filename}' dành cho Minecraft {from_name} — "
                f"instance '{instance.name}' đang dùng {instance_label}."
            )
