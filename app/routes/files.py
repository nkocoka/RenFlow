"""Authenticated asset delivery for uploaded resource versions."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from ..database import db
from ..uploads import mime_for
from ..web import require_user

router = APIRouter()

INLINE_TYPES = ("image/", "audio/", "video/", "application/pdf", "text/plain")


def _safe_data_path(settings, relative_path: str) -> Path:
    base = settings.data_dir.resolve()
    candidate = (settings.data_dir / relative_path).resolve()
    try:
        candidate.relative_to(base)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="文件不存在。") from exc
    if not candidate.is_file():
        raise HTTPException(status_code=404, detail="文件不存在。")
    return candidate


@router.get("/files/versions/{version_id}")
def version_file(request: Request, version_id: int, download: int = 0):
    require_user(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        row = connection.execute(
            """
            SELECT rv.*, r.project_id FROM resource_versions rv
            JOIN resources r ON r.id = rv.resource_id
            WHERE rv.id = ? AND r.is_deleted = 0
            """,
            (version_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="文件不存在。")
    path = _safe_data_path(settings, row["file_path"])
    inline = any(row["mime_type"].startswith(prefix) for prefix in INLINE_TYPES) and not download
    headers = {
        "Cache-Control": "private, max-age=600",
        "X-Content-Type-Options": "nosniff",
    }
    if row["mime_type"] == "image/svg+xml":
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'; style-src 'unsafe-inline'"
    return FileResponse(
        path,
        media_type=row["mime_type"],
        filename=row["file_name"],
        content_disposition_type="inline" if inline else "attachment",
        headers=headers,
    )


@router.get("/files/projects/{project_id}/cover")
def project_cover(request: Request, project_id: int):
    require_user(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        row = connection.execute(
            "SELECT cover_path FROM projects WHERE id = ? AND archived = 0", (project_id,)
        ).fetchone()
    if row is None or not row["cover_path"]:
        raise HTTPException(status_code=404, detail="项目背景不存在。")
    path = _safe_data_path(settings, row["cover_path"])
    return FileResponse(
        path,
        media_type=mime_for(row["cover_path"]),
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/files/avatars/{user_id}")
def user_avatar(request: Request, user_id: int):
    require_user(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        row = connection.execute(
            "SELECT avatar_path FROM users WHERE id = ? AND is_active = 1", (user_id,)
        ).fetchone()
    if row is None or not row["avatar_path"]:
        raise HTTPException(status_code=404, detail="头像不存在。")
    path = _safe_data_path(settings, row["avatar_path"])
    return FileResponse(
        path,
        media_type=mime_for(row["avatar_path"]),
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/branding/icon")
def branding_icon(request: Request):
    settings = request.app.state.settings
    with db(settings) as connection:
        row = connection.execute(
            "SELECT value FROM app_settings WHERE key = 'brand_icon'"
        ).fetchone()
    if row is None or not row["value"]:
        raise HTTPException(status_code=404, detail="品牌图标不存在。")
    path = _safe_data_path(settings, row["value"])
    return FileResponse(
        path,
        media_type=mime_for(row["value"]),
        headers={"Cache-Control": "public, max-age=300", "X-Content-Type-Options": "nosniff"},
    )
