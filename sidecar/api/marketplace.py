from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, status
from loguru import logger
from pydantic import BaseModel, Field

from sidecar.services import marketplace
from sidecar.services.instances import InstanceError
from sidecar.services.core_service import get_core
from sidecar.services.tasks import start_task

router = APIRouter(tags=["marketplace"])


class InstallModPayload(BaseModel):
    instance_name: str
    source: str = Field(default="modrinth")
    project_id: str
    project_title: str = Field(default="")
    file_id: str = Field(default="")
    download_url: str
    filename: str
    # Compatibility metadata of the *selected* file. Optional so older clients
    # keep working; when present it is authoritative for validation.
    version_loaders: List[str] = Field(default_factory=list)
    version_game_versions: List[str] = Field(default_factory=list)


@router.get("/search")
def search_mods(
    q: str = Query(default="", description="Search query"),
    source: str = Query(default="modrinth", description="'modrinth' or 'curseforge'"),
    mc_version: str = Query(default="", description="Target Minecraft version"),
    loader: str = Query(default="", description="Loader: fabric, forge, quilt, neoforge"),
    category: str = Query(default="", description="Category filter"),
    sort: str = Query(default="downloads", description="Sort parameter"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
) -> Dict[str, Any]:
    """
    Search mods on Modrinth or CurseForge.
    All CurseForge requests are safely proxied through the Python Sidecar to preserve secrets.
    """
    src = source.lower()
    if src == "curseforge":
        return marketplace.search_curseforge(
            query=q,
            mc_version=mc_version,
            loader=loader,
            category=category,
            sort=sort,
            page=page,
            page_size=page_size,
        )
    return marketplace.search_modrinth(
        query=q,
        mc_version=mc_version,
        loader=loader,
        category=category,
        sort=sort,
        page=page,
        page_size=page_size,
    )


@router.get("/project/{source}/{project_id}")
def get_project(source: str, project_id: str) -> Dict[str, Any]:
    """
    Retrieve project details, including icon, raw icon and image/screenshot gallery.
    """
    src = source.lower()
    if src == "curseforge":
        data = marketplace.get_curseforge_project(project_id)
    else:
        data = marketplace.get_modrinth_project(project_id)

    if "error" in data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project not found or service error: {data['error']}",
        )
    return data


@router.get("/versions/{source}/{project_id}")
def get_versions(
    source: str,
    project_id: str,
    mc_version: str = Query(default=""),
    loader: str = Query(default=""),
    instance_name: str = Query(
        default="",
        description="Fallback context: when mc_version/loader are empty, derive them from this instance",
    ),
) -> List[Dict[str, Any]]:
    """
    Retrieve compatible versions and file download links.

    Filters come from the client's selected instance. When the client cannot
    supply them (older builds, direct calls), `instance_name` is used as a
    fallback so the list is never "every loader for every Minecraft version".
    """
    if instance_name and not (mc_version and loader):
        try:
            resolved = marketplace.instance_filters(instance_name)
        except InstanceError as e:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Instance '{instance_name}' does not exist: {e}",
            )
        mc_version = mc_version or resolved["mc_version"]
        loader = loader or resolved["loader"]
        if not loader:
            # Vanilla instance: no loader can ever match, so return an explicit
            # empty list instead of unrelated files.
            logger.info(f"versions {project_id}: instance '{instance_name}' is vanilla, no loader filter")
            return []

    fetch = (marketplace.get_curseforge_versions if source.lower() == 'curseforge'
             else marketplace.get_modrinth_versions)
    try:
        return fetch(project_id=project_id, mc_version=mc_version, loader=loader)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/install", status_code=status.HTTP_202_ACCEPTED)
def install_mod(payload: InstallModPayload) -> Dict[str, Any]:
    """
    Trigger asynchronous installation of a mod into a target instance.
    Guards against busy/running instances before spawning the task.
    Streams progress through SSE /api/events/{task_id}.
    """
    from sidecar.services import instances as inst_svc

    try:
        instance = inst_svc.get_instance(payload.instance_name)
    except InstanceError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Instance '{payload.instance_name}' does not exist.",
        )

    # State Guard: Check if game is running
    if inst_svc.is_running(payload.instance_name):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Instance '{payload.instance_name}' đang chạy game. Vui lòng tắt Minecraft trước khi cài đặt mod!",
        )

    # Clean filename
    clean_filename = payload.filename.strip()
    if not clean_filename.endswith(".jar"):
        clean_filename = f"{clean_filename}.jar"

    # Compatibility gate: refuse a jar that cannot run in this instance, with a
    # message that names the loader/version, instead of installing it silently.
    try:
        marketplace.validate_mod_compat(
            instance,
            clean_filename,
            payload.version_loaders,
            payload.version_game_versions,
        )
    except ValueError as e:
        logger.warning(
            f"install rejected: {clean_filename} -> {payload.instance_name} "
            f"({instance.loader} {instance.version_id}): {e}"
        )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    task_id = start_task(
        lambda ctx: marketplace.install_mod_task(
            instance_name=payload.instance_name,
            filename=clean_filename,
            download_url=payload.download_url,
            project_title=payload.project_title or payload.project_id,
            source=payload.source,
            ctx=ctx,
        ),
        name=f"install_mod:{clean_filename}",
    )

    return {
        "task_id": task_id,
        "instance_name": payload.instance_name,
        "filename": clean_filename,
        "project_title": payload.project_title,
    }
