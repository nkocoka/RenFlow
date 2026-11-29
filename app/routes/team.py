"""Team directory and super-admin account management."""

from __future__ import annotations

import re
import sqlite3

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse

from ..database import db, iso
from ..permissions import ROLE_ORDER
from ..security import assert_csrf, hash_password
from ..services import clean_text, log_activity
from ..uploads import delete_data_file
from ..web import render, require_permission, require_project

router = APIRouter()
USERNAME_PATTERN = re.compile(r"^[a-zA-Z0-9_]{3,24}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def csrf_header(request: Request) -> None:
    assert_csrf(request, request.headers.get("x-csrf-token"))


def _active_super_admins(connection: sqlite3.Connection, exclude_id: int | None = None) -> int:
    sql = "SELECT COUNT(*) FROM users WHERE role = 'super_admin' AND is_active = 1"
    params: tuple = ()
    if exclude_id is not None:
        sql += " AND id != ?"
        params = (exclude_id,)
    return int(connection.execute(sql, params).fetchone()[0])


@router.get("/team")
def team_page(request: Request):
    auth, project = require_project(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        members = []
        for row in connection.execute(
            "SELECT * FROM users ORDER BY CASE role WHEN 'super_admin' THEN 0 WHEN 'producer' THEN 1 WHEN 'artist' THEN 2 WHEN 'writer' THEN 3 WHEN 'programmer' THEN 4 WHEN 'audio' THEN 5 ELSE 6 END, created_at ASC"
        ).fetchall():
            stats = {
                "resources": connection.execute(
                    "SELECT COUNT(*) FROM resources WHERE created_by = ? AND is_deleted = 0", (row["id"],)
                ).fetchone()[0],
                "versions": connection.execute(
                    "SELECT COUNT(*) FROM resource_versions WHERE uploaded_by = ?", (row["id"],)
                ).fetchone()[0],
                "comments": connection.execute(
                    "SELECT COUNT(*) FROM comments WHERE user_id = ?", (row["id"],)
                ).fetchone()[0],
                "ratings": connection.execute(
                    "SELECT COUNT(*) FROM ratings WHERE user_id = ?", (row["id"],)
                ).fetchone()[0],
                "builds": connection.execute(
                    "SELECT COUNT(*) FROM builds WHERE uploaded_by = ?", (row["id"],)
                ).fetchone()[0],
            }
            item = dict(row)
            item.pop("password_hash", None)
            item["stats"] = stats
            members.append(item)
        comment_total = connection.execute("SELECT COUNT(*) FROM comments").fetchone()[0]
        rating_total = connection.execute("SELECT COUNT(*) FROM ratings").fetchone()[0]
        resource_total = sum(member["stats"]["resources"] for member in members)
    return render(
        request,
        "team.html",
        active_nav="team",
        page_title=f"团队 · {project['name']}",
        members=members,
        comment_total=comment_total,
        rating_total=rating_total,
        resource_total=resource_total,
        role_order=ROLE_ORDER,
        can_manage=auth.can("manage_users"),
    )


@router.post("/api/users")
def create_user(
    request: Request,
    request_username: str = Form("", alias="username"),
    email: str = Form(""),
    display_name: str = Form(""),
    role: str = Form("artist"),
    title: str = Form(""),
    password: str = Form(""),
    _: None = Depends(csrf_header),
):
    auth = require_permission(request, "manage_users")
    auth, project = require_project(request)
    username = request_username.strip()
    email = email.strip().lower()
    display_name = clean_text(display_name, max_length=40)
    title = clean_text(title, max_length=80)
    if not USERNAME_PATTERN.fullmatch(username):
        raise HTTPException(status_code=400, detail="用户名需为 3–24 位字母、数字或下划线。")
    if not EMAIL_PATTERN.fullmatch(email):
        raise HTTPException(status_code=400, detail="请输入有效的邮箱地址。")
    if len(display_name) < 2:
        raise HTTPException(status_code=400, detail="显示名称至少需要 2 个字符。")
    if role not in ROLE_ORDER:
        raise HTTPException(status_code=400, detail="无效的角色。")
    if len(password) < 10 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise HTTPException(status_code=400, detail="密码至少需要 10 个字符，并同时包含字母和数字。")
    avatar_colors = ["#F26B3A", "#2E8B57", "#2557E0", "#7C5CE0", "#0F8B8D", "#C25E8A"]
    color = avatar_colors[(len(display_name) + len(username)) % len(avatar_colors)]
    settings = request.app.state.settings
    try:
        with db(settings) as connection:
            cursor = connection.execute(
                """
                INSERT INTO users (username, email, password_hash, display_name, role, title, bio, avatar_color, created_at)
                VALUES (?, ?, ?, ?, ?, ?, '', ?, ?)
                """,
                (username, email, hash_password(password), display_name, role, title, color, iso()),
            )
            user_id = int(cursor.lastrowid)
            log_activity(
                connection,
                project["id"],
                auth.user["id"],
                "team",
                f"创建了新账户 {display_name}",
                "user",
                user_id,
            )
            connection.commit()
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="用户名或邮箱已被使用。") from exc
    return JSONResponse({"ok": True, "user_id": user_id, "message": "账户已创建。"})


@router.post("/api/users/{user_id}/role")
def update_role(
    request: Request,
    user_id: int,
    role: str = Form(""),
    _: None = Depends(csrf_header),
):
    auth = require_permission(request, "manage_users")
    auth, project = require_project(request)
    if role not in ROLE_ORDER:
        raise HTTPException(status_code=400, detail="无效的角色。")
    settings = request.app.state.settings
    with db(settings) as connection:
        target = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="账户不存在。")
        if target["role"] == "super_admin" and role != "super_admin" and _active_super_admins(connection, user_id) == 0:
            raise HTTPException(status_code=400, detail="至少需要保留一名启用中的超级管理员。")
        connection.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
        log_activity(
            connection,
            project["id"],
            auth.user["id"],
            "team",
            f"更新了 {target['display_name']} 的账户配置",
            "user",
            user_id,
        )
        connection.commit()
    return JSONResponse({"ok": True, "role": role, "message": "账户配置已更新。"})


