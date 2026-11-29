"""Profile, project settings and project switching."""

from __future__ import annotations

import re
import sqlite3
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse

from ..branding import load_branding, save_branding
from ..database import db, iso
from ..project_template import create_project_from_template, template_label
from ..security import assert_csrf, hash_password, verify_password
from ..services import STAGES, clean_text, log_activity, next_project_slug, valid_date
from ..uploads import (
    delete_build_directory,
    delete_data_file,
    save_brand_icon,
    save_project_background,
    save_user_avatar,
)
from ..web import (
    redirect,
    render,
    require_form_csrf,
    require_permission,
    require_project,
    require_user,
)

router = APIRouter()
HEX_PATTERN = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _csrf_header(request: Request) -> None:
    assert_csrf(request, request.headers.get("x-csrf-token"))


def _safe_next(value: str | None) -> str:
    if not value:
        return "/dashboard"
    parsed = urlparse(value)
    if parsed.scheme or parsed.netloc or not value.startswith("/") or value.startswith("//"):
        return "/dashboard"
    return value


def _projects(connection: sqlite3.Connection) -> list[dict]:
    return [dict(row) for row in connection.execute(
        "SELECT * FROM projects WHERE archived = 0 ORDER BY created_at ASC, id ASC"
    ).fetchall()]


