from __future__ import annotations

from typing import Any, Dict, List, Literal

from fastapi import APIRouter, HTTPException, Query, status
from loguru import logger
from pydantic import BaseModel, Field

from sidecar.services import marketplace
from sidecar.services.instances import InstanceError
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
    project_type: Literal['mod', 'shader'] = 'mod',
) -> Dict[str, Any]:
    """
    Search mods or shaders on Modrinth or CurseForge.
    All CurseForge requests are safely proxied through the Python Sidecar to preserve secrets.
    """
    return marketplace.get_provider(source).search(
        query=q,
        project_type=project_type,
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
    data = marketplace.get_provider(source).get_project(project_id)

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
            logger.info(f"versions {project_id}: instance '{instance_name}' is vanilla, no loader filter")
            return []

    provider = marketplace.get_provider(source)
    try:
        return provider.get_versions(project_id=project_id, mc_version=mc_version, loader=loader)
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

    if inst_svc.is_running(payload.instance_name):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Instance '{payload.instance_name}' đang chạy game. Vui lòng tắt Minecraft trước khi cài đặt mod!",
        )

    try:
        clean_filename = marketplace.validate_mod_filename(payload.filename)
        clean_url = marketplace.validate_download_url(payload.download_url)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    try:
        # The selected file's metadata takes precedence over filename heuristics.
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
            download_url=clean_url,
            project_title=payload.project_title or payload.project_id,
            source=payload.source,
            ctx=ctx,
            version_loaders=payload.version_loaders,
            version_game_versions=payload.version_game_versions,
        ),
        name=f"install_mod:{clean_filename}",
    )

    return {
        "task_id": task_id,
        "instance_name": payload.instance_name,
        "filename": clean_filename,
        "project_title": payload.project_title,
    }
