"""Resource library, versions, ratings and comments."""

from __future__ import annotations

import re
import sqlite3

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse

from ..database import db, iso
from ..permissions import allowed_category_names, can_manage_resource
from ..security import assert_csrf
from ..services import (
    CATEGORY_NAMES,
    RESOURCE_STATUSES,
    clean_text,
    get_comments,
    get_my_rating,
    get_ratings,
    get_resource,
    get_resources,
    get_versions,
    log_activity,
)
from ..tree import subtask_choices
from ..uploads import save_resource_file
from ..web import (
    render,
    require_permission,
    require_project,
    require_user,
)

router = APIRouter()

VERSION_PATTERN = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._+\- ]{0,31}$")


def csrf_header(request: Request) -> None:
    assert_csrf(request, request.headers.get("x-csrf-token"))


def _validate_version(value: str) -> str:
    version = (value or "").strip()
    if not version or not VERSION_PATTERN.fullmatch(version):
        raise HTTPException(
            status_code=400,
            detail="版本号需以字母或数字开头，仅支持字母、数字、点、下划线、加号与短横线（最多 32 位）。",
        )
    return version


def _validate_resource(connection: sqlite3.Connection, resource_id: int, project_id: int) -> sqlite3.Row:
    row = connection.execute(
        "SELECT * FROM resources WHERE id = ? AND project_id = ? AND is_deleted = 0",
        (resource_id, project_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="资源不存在。")
    return row


@router.get("/resources")
def resources_page(
    request: Request,
    q: str = "",
    category: str = "",
    status: str = "",
    sort: str = "updated",
):
    _, project = require_project(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        resources = get_resources(
            connection,
            project["id"],
            query=q.strip(),
            category=category,
            status=status,
            sort=sort,
        )
        category_counts: dict[str, int] = {}
        for row in connection.execute(
            "SELECT category, COUNT(*) AS total FROM resources WHERE project_id = ? AND is_deleted = 0 GROUP BY category",
            (project["id"],),
        ).fetchall():
            category_counts[row["category"]] = int(row["total"])
        status_counts = {
            row["status"]: int(row["total"])
            for row in connection.execute(
                "SELECT status, COUNT(*) AS total FROM resources WHERE project_id = ? AND is_deleted = 0 GROUP BY status",
                (project["id"],),
            ).fetchall()
        }
        total = sum(category_counts.values())
        workflow_tasks = subtask_choices(connection, project["id"])
    return render(
        request,
        "resources.html",
        active_nav="resources",
        page_title=f"资源库 · {project['name']}",
        resources=resources,
        q=q,
        selected_category=category,
        selected_status=status,
        selected_sort=sort,
        category_counts=category_counts,
        workflow_tasks=workflow_tasks,
        status_counts=status_counts,
        total=total,
    )


@router.get("/resources/{resource_id}")
def resource_detail(request: Request, resource_id: int):
    auth, project = require_project(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        resource = get_resource(connection, resource_id, project["id"])
        if resource is None:
            raise HTTPException(status_code=404, detail="资源不存在。")
        versions = get_versions(connection, resource_id)
        rating = get_ratings(connection, "resource", resource_id)
        my_rating = get_my_rating(connection, auth.user["id"], "resource", resource_id)
        comments = get_comments(connection, "resource", resource_id)
    visual_versions = [item for item in versions if item["mime_type"].startswith("image/")]
    return render(
        request,
        "resource_detail.html",
        active_nav="resources",
        page_title=f"{resource['title']} · RenFlow",
        resource=resource,
        versions=versions,
        rating=rating,
        my_rating=my_rating,
        comments=comments,
        visual_versions=visual_versions,
    )


@router.post("/api/resources")
def create_resource(
    request: Request,
    title: str = Form(""),
    category: str = Form(""),
    version: str = Form(""),
    changelog: str = Form(""),
    description: str = Form(""),
    status: str = Form("待审核"),
    workflow_node_id: str = Form(""),
    file: UploadFile | None = File(None),
    _: None = Depends(csrf_header),
):
    require_permission(request, "upload_resource")
    auth, project = require_project(request)
    allowed_categories = allowed_category_names(auth.role)
    title = clean_text(title, max_length=80)
    description = clean_text(description, max_length=1200)
    changelog = clean_text(changelog, max_length=600)
    if len(title) < 2:
        raise HTTPException(status_code=400, detail="资源名称至少需要 2 个字符。")
    if category not in CATEGORY_NAMES:
        raise HTTPException(status_code=400, detail="请选择有效的资源分类。")
    if category not in allowed_categories:
        raise HTTPException(
            status_code=403,
            detail="当前账户只能向自己负责的内容分类上传资源。",
        )
    if status not in RESOURCE_STATUSES:
        status = "待审核"
    version = _validate_version(version)
    if not changelog:
        raise HTTPException(status_code=400, detail="请填写本版本的变更说明。")
    settings = request.app.state.settings
    task_id: int | None = None
    task_title = ""
    if workflow_node_id.strip():
        try:
            task_id = int(workflow_node_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="请选择有效的子任务。") from exc
        with db(settings) as connection:
            task = connection.execute(
                """
                SELECT n.id, n.title FROM workflow_nodes n
                WHERE n.id = ? AND n.project_id = ? AND n.parent_id IS NOT NULL
                  AND NOT EXISTS (SELECT 1 FROM workflow_nodes c WHERE c.parent_id = n.id)
                """,
                (task_id, project["id"]),
            ).fetchone()
        if task is None:
            raise HTTPException(status_code=400, detail="请选择当前项目中的有效子任务。")
        task_title = task["title"]
    stored = save_resource_file(file, settings, category)
    try:
        with db(settings) as connection:
            cursor = connection.execute(
                """
                INSERT INTO resources (project_id, title, description, category, status,
                    created_by, workflow_node_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project["id"],
                    title,
                    description,
                    category,
                    status,
                    auth.user["id"],
                    task_id,
                    iso(),
                    iso(),
                ),
            )
            resource_id = int(cursor.lastrowid)
            connection.execute(
                """
                INSERT INTO resource_versions
                (resource_id, version, changelog, file_path, file_name, mime_type, file_size, uploaded_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    resource_id,
                    version,
                    changelog,
                    stored["relative_path"],
                    stored["file_name"],
                    stored["mime_type"],
                    stored["file_size"],
                    auth.user["id"],
                    iso(),
                ),
            )
            log_activity(
                connection,
                project["id"],
                auth.user["id"],
                "upload",
                f"上传了《{title}》{version}" + (f" · 子任务「{task_title}」" if task_title else ""),
                "resource",
                resource_id,
            )
            connection.commit()
    except Exception:
        (settings.data_dir / stored["relative_path"]).unlink(missing_ok=True)
        raise
    return JSONResponse(
        {"ok": True, "resource_id": resource_id, "redirect_url": f"/resources/{resource_id}"}
    )


@router.post("/api/resources/{resource_id}/versions")
def add_version(
    request: Request,
    resource_id: int,
    version: str = Form(""),
    changelog: str = Form(""),
    status: str = Form("待审核"),
    file: UploadFile | None = File(None),
    _: None = Depends(csrf_header),
):
    require_permission(request, "upload_resource")
    auth, project = require_project(request)
    settings = request.app.state.settings
    version = _validate_version(version)
    changelog = clean_text(changelog, max_length=600)
    if not changelog:
        raise HTTPException(status_code=400, detail="请填写本版本的变更说明。")
    if status not in RESOURCE_STATUSES:
        status = "待审核"
    with db(settings) as connection:
        resource = _validate_resource(connection, resource_id, project["id"])
    if resource["category"] not in allowed_category_names(auth.role):
        raise HTTPException(
            status_code=403,
            detail="当前账户只能向自己负责的内容分类上传版本。",
        )
    stored = save_resource_file(file, settings, resource["category"])
    try:
        with db(settings) as connection:
            existing = connection.execute(
                "SELECT 1 FROM resource_versions WHERE resource_id = ? AND version = ?",
                (resource_id, version),
            ).fetchone()
            if existing:
                (settings.data_dir / stored["relative_path"]).unlink(missing_ok=True)
                raise HTTPException(status_code=409, detail=f"版本 {version} 已存在，请使用新的版本号。")
            connection.execute(
                """
                INSERT INTO resource_versions
                (resource_id, version, changelog, file_path, file_name, mime_type, file_size, uploaded_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    resource_id,
                    version,
                    changelog,
                    stored["relative_path"],
                    stored["file_name"],
                    stored["mime_type"],
                    stored["file_size"],
                    auth.user["id"],
                    iso(),
                ),
            )
            connection.execute(
                "UPDATE resources SET status = ?, updated_at = ? WHERE id = ?",
                (status, iso(), resource_id),
            )
            log_activity(
                connection,
                project["id"],
                auth.user["id"],
                "version",
                f"将《{resource['title']}》更新至 {version}",
                "resource",
                resource_id,
            )
            connection.commit()
    except HTTPException:
        raise
    except Exception:
        (settings.data_dir / stored["relative_path"]).unlink(missing_ok=True)
        raise
    return JSONResponse(
        {"ok": True, "redirect_url": f"/resources/{resource_id}", "message": f"已上传版本 {version}"}
    )


@router.post("/api/resources/{resource_id}/update")
def update_resource(
    request: Request,
    resource_id: int,
    title: str = Form(""),
    description: str = Form(""),
    category: str = Form(""),
    status: str = Form(""),
    _: None = Depends(csrf_header),
):
    auth, project = require_project(request)
    settings = request.app.state.settings
    title = clean_text(title, max_length=80)
    description = clean_text(description, max_length=1200)
    if len(title) < 2:
        raise HTTPException(status_code=400, detail="资源名称至少需要 2 个字符。")
    if category not in CATEGORY_NAMES:
        raise HTTPException(status_code=400, detail="请选择有效的资源分类。")
    if status not in RESOURCE_STATUSES:
        raise HTTPException(status_code=400, detail="请选择有效的状态。")
    with db(settings) as connection:
        existing = _validate_resource(connection, resource_id, project["id"])
        if not can_manage_resource(auth.role, existing["category"]):
            raise HTTPException(status_code=403, detail="当前账户不能管理该资源。")
        if not auth.can("manage_resource") and category != existing["category"]:
            raise HTTPException(status_code=403, detail="当前账户不能修改资源分类。")
        connection.execute(
            """
            UPDATE resources SET title = ?, description = ?, category = ?, status = ?, updated_at = ?
            WHERE id = ?
            """,
            (title, description, category, status, iso(), resource_id),
        )
        log_activity(
            connection,
            project["id"],
            auth.user["id"],
            "status",
            f"更新了《{title}》的资料 · {status}",
            "resource",
            resource_id,
        )
        connection.commit()
    return JSONResponse({"ok": True, "message": "资源资料已更新。", "redirect_url": f"/resources/{resource_id}"})


@router.post("/api/resources/{resource_id}/status")
def update_status(
    request: Request,
    resource_id: int,
    status: str = Form(""),
    _: None = Depends(csrf_header),
):
    auth, project = require_project(request)
    if status not in RESOURCE_STATUSES:
        raise HTTPException(status_code=400, detail="无效的资源状态。")
    settings = request.app.state.settings
    with db(settings) as connection:
        resource = _validate_resource(connection, resource_id, project["id"])
        if not can_manage_resource(auth.role, resource["category"]):
            raise HTTPException(status_code=403, detail="当前账户不能管理该资源。")
        connection.execute(
            "UPDATE resources SET status = ?, updated_at = ? WHERE id = ?",
            (status, iso(), resource_id),
        )
        log_activity(
            connection,
            project["id"],
            auth.user["id"],
            "status",
            f"将《{resource['title']}》标记为 {status}",
            "resource",
            resource_id,
        )
        connection.commit()
    return JSONResponse({"ok": True, "status": status, "message": f"已标记为「{status}」。"})


@router.post("/api/resources/{resource_id}/delete")
def delete_resource(
    request: Request,
    resource_id: int,
    _: None = Depends(csrf_header),
):
    auth, project = require_project(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        resource = _validate_resource(connection, resource_id, project["id"])
        if not can_manage_resource(auth.role, resource["category"]):
            raise HTTPException(status_code=403, detail="当前账户不能管理该资源。")
        connection.execute("UPDATE resources SET is_deleted = 1, updated_at = ? WHERE id = ?", (iso(), resource_id))
        log_activity(
            connection,
            project["id"],
            auth.user["id"],
            "archive",
            f"将《{resource['title']}》移入归档",
            "resource",
            resource_id,
        )
        connection.commit()
    return JSONResponse({"ok": True, "message": "资源已移入归档。", "redirect_url": "/resources"})


@router.post("/api/resources/{resource_id}/rating")
def rate_resource(
    request: Request,
    resource_id: int,
    score: int = Form(0),
    _: None = Depends(csrf_header),
):
    auth = require_user(request)
    _, project = require_project(request)
    if score < 1 or score > 5:
        raise HTTPException(status_code=400, detail="评分必须为 1 到 5 星。")
    settings = request.app.state.settings
    with db(settings) as connection:
        resource = _validate_resource(connection, resource_id, project["id"])
        previous = get_my_rating(connection, auth.user["id"], "resource", resource_id)
        stamp = iso()
        connection.execute(
            """
            INSERT INTO ratings (user_id, target_type, target_id, score, created_at, updated_at)
            VALUES (?, 'resource', ?, ?, ?, ?)
            ON CONFLICT(user_id, target_type, target_id)
            DO UPDATE SET score = excluded.score, updated_at = excluded.updated_at
            """,
            (auth.user["id"], resource_id, score, stamp, stamp),
        )
        if previous != score:
            log_activity(
                connection,
                project["id"],
                auth.user["id"],
                "rating",
                f"为《{resource['title']}》评分 {score} 星",
                "resource",
                resource_id,
            )
        aggregate = get_ratings(connection, "resource", resource_id)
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


@router.post("/api/resources/{resource_id}/comments")
def comment_resource(
    request: Request,
    resource_id: int,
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
        resource = _validate_resource(connection, resource_id, project["id"])
        cursor = connection.execute(
            """
            INSERT INTO comments (user_id, target_type, target_id, body, created_at)
            VALUES (?, 'resource', ?, ?, ?)
            """,
            (auth.user["id"], resource_id, body, iso()),
        )
        comment_id = int(cursor.lastrowid)
        log_activity(
            connection,
            project["id"],
            auth.user["id"],
            "comment",
            f"在《{resource['title']}》下留下了评论",
            "resource",
            resource_id,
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