@router.post("/api/users/{user_id}/toggle")
def toggle_user(
    request: Request,
    user_id: int,
    _: None = Depends(csrf_header),
):
    auth = require_permission(request, "manage_users")
    auth, project = require_project(request)
    if user_id == auth.user["id"]:
        raise HTTPException(status_code=400, detail="不能停用自己的账户。")
    settings = request.app.state.settings
    with db(settings) as connection:
        target = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="账户不存在。")
        new_state = 0 if target["is_active"] else 1
        if (
            not new_state
            and target["role"] == "super_admin"
            and _active_super_admins(connection, user_id) == 0
        ):
            raise HTTPException(status_code=400, detail="至少需要保留一名启用中的超级管理员。")
        connection.execute("UPDATE users SET is_active = ? WHERE id = ?", (new_state, user_id))
        if not new_state:
            connection.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        log_activity(
            connection,
            project["id"],
            auth.user["id"],
            "team",
            f"{'启用' if new_state else '停用'}了 {target['display_name']} 的账户",
            "user",
            user_id,
        )
        connection.commit()
    return JSONResponse(
        {"ok": True, "active": bool(new_state), "message": "账户已启用。" if new_state else "账户已停用。"}
    )


@router.post("/api/users/{user_id}/reset-password")
def reset_password(
    request: Request,
    user_id: int,
    password: str = Form(""),
    _: None = Depends(csrf_header),
):
    auth = require_permission(request, "manage_users")
    auth, project = require_project(request)
    if len(password) < 10 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise HTTPException(status_code=400, detail="密码至少需要 10 个字符，并同时包含字母和数字。")
    settings = request.app.state.settings
    with db(settings) as connection:
        target = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="账户不存在。")
        connection.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(password), user_id)
        )
        log_activity(
            connection,
            project["id"],
            auth.user["id"],
            "team",
            f"重置了 {target['display_name']} 的登录密码",
            "user",
            user_id,
        )
        connection.commit()
    return JSONResponse({"ok": True, "message": "密码已重置。"})


@router.post("/api/users/{user_id}/delete")
def delete_user(
    request: Request,
    user_id: int,
    _: None = Depends(csrf_header),
):
    auth = require_permission(request, "manage_users")
    auth, project = require_project(request)
    if user_id == auth.user["id"]:
        raise HTTPException(status_code=400, detail="不能删除自己的账户。")
    settings = request.app.state.settings
    avatar_path = None
    with db(settings) as connection:
        target = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="账户不存在。")
        if target["is_active"]:
            raise HTTPException(status_code=400, detail="请先停用账户，再执行永久删除。")
        if _active_super_admins(connection) == 0:
            raise HTTPException(status_code=400, detail="至少需要保留一名启用中的超级管理员。")
        avatar_path = target["avatar_path"]
        log_activity(
            connection,
            project["id"],
            auth.user["id"],
            "team",
            f"永久删除了停用账户 {target['display_name']}",
            "user",
            user_id,
        )
        connection.execute("DELETE FROM users WHERE id = ?", (user_id,))
        connection.commit()
    delete_data_file(settings, avatar_path)
    return JSONResponse({"ok": True, "message": "停用账户已永久删除。", "redirect_url": "/team"})
