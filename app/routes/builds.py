"""Web build library, online play room and build feedback."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from ..database import db, iso
from ..security import assert_csrf
from ..services import (
    BUILD_STATUSES,
    clean_text,
    get_build,
    get_builds,
    get_comments,
    get_my_rating,
    get_ratings,
    log_activity,
)
from ..uploads import delete_build_directory, extract_web_build, mime_for
from ..web import render, require_permission, require_project, require_user

router = APIRouter()

def csrf_header(request: Request) -> None:
    assert_csrf(request, request.headers.get("x-csrf-token"))


def _validate_version(value: str) -> str:
    version = clean_text(value, max_length=40)
    if not version or any(ord(char) < 32 for char in version):
        raise HTTPException(
            status_code=400,
            detail="构建版本不能为空，最多 40 个字符，且不能包含控制字符。",
        )
    return version


def _build_or_404(connection: sqlite3.Connection, build_id: int, project_id: int) -> dict:
    build = get_build(connection, build_id, project_id)
    if build is None:
        raise HTTPException(status_code=404, detail="构建不存在。")
    return build


@router.get("/builds")
def builds_page(request: Request, status: str = ""):
    _, project = require_project(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        all_builds = get_builds(connection, project["id"])
    status_counts = {item: 0 for item in BUILD_STATUSES}
    for build in all_builds:
        if build["status"] in status_counts:
            status_counts[build["status"]] += 1
    builds = [build for build in all_builds if not status or build["status"] == status]
    featured = next((item for item in all_builds if item["status"] == "测试中"), all_builds[0] if all_builds else None)
    return render(
        request,
        "builds.html",
        active_nav="builds",
        page_title=f"构建试玩 · {project['name']}",
        builds=builds,
        all_build_count=len(all_builds),
        status_counts=status_counts,
        featured=featured,
        selected_status=status,
        max_build_mb=settings.max_build_mb,
    )


@router.get("/builds/{build_id}")
def build_detail(request: Request, build_id: int):
    auth, project = require_project(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        build = _build_or_404(connection, build_id, project["id"])
        comments = get_comments(connection, "build", build_id)
        rating = get_ratings(connection, "build", build_id)
        my_rating = get_my_rating(connection, auth.user["id"], "build", build_id)
    return render(
        request,
        "build_detail.html",
        active_nav="builds",
        page_title=f"{build['name']} · RenFlow",
        build=build,
        comments=comments,
        rating=rating,
        my_rating=my_rating,
    )


@router.get("/builds/{build_id}/play")
def play_build(request: Request, build_id: int):
    _, project = require_project(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        build = _build_or_404(connection, build_id, project["id"])
        connection.execute("UPDATE builds SET play_count = play_count + 1 WHERE id = ?", (build_id,))
        connection.commit()
    root = (settings.build_dir / build["build_path"]).resolve()
    entry = (root / build["entry_path"]).resolve()
    try:
        entry.relative_to(root)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="构建入口不存在。") from exc
    if not entry.is_file():
        raise HTTPException(status_code=404, detail="构建文件已丢失，请联系程序账户重新上传。")
    response = render(
        request,
        "play.html",
        page_title=f"试玩 · {build['name']}",
        build=build,
        project=project,
        play_url=f"/builds/{build_id}/assets/{build['entry_path']}",
    )
    # Ren'Py web exports may use SharedArrayBuffer for threaded WebAssembly.
    # Cross-origin isolation is enabled on both the play room and its assets.
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Embedder-Policy"] = "require-corp"
    return response


@router.get("/builds/{build_id}/assets/{asset_path:path}")
def serve_build_asset(request: Request, build_id: int, asset_path: str):
    require_user(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        row = connection.execute(
            "SELECT id, project_id, build_path, entry_path FROM builds WHERE id = ?",
            (build_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="构建不存在。")
    root = (settings.build_dir / row["build_path"]).resolve()
    if not root.is_dir():
        raise HTTPException(status_code=404, detail="构建文件已丢失。")
    requested = asset_path or row["entry_path"]
    target = (root / requested).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="文件不存在。") from exc
    if target.is_dir():
        target = target / "index.html"
    if not target.is_file():
        raise HTTPException(status_code=404, detail="文件不存在。")
    suffix = target.suffix.lower()
    cache = "no-cache" if suffix in {".html", ".htm"} else "private, max-age=3600"
    return FileResponse(
        target,
        media_type=mime_for(target.name),
        headers={
            "Cache-Control": cache,
            "X-Content-Type-Options": "nosniff",
            "Cross-Origin-Resource-Policy": "same-origin",
            "Cross-Origin-Opener-Policy": "same-origin",
            "Cross-Origin-Embedder-Policy": "require-corp",
        },
    )


@router.post("/api/builds")
def upload_build(
    request: Request,
    name: str = Form(""),
    version: str = Form(""),
    notes: str = Form(""),
    status: str = Form("测试中"),
    file: UploadFile | None = File(None),
    _: None = Depends(csrf_header),
):
    require_permission(request, "upload_build")
    auth, project = require_project(request)
    settings = request.app.state.settings
    name = clean_text(name, max_length=80)
    notes = clean_text(notes, max_length=2000)
    version = _validate_version(version)
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="构建名称至少需要 2 个字符。")
    if status not in BUILD_STATUSES:
        status = "测试中"
    with db(settings) as connection:
        duplicate = connection.execute(
            "SELECT 1 FROM builds WHERE project_id = ? AND version = ?",
            (project["id"], version),
        ).fetchone()
    if duplicate:
        raise HTTPException(status_code=409, detail=f"构建版本 {version} 已存在，请使用新的版本号。")
    extracted = extract_web_build(file, settings)
    try:
        with db(settings) as connection:
            cursor = connection.execute(
                """
                INSERT INTO builds (project_id, name, version, notes, build_path, entry_path, status,
                    file_name, file_size, uploaded_by, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project["id"],
                    name,
                    version,
                    notes,
                    extracted["build_path"],
                    extracted["entry_path"],
                    status,
                    extracted["file_name"],
                    extracted["file_size"],
                    auth.user["id"],
                    iso(),
                    iso(),
                ),
            )
            build_id = int(cursor.lastrowid)
            log_activity(
                connection,
                project["id"],
                auth.user["id"],
                "build",
                f"发布了 Web 构建《{name}》{version}",
                "build",
                build_id,
            )
            connection.commit()
    except Exception:
        delete_build_directory(settings, extracted["build_path"])
        raise
    return JSONResponse({"ok": True, "build_id": build_id, "redirect_url": f"/builds/{build_id}"})


