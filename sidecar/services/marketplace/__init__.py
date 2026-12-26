from __future__ import annotations

from typing import Dict

from .cache import clear_project_cache
from .client import USER_AGENT, _SESSION
from .compatibility import validate_mod_compat
from .installer import install_mod_task, validate_download_url, validate_mod_filename
from .providers import get_provider
from .providers.curseforge import (
    curseforge_client_token,
    curseforge_headers,
    get_project as get_curseforge_project,
    get_versions as get_curseforge_versions,
    search as search_curseforge,
)
from .providers.modrinth import (
    get_project as get_modrinth_project,
    get_versions as get_modrinth_versions,
    search as search_modrinth,
)


def instance_filters(instance_name: str) -> Dict[str, str]:
    from sidecar.services import instances as inst_svc

    instance = inst_svc.get_instance(instance_name)
    loader = (getattr(instance, "loader", "") or "").lower()
    return {
        "mc_version": (getattr(instance, "version_id", "") or "").strip(),
        "loader": "" if loader == "vanilla" else loader,
    }
