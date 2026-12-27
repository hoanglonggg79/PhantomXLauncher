from __future__ import annotations

import os
import re
import urllib.parse
from typing import Any, Dict, List

import requests
from loguru import logger

from ..cache import cache_project, get_cached_project
from ..client import USER_AGENT, _SESSION

CURSEFORGE_WORKER_URL = "https://curseforge-proxy.hoanglonggg79.workers.dev"
CURSEFORGE_CLIENT_TOKEN = os.environ.get(
    "PHANTOMX_CF_CLIENT_TOKEN", "ptx_548e813da32dc70a8f03f5a5"
)
CURSEFORGE_HEADERS = {
    "X-PhantomX-Client-Token": CURSEFORGE_CLIENT_TOKEN,
    "User-Agent": USER_AGENT,
    "Content-Type": "application/json",
    "Accept": "application/json",
}


def curseforge_client_token() -> str:
    for name in ("PHANTOMX_CF_CLIENT_TOKEN", "CLIENT_SERECT_KEY", "_CLIENT_SERECT_KEY"):
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return CURSEFORGE_CLIENT_TOKEN


def curseforge_headers() -> Dict[str, str]:
    headers = dict(CURSEFORGE_HEADERS)
    headers["X-PhantomX-Client-Token"] = curseforge_client_token()
    return headers


_reported_curseforge_failures: set[int | None] = set()


def _log_curseforge_failure(status: int | None, message: str) -> None:
    if status in _reported_curseforge_failures:
        logger.debug(message)
        return
    _reported_curseforge_failures.add(status)
    logger.error(message)

CF_LOADER_MAP = {
    "any": 0,
    "forge": 1,
    "fabric": 4,
    "quilt": 5,
    "neoforge": 6,
}