@router.post("/api/builds/{build_id}/status")
def update_build_status(
    request: Request,
    build_id: int,
    status: str = Form(""),
    _: None = Depends(csrf_header),
):
    auth = require_permission(request, "manage_build")
    auth, project = require_project(request)
    if status not in BUILD_STATUSES:
        raise HTTPException(status_code=400, detail="无效的构建状态。")
    settings = request.app.state.settings
    with db(settings) as connection:
        build = _build_or_404(connection, build_id, project["id"])
        connection.execute(
            "UPDATE builds SET status = ?, updated_at = ? WHERE id = ?",
            (status, iso(), build_id),
        )
        log_activity(
            connection,
            project["id"],
            auth.user["id"],
            "build",
            f"将构建《{build['name']}》标记为 {status}",
            "build",
            build_id,
        )
        connection.commit()
    return JSONResponse({"ok": True, "message": f"构建已标记为「{status}」。"})


@router.post("/api/builds/{build_id}/rating")
def rate_build(
    request: Request,
    build_id: int,
    score: int = Form(0),
    _: None = Depends(csrf_header),
):
    auth = require_user(request)
    _, project = require_project(request)
    if score < 1 or score > 5:
        raise HTTPException(status_code=400, detail="评分必须为 1 到 5 星。")
    settings = request.app.state.settings
    with db(settings) as connection:
        build = _build_or_404(connection, build_id, project["id"])
        previous = get_my_rating(connection, auth.user["id"], "build", build_id)
        stamp = iso()
        connection.execute(
            """
            INSERT INTO ratings (user_id, target_type, target_id, score, created_at, updated_at)
            VALUES (?, 'build', ?, ?, ?, ?)
            ON CONFLICT(user_id, target_type, target_id)
            DO UPDATE SET score = excluded.score, updated_at = excluded.updated_at
            """,
            (auth.user["id"], build_id, score, stamp, stamp),
        )
        if previous != score:
            log_activity(
                connection,
                project["id"],
                auth.user["id"],
                "rating",
                f"为构建《{build['name']}》评分 {score} 星",
                "build",
                build_id,
            )
        aggregate = get_ratings(connection, "build", build_id)
        connection.commit()
    return JSONResponse(
        {
            "ok": True,
            "score": score,
            "average": aggregate["average"],
            "count": aggregate["count"],
            "message": f"已提交 {score} 星评价。",
        }
    )


@router.post("/api/builds/{build_id}/comments")
def comment_build(
    request: Request,
    build_id: int,
    body: str = Form(""),
    _: None = Depends(csrf_header),
):
    auth = require_user(request)
    _, project = require_project(request)
    body = clean_text(body, max_length=1000)
    if len(body) < 2:
        raise HTTPException(status_code=400, detail="评论至少需要 2 个字符。")
    settings = request.app.state.settings
    with db(settings) as connection:
        build = _build_or_404(connection, build_id, project["id"])
        cursor = connection.execute(
            """
            INSERT INTO comments (user_id, target_type, target_id, body, created_at)
            VALUES (?, 'build', ?, ?, ?)
            """,
            (auth.user["id"], build_id, body, iso()),
        )
        comment_id = int(cursor.lastrowid)
        log_activity(
            connection,
            project["id"],
            auth.user["id"],
            "comment",
            f"在构建《{build['name']}》下留下了测试反馈",
            "build",
            build_id,
        )
        connection.commit()
    return JSONResponse(
        {
            "ok": True,
            "comment": {
                "id": comment_id,
                "body": body,
                "author_name": auth.user["display_name"],
                "author_color": auth.user["avatar_color"],
                "timeago": "刚刚",
                "created_at": iso(),
            },
        }
    )