@router.get("/settings")
def settings_page(request: Request):
    auth, project = require_project(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        members_count = connection.execute("SELECT COUNT(*) FROM users WHERE is_active = 1").fetchone()[0]
        resource_count = connection.execute(
            "SELECT COUNT(*) FROM resources WHERE project_id = ? AND is_deleted = 0", (project["id"],)
        ).fetchone()[0]
        version_count = connection.execute(
            "SELECT COUNT(*) FROM resource_versions rv JOIN resources r ON r.id = rv.resource_id "
            "WHERE r.project_id = ? AND r.is_deleted = 0",
            (project["id"],),
        ).fetchone()[0]
        build_total = sum(
            item.stat().st_size for item in settings.build_dir.rglob("*") if item.is_file()
        )
        upload_total = sum(
            item.stat().st_size for item in settings.upload_dir.rglob("*") if item.is_file()
        )
    db_size = settings.database_path.stat().st_size if settings.database_path.exists() else 0
    return render(
        request,
        "settings.html",
        active_nav="settings",
        page_title="设置 · RenFlow",
        members_count=members_count,
        resource_count=resource_count,
        version_count=version_count,
        db_size=db_size,
        upload_total=upload_total,
        build_total=build_total,
        can_manage_project=auth.can("manage_project"),
        can_manage_branding=auth.can("manage_branding"),
        template_label=template_label(),
    )


@router.post("/api/settings/branding")
def update_branding(
    request: Request,
    brand_name: str = Form(""),
    brand_tagline: str = Form(""),
    login_title: str = Form(""),
    login_subtitle: str = Form(""),
    remove_icon: str = Form(""),
    file: UploadFile | None = File(None),
    csrf_token: str = Form(""),
):
    require_form_csrf(request, csrf_token)
    auth = require_permission(request, "manage_branding")
    settings = request.app.state.settings
    name = clean_text(brand_name, max_length=40)
    tagline = clean_text(brand_tagline, max_length=80)
    login_name = clean_text(login_title or name, max_length=40)
    login_tagline = clean_text(login_subtitle or tagline, max_length=80)
    if len(name) < 2 or len(tagline) < 2 or len(login_name) < 2 or len(login_tagline) < 2:
        return redirect("/settings", "品牌名称与副标题至少需要 2 个字符。", "error")
    old = load_branding(settings)
    old_icon = old["brand_icon"]
    icon_path = None
    if file is not None and file.filename:
        stored = save_brand_icon(file, settings)
        icon_path = stored["relative_path"]
    elif remove_icon == "1":
        icon_path = ""
    save_branding(
        settings,
        name=name,
        tagline=tagline,
        login_title=login_name,
        login_subtitle=login_tagline,
        icon=icon_path,
    )
    if icon_path is not None and old_icon and old_icon != icon_path:
        (settings.data_dir / old_icon).unlink(missing_ok=True)
    if auth.project:
        with db(settings) as connection:
            log_activity(
                connection,
                auth.project["id"],
                auth.user["id"],
                "project",
                "更新了系统品牌名称与图标",
                "project",
                auth.project["id"],
            )
            connection.commit()
    return JSONResponse({"ok": True, "message": "品牌设置已更新。", "redirect_url": "/settings"})


@router.post("/api/profile")
def update_profile(
    request: Request,
    display_name: str = Form(""),
    title: str = Form(""),
    bio: str = Form(""),
    avatar_color: str = Form("#2557E0"),
    csrf_token: str = Form(""),
):
    require_form_csrf(request, csrf_token)
    auth = require_user(request)
    display_name = clean_text(display_name, max_length=40)
    title = clean_text(title, max_length=80)
    bio = clean_text(bio, max_length=400)
    if len(display_name) < 2:
        return redirect("/settings", "显示名称至少需要 2 个字符。", "error")
    if not HEX_PATTERN.fullmatch(avatar_color):
        avatar_color = auth.user["avatar_color"]
    settings = request.app.state.settings
    with db(settings) as connection:
        connection.execute(
            "UPDATE users SET display_name = ?, title = ?, bio = ?, avatar_color = ? WHERE id = ?",
            (display_name, title, bio, avatar_color, auth.user["id"]),
        )
        connection.commit()
    return redirect("/settings", "账户资料已更新。")


@router.post("/api/profile/avatar")
def update_avatar(
    request: Request,
    file: UploadFile | None = File(None),
    csrf_token: str = Form(""),
):
    require_form_csrf(request, csrf_token)
    auth = require_user(request)
    settings = request.app.state.settings
    stored = save_user_avatar(file, settings)
    old_path = auth.user.get("avatar_path")
    try:
        with db(settings) as connection:
            connection.execute(
                "UPDATE users SET avatar_path = ? WHERE id = ?",
                (stored["relative_path"], auth.user["id"]),
            )
            connection.commit()
    except Exception:
        (settings.data_dir / stored["relative_path"]).unlink(missing_ok=True)
        raise
    if old_path:
        (settings.data_dir / old_path).unlink(missing_ok=True)
    return JSONResponse({"ok": True, "message": "头像已更新。", "redirect_url": "/settings"})


@router.post("/api/profile/password")
def update_password(
    request: Request,
    current_password: str = Form(""),
    new_password: str = Form(""),
    confirm_password: str = Form(""),
    csrf_token: str = Form(""),
):
    require_form_csrf(request, csrf_token)
    auth = require_user(request)
    if new_password != confirm_password:
        return redirect("/settings", "两次输入的新密码不一致。", "error")
    if len(new_password) < 8:
        return redirect("/settings", "新密码至少需要 8 个字符。", "error")
    settings = request.app.state.settings
    with db(settings) as connection:
        row = connection.execute("SELECT password_hash FROM users WHERE id = ?", (auth.user["id"],)).fetchone()
        if row is None or not verify_password(current_password, row["password_hash"]):
            return redirect("/settings", "当前密码不正确。", "error")
        connection.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(new_password), auth.user["id"]),
        )
        connection.commit()
    return redirect("/settings", "登录密码已更新。")