def search(
    query: str = "",
    mc_version: str = "",
    loader: str = "",
    category: str = "",
    sort: str = "downloads",
    page: int = 1,
    page_size: int = 20,
    project_type: str = 'mod',
) -> Dict[str, Any]:
    url = f"{CURSEFORGE_WORKER_URL}/v1/mods/search"

    sort_field = 2
    if sort == "downloads":
        sort_field = 5
    elif sort == "updated":
        sort_field = 3
    elif sort == "name":
        sort_field = 4
    elif sort == "popularity":
        sort_field = 2

    loader_type = CF_LOADER_MAP.get(loader.lower() if loader else "any", 0)

    offset = max(0, (page - 1) * page_size)
    params: Dict[str, Any] = {
        "gameId": 432,
        "classId": 6552 if project_type == 'shader' else 6,
        "pageSize": min(50, max(1, page_size)),
        "index": offset,
        "sortField": sort_field,
        "sortOrder": "desc",
    }
    if query:
        params["searchFilter"] = query
    if mc_version:
        params["gameVersion"] = mc_version
    if project_type == 'mod' and loader_type > 0:
        params["modLoaderType"] = loader_type
    if category:
        try:
            params["categoryId"] = int(category)
        except ValueError:
            pass

    logger.info(f"CurseForge search via worker: {query} (ver: {mc_version}, loader: {loader_type}, offset: {offset})")

    try:
        resp = _SESSION.get(url, headers=curseforge_headers(), params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as e:
        status = getattr(getattr(e, "response", None), "status_code", None)
        message = (
            "Máy chủ CurseForge đang từ chối yêu cầu (HTTP 401/403). "
            "Đây là lỗi phía máy chủ proxy (API key), vui lòng thử lại sau hoặc dùng Modrinth."
            if status in (401, 403)
            else f"Không thể tìm kiếm trên CurseForge: {e}"
        )
        _log_curseforge_failure(status, f"CurseForge search failed (status={status}): {e}")
        return {
            "source": "curseforge",
            "hits": [],
            "total": 0,
            "available": False,
            "status": status,
            "error": message,
            "message": message,
        }

    mod_list = data.get("data", [])
    pagination = data.get("pagination", {})
    total_count = pagination.get("totalCount", len(mod_list))

    hits = []
    section = 'shaders' if project_type == 'shader' else 'mc-mods'
    for mod in mod_list:
        logo = mod.get("logo") or {}
        icon_url = logo.get("thumbnailUrl") or logo.get("url") or ""
        raw_icon = logo.get("url") or icon_url

        authors = [a.get("name") for a in mod.get("authors", []) if a.get("name")]
        author_str = ", ".join(authors) if authors else "Unknown"

        cat_names = [c.get("name") for c in mod.get("categories", []) if c.get("name")]

        hits.append({
            "id": str(mod.get("id", "")),
            "slug": mod.get("slug", ""),
            "title": mod.get("name", "Unknown Mod"),
            "description": mod.get("summary", ""),
            "author": author_str,
            "icon_url": icon_url,
            "raw_icon_url": raw_icon,
            "downloads": mod.get("downloadCount", 0),
            "follows": mod.get("thumbsUpCount", 0),
            "categories": cat_names,
            "loaders": [],
            "versions": [],
            "source": "curseforge",
            "web_url": (mod.get("links") or {}).get("websiteUrl") or f"https://www.curseforge.com/minecraft/{section}/{mod.get('slug')}",
        })

    return {
        "source": "curseforge",
        "hits": hits,
        "total": total_count,
        "offset": offset,
        "limit": page_size,
        "available": True,
    }


def get_project(project_id: str) -> Dict[str, Any]:
    cache_key = f"curseforge:{project_id}"
    cached = get_cached_project(cache_key)
    if cached is not None:
        logger.debug(f"CurseForge project {project_id} served from cache")
        return cached

    url = f"{CURSEFORGE_WORKER_URL}/v1/mods/{urllib.parse.quote(str(project_id))}"
    try:
        resp = _SESSION.get(url, headers=curseforge_headers(), timeout=15)
        resp.raise_for_status()
        data = resp.json().get("data", {})
    except requests.RequestException as e:
        logger.error(f"CurseForge get project {project_id} failed: {e}")
        return {"error": str(e)}

    logo = data.get("logo") or {}
    icon_url = logo.get("thumbnailUrl") or logo.get("url") or ""
    raw_icon = logo.get("url") or icon_url

    gallery = []
    for ss in data.get("screenshots", []):
        gallery.append({
            "url": ss.get("thumbnailUrl") or ss.get("url", ""),
            "raw_url": ss.get("url", ""),
            "title": ss.get("title", ""),
            "description": ss.get("description", ""),
            "featured": False,
        })

    authors = [a.get("name") for a in data.get("authors", []) if a.get("name")]
    author_str = ", ".join(authors) if authors else "Unknown"
    cat_names = [c.get("name") for c in data.get("categories", []) if c.get("name")]

    links = data.get("links", {})

    result = {
        "source": "curseforge",
        "id": str(data.get("id", project_id)),
        "slug": data.get("slug", ""),
        "title": data.get("name", "Unknown Mod"),
        "description": data.get("summary", ""),
        "body": data.get("summary", ""),
        "author": author_str,
        "icon_url": icon_url,
        "raw_icon_url": raw_icon,
        "downloads": data.get("downloadCount", 0),
        "followers": data.get("thumbsUpCount", 0),
        "categories": cat_names,
        "loaders": [],
        "gallery": gallery,
        "web_url": links.get("websiteUrl") or f"https://www.curseforge.com/minecraft/mc-mods/{data.get('slug')}",
        "source_url": links.get("sourceUrl", ""),
        "issues_url": links.get("issuesUrl", ""),
        "wiki_url": links.get("wikiUrl", ""),
    }
    cache_project(cache_key, result)
    return result


def _resolve_download_url(project_id: str, file_id: int, filename: str) -> str:
    if not file_id:
        return ""
    try:
        dl_res = _SESSION.get(
            f"{CURSEFORGE_WORKER_URL}/v1/mods/{project_id}/files/{file_id}/download-url",
            headers=curseforge_headers(),
            timeout=10,
        )
        if dl_res.status_code == 200:
            dl_url = dl_res.json().get("data", "")
            if dl_url:
                return dl_url
    except requests.RequestException as dl_err:
        logger.debug(f"Could not resolve download url for file {file_id}: {dl_err}")

    folder, index = divmod(int(file_id), 1000)
    return f"https://edge.forgecdn.net/files/{folder}/{index}/{urllib.parse.quote(filename)}"


def get_versions(
    project_id: str,
    mc_version: str = "",
    loader: str = "",
) -> List[Dict[str, Any]]:
    url = f"{CURSEFORGE_WORKER_URL}/v1/mods/{urllib.parse.quote(str(project_id))}/files"
    params: Dict[str, Any] = {
        "pageSize": 40,
    }
    if mc_version:
        params["gameVersion"] = mc_version
    loader_type = CF_LOADER_MAP.get(loader.lower() if loader else "any", 0)
    if loader_type > 0:
        params["modLoaderType"] = loader_type

    try:
        resp = _SESSION.get(url, headers=curseforge_headers(), params=params, timeout=15)
        resp.raise_for_status()
        raw_files = resp.json().get("data", [])
    except requests.RequestException as e:
        raise RuntimeError(f'Cannot load CurseForge files for {project_id}: {e}') from e

    results = []
    for f in raw_files:
        file_id = f.get("id", 0)
        dl_url = f.get("downloadUrl") or _resolve_download_url(
            project_id, file_id, f.get("fileName", "mod.jar")
        )

        release_type_code = f.get("releaseType", 1)
        rel_type = "release" if release_type_code == 1 else "beta" if release_type_code == 2 else "alpha"

        game_vers = []
        loaders = []
        for gv in f.get("gameVersions", []):
            gv_lower = gv.lower()
            if gv_lower in ("fabric", "forge", "quilt", "neoforge"):
                loaders.append(gv_lower)
            elif re.match(r"^\d+\.\d+", gv):
                game_vers.append(gv)

        results.append({
            "id": str(file_id),
            "name": f.get("displayName") or f.get("fileName", "Unknown File"),
            "version_number": f.get("fileName", ""),
            "game_versions": game_vers,
            "loaders": loaders,
            "release_type": rel_type,
            "date_published": f.get("fileDate", ""),
            "downloads": f.get("downloadCount", 0),
            "files": [
                {
                    "id": str(file_id),
                    "filename": f.get("fileName", "mod.jar"),
                    "size": f.get("fileLength", 0),
                    "download_url": dl_url,
                    "primary": True,
                }
            ],
        })

    return results
