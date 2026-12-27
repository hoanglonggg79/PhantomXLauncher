from __future__ import annotations

import json
import urllib.parse
from typing import Any, Dict, List

import requests
from loguru import logger

from ..cache import cache_project, get_cached_project
from ..client import USER_AGENT, _SESSION

MODRINTH_API_URL = "https://api.modrinth.com/v2"
MODRINTH_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "application/json",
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
    facets: List[List[str]] = [[f"project_type:{project_type}"]]
    if mc_version:
        facets.append([f"versions:{mc_version}"])
    if project_type == 'mod' and loader and loader.lower() not in ("any", "vanilla"):
        facets.append([f"categories:{loader.lower()}"])
    if category:
        facets.append([f"categories:{category.lower()}"])

    index_sort = "follows" if sort == "popularity" else "downloads"
    if sort in ("relevance", "downloads", "follows", "newest", "updated"):
        index_sort = sort

    offset = max(0, (page - 1) * page_size)
    params = {
        "query": query,
        "facets": json.dumps(facets),
        "index": index_sort,
        "offset": offset,
        "limit": min(100, max(1, page_size)),
    }

    url = f"{MODRINTH_API_URL}/search"
    logger.info(f"Modrinth search: {query} (ver: {mc_version}, loader: {loader}, offset: {offset})")

    try:
        resp = _SESSION.get(url, headers=MODRINTH_HEADERS, params=params, timeout=12)
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as e:
        logger.error(f"Modrinth search failed: {e}")
        return {"source": "modrinth", "hits": [], "total": 0, "error": str(e)}

    hits = []
    for hit in data.get("hits", []):
        icon_url = hit.get("icon_url") or ""

        hits.append({
            "id": hit.get("project_id", ""),
            "slug": hit.get("slug", ""),
            "title": hit.get("title", "Unknown Mod"),
            "description": hit.get("description", ""),
            "author": hit.get("author", "Unknown"),
            "icon_url": icon_url,
            "raw_icon_url": icon_url,
            "downloads": hit.get("downloads", 0),
            "follows": hit.get("follows", 0),
            "categories": hit.get("categories", []),
            "loaders": [c for c in hit.get("categories", []) if c in ("fabric", "forge", "quilt", "neoforge")],
            "versions": hit.get("versions", []),
            "source": "modrinth",
            "web_url": f"https://modrinth.com/{project_type}/{hit.get('slug') or hit.get('project_id')}",
        })

    return {
        "source": "modrinth",
        "hits": hits,
        "total": data.get("total_hits", len(hits)),
        "offset": offset,
        "limit": page_size,
        "available": True,
    }


def get_project(project_id: str) -> Dict[str, Any]:
    cache_key = f"modrinth:{project_id}"
    cached = get_cached_project(cache_key)
    if cached is not None:
        logger.debug(f"Modrinth project {project_id} served from cache")
        return cached

    url = f"{MODRINTH_API_URL}/project/{urllib.parse.quote(project_id)}"
    try:
        resp = _SESSION.get(url, headers=MODRINTH_HEADERS, timeout=12)
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as e:
        logger.error(f"Modrinth get project {project_id} failed: {e}")
        return {"error": str(e)}

    gallery = []
    for img in data.get("gallery", []):
        gallery.append({
            "url": img.get("url", ""),
            "raw_url": img.get("raw_url") or img.get("url", ""),
            "title": img.get("title", ""),
            "description": img.get("description", ""),
            "featured": img.get("featured", False),
        })

    icon_url = data.get("icon_url") or ""
    raw_icon = icon_url

    result = {
        "source": "modrinth",
        "id": data.get("id", project_id),
        "slug": data.get("slug", ""),
        "title": data.get("title", "Unknown Mod"),
        "description": data.get("description", ""),
        "body": data.get("body", ""),
        "author": data.get("organization") or "Unknown",
        "icon_url": icon_url,
        "raw_icon_url": raw_icon,
        "downloads": data.get("downloads", 0),
        "followers": data.get("followers", 0),
        "categories": data.get("categories", []),
        "loaders": data.get("loaders", []),
        "game_versions": data.get("game_versions", []),
        "gallery": gallery,
        "web_url": f"https://modrinth.com/mod/{data.get('slug') or data.get('id')}",
        "source_url": data.get("source_url", ""),
        "issues_url": data.get("issues_url", ""),
        "wiki_url": data.get("wiki_url", ""),
    }
    cache_project(cache_key, result)
    return result


def get_versions(
    project_id: str,
    mc_version: str = "",
    loader: str = "",
) -> List[Dict[str, Any]]:
    url = f"{MODRINTH_API_URL}/project/{urllib.parse.quote(project_id)}/version"
    params: Dict[str, str] = {}
    if mc_version:
        params["game_versions"] = json.dumps([mc_version])
    if loader and loader.lower() not in ("any", "vanilla"):
        params["loaders"] = json.dumps([loader.lower()])

    try:
        resp = _SESSION.get(url, headers=MODRINTH_HEADERS, params=params, timeout=12)
        resp.raise_for_status()
        raw_versions = resp.json()
    except requests.RequestException as e:
        raise RuntimeError(f'Cannot load Modrinth versions for {project_id}: {e}') from e

    results = []
    for v in raw_versions:
        files = []
        for f in v.get("files", []):
            files.append({
                "id": f.get("hashes", {}).get("sha1") or f.get("filename", ""),
                "filename": f.get("filename", ""),
                "size": f.get("size", 0),
                "download_url": f.get("url", ""),
                "primary": f.get("primary", False),
            })

        if files and not any(f["primary"] for f in files):
            files[0]["primary"] = True

        results.append({
            "id": v.get("id", ""),
            "name": v.get("name") or v.get("version_number", "Unknown"),
            "version_number": v.get("version_number", ""),
            "game_versions": v.get("game_versions", []),
            "loaders": v.get("loaders", []),
            "release_type": v.get("version_type", "release"),
            "date_published": v.get("date_published", ""),
            "downloads": v.get("downloads", 0),
            "files": files,
        })

    return results