@router.post("/switch-project/{project_id}")
def switch_project(
    request: Request,
    project_id: int,
    csrf_token: str = Form(""),
    next: str = Form("/dashboard"),
):
    require_form_csrf(request, csrf_token)
    auth = require_user(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        project = connection.execute(
            "SELECT id FROM projects WHERE id = ? AND archived = 0", (project_id,)
        ).fetchone()
        if project is None:
            raise HTTPException(status_code=404, detail="项目不存在。")
        if auth.session:
            connection.execute(
                "UPDATE sessions SET current_project_id = ? WHERE token_hash = ?",
                (project_id, auth.session["token_hash"]),
            )
            connection.commit()
    return RedirectResponse(_safe_next(next), status_code=303)


@router.post("/api/projects/background")
def upload_project_background(
    request: Request,
    file: UploadFile | None = File(None),
    csrf_token: str = Form(""),
):
    require_form_csrf(request, csrf_token)
    auth = require_permission(request, "manage_project_background")
    auth, current = require_project(request)
    settings = request.app.state.settings
    stored = save_project_background(file, settings)
    old_path = current.get("cover_path")
    try:
        with db(settings) as connection:
            connection.execute(
                "UPDATE projects SET cover_path = ?, updated_at = ? WHERE id = ?",
                (stored["relative_path"], iso(), current["id"]),
            )
            log_activity(
                connection,
                current["id"],
                auth.user["id"],
                "project",
                "更新了项目背景",
                "project",
                current["id"],
            )
            connection.commit()
    except Exception:
        (settings.data_dir / stored["relative_path"]).unlink(missing_ok=True)
        raise
    if old_path:
        (settings.data_dir / old_path).unlink(missing_ok=True)
    return JSONResponse({"ok": True, "message": "项目背景已更新。", "redirect_url": "/dashboard"})


@router.post("/api/projects/background/remove")
def remove_project_background(request: Request):
    assert_csrf(request, request.headers.get("x-csrf-token"))
    auth = require_permission(request, "manage_project_background")
    auth, current = require_project(request)
    settings = request.app.state.settings
    old_path = current.get("cover_path")
    with db(settings) as connection:
        connection.execute(
            "UPDATE projects SET cover_path = NULL, updated_at = ? WHERE id = ?",
            (iso(), current["id"]),
        )
        log_activity(
            connection,
            current["id"],
            auth.user["id"],
            "project",
            "移除了项目背景",
            "project",
            current["id"],
        )
        connection.commit()
    if old_path:
        (settings.data_dir / old_path).unlink(missing_ok=True)
    return JSONResponse({"ok": True, "message": "项目背景已移除。", "redirect_url": "/dashboard"})


@router.post("/api/projects")
def create_project(
    request: Request,
    name: str = Form(""),
    english_name: str = Form(""),
    description: str = Form(""),
    stage: str = Form("概念"),
    target_date: str = Form(""),
    accent_color: str = Form("#2557E0"),
    csrf_token: str = Form(""),
):
    require_form_csrf(request, csrf_token)
    auth = require_permission(request, "manage_project")
    name = clean_text(name, max_length=60)
    if len(name) < 2:
        return redirect("/settings", "项目名称至少需要 2 个字符。", "error")
    if stage not in STAGES:
        stage = "概念"
    parsed_date = valid_date(target_date)
    if target_date and not parsed_date:
        return redirect("/settings", "目标日期格式应为 YYYY-MM-DD。", "error")
    if not HEX_PATTERN.fullmatch(accent_color):
        accent_color = "#2557E0"
    settings = request.app.state.settings
    with db(settings) as connection:
        slug = next_project_slug(connection, english_name or "project")
        project_id = create_project_from_template(
            connection,
            name=name,
            slug=slug,
            english_name=clean_text(english_name, max_length=80),
            description=clean_text(description, max_length=1600),
            stage=stage,
            target_date=parsed_date,
            accent_color=accent_color,
            created_by=auth.user["id"],
        )
        log_activity(
            connection,
            project_id,
            auth.user["id"],
            "project",
            f"创建项目「{name}」，套用 {template_label()}",
            "project",
            project_id,
        )
        connection.execute(
            "UPDATE sessions SET current_project_id = ? WHERE token_hash = ?",
            (project_id, auth.session["token_hash"]),
        )
        connection.commit()
    return redirect("/dashboard", f"项目「{name}」已创建。")


@router.post("/api/projects/{project_id}")
def update_project(
    request: Request,
    project_id: int,
    name: str = Form(""),
    english_name: str = Form(""),
    description: str = Form(""),
    stage: str = Form("概念"),
    target_date: str = Form(""),
    accent_color: str = Form("#2557E0"),
    csrf_token: str = Form(""),
):
    require_form_csrf(request, csrf_token)
    auth = require_permission(request, "manage_project")
    auth, current = require_project(request)
    if current["id"] != project_id:
        raise HTTPException(status_code=400, detail="请先切换到要编辑的项目。")
    name = clean_text(name, max_length=60)
    if len(name) < 2:
        return redirect("/settings", "项目名称至少需要 2 个字符。", "error")
    if stage not in STAGES:
        stage = "概念"
    parsed_date = valid_date(target_date)
    if target_date and not parsed_date:
        return redirect("/settings", "目标日期格式应为 YYYY-MM-DD。", "error")
    if not HEX_PATTERN.fullmatch(accent_color):
        accent_color = current["accent_color"]
    settings = request.app.state.settings
    with db(settings) as connection:
        connection.execute(
            """
            UPDATE projects SET name = ?, english_name = ?, description = ?,
                stage = ?, target_date = ?, accent_color = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                name,
                clean_text(english_name, max_length=80),
                clean_text(description, max_length=1600),
                stage,
                parsed_date,
                accent_color,
                iso(),
                project_id,
            ),
        )
        if current["stage"] != stage:
            log_activity(
                connection,
                project_id,
                auth.user["id"],
                "workflow",
                f"将项目阶段推进至「{stage}」",
                "project",
                project_id,
            )
        else:
            log_activity(
                connection,
                project_id,
                auth.user["id"],
                "project",
                "更新了项目资料",
                "project",
                project_id,
            )
        connection.commit()
    return redirect("/settings", "项目资料已更新。")


@router.post("/api/projects/{project_id}/delete")
def delete_project(
    request: Request,
    project_id: int,
    _: None = Depends(_csrf_header),
):
    require_permission(request, "manage_project")
    settings = request.app.state.settings
    with db(settings) as connection:
        target = connection.execute(
            "SELECT * FROM projects WHERE id = ? AND archived = 0", (project_id,)
        ).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="项目不存在。")
        active_projects = int(
            connection.execute("SELECT COUNT(*) FROM projects WHERE archived = 0").fetchone()[0]
        )
        if active_projects <= 1:
            raise HTTPException(status_code=400, detail="至少需要保留一个项目，请先创建新项目再删除。")

        resource_ids = [
            int(row["id"])
            for row in connection.execute(
                "SELECT id FROM resources WHERE project_id = ?", (project_id,)
            ).fetchall()
        ]
        build_ids = [
            int(row["id"])
            for row in connection.execute(
                "SELECT id FROM builds WHERE project_id = ?", (project_id,)
            ).fetchall()
        ]
        version_paths = [
            row["file_path"]
            for row in connection.execute(
                "SELECT rv.file_path FROM resource_versions rv "
                "JOIN resources r ON r.id = rv.resource_id WHERE r.project_id = ?",
                (project_id,),
            ).fetchall()
        ]
        build_paths = [
            row["build_path"]
            for row in connection.execute(
                "SELECT build_path FROM builds WHERE project_id = ?", (project_id,)
            ).fetchall()
        ]
        cover_path = target["cover_path"]

        for target_type, ids in (("resource", resource_ids), ("build", build_ids)):
            if not ids:
                continue
            placeholders = ",".join("?" for _ in ids)
            connection.execute(
                f"DELETE FROM comments WHERE target_type = ? AND target_id IN ({placeholders})",
                (target_type, *ids),
            )
            connection.execute(
                f"DELETE FROM ratings WHERE target_type = ? AND target_id IN ({placeholders})",
                (target_type, *ids),
            )
        connection.execute(
            "DELETE FROM comments WHERE target_type = 'project' AND target_id = ?", (project_id,)
        )
        connection.execute(
            "DELETE FROM ratings WHERE target_type = 'project' AND target_id = ?", (project_id,)
        )
        connection.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        connection.commit()

    for path in version_paths:
        delete_data_file(settings, path)
    for build_path in build_paths:
        delete_build_directory(settings, build_path)
    delete_data_file(settings, cover_path)
    return JSONResponse({"ok": True, "message": "项目已永久删除。", "redirect_url": "/settings"})
