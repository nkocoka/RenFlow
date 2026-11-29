"""One-time first-run setup for the super administrator."""

from __future__ import annotations

import re
import secrets
import sqlite3

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from ..database import db, iso
from ..security import SESSION_COOKIE, WELCOME_COOKIE, create_session, hash_password
from ..seed import attach_default_project
from ..services import log_activity
from ..web import render

router = APIRouter()
SETUP_COOKIE = "renflow_setup"
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,24}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _user_count(connection) -> int:
    return int(connection.execute("SELECT COUNT(*) FROM users").fetchone()[0])


def _setup_response(request: Request, token: str, *, error: str = "", form=None, status_code: int = 200, set_cookie: bool = False):
    response = render(
        request,
        "setup.html",
        page_title="初始化 · RenFlow",
        setup_token=token,
        error=error,
        form=form or {},
        status_code=status_code,
    )
    if set_cookie:
        settings = request.app.state.settings
        response.set_cookie(
            SETUP_COOKIE,
            token,
            max_age=3600,
            httponly=True,
            samesite="lax",
            secure=settings.secure_cookies,
            path="/",
        )
    return response


@router.get("/setup")
def setup_page(request: Request):
    settings = request.app.state.settings
    with db(settings) as connection:
        if _user_count(connection):
            return RedirectResponse("/login", status_code=303)
    token = request.cookies.get(SETUP_COOKIE)
    set_cookie = not bool(token)
    if not token:
        token = secrets.token_urlsafe(32)
    return _setup_response(request, token, set_cookie=set_cookie)


@router.post("/setup")
def setup_submit(
    request: Request,
    display_name: str = Form(""),
    username: str = Form(""),
    email: str = Form(""),
    password: str = Form(""),
    confirm_password: str = Form(""),
    setup_token: str = Form(""),
):
    settings = request.app.state.settings
    with db(settings) as connection:
        if _user_count(connection):
            return RedirectResponse("/login", status_code=303)

    cookie_token = request.cookies.get(SETUP_COOKIE)
    if not cookie_token or not setup_token or not secrets.compare_digest(cookie_token, setup_token):
        return _setup_response(
            request,
            cookie_token or setup_token or secrets.token_urlsafe(32),
            error="初始化校验失败，请刷新页面后重试。",
            status_code=403,
        )

    display_name = display_name.strip()
    username = username.strip()
    email = email.strip().lower()
    form = {"display_name": display_name, "username": username, "email": email}
    errors: list[str] = []
    if len(display_name) < 2 or len(display_name) > 40:
        errors.append("显示名称需为 2–40 个字符。")
    if not USERNAME_PATTERN.fullmatch(username):
        errors.append("用户名需为 3–24 位字母、数字或下划线。")
    if not EMAIL_PATTERN.fullmatch(email):
        errors.append("请输入有效的邮箱地址。")
    if len(password) < 10:
        errors.append("密码至少需要 10 个字符。")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        errors.append("密码必须同时包含字母和数字。")
    if password != confirm_password:
        errors.append("两次输入的密码不一致。")
    if errors:
        return _setup_response(
            request,
            cookie_token,
            error=" ".join(errors),
            form=form,
            status_code=400,
        )

    try:
        with db(settings) as connection:
            if _user_count(connection):
                return RedirectResponse("/login", status_code=303)
            cursor = connection.execute(
                """
                INSERT INTO users (username, email, password_hash, display_name, role, title, bio,
                    avatar_color, is_active, last_login_at, created_at)
                VALUES (?, ?, ?, ?, 'super_admin', '系统管理员', '', '#2557E0', 1, ?, ?)
                """,
                (username, email, hash_password(password), display_name, iso(), iso()),
            )
            user_id = int(cursor.lastrowid)
            project = connection.execute(
                "SELECT id FROM projects ORDER BY id ASC LIMIT 1"
            ).fetchone()
            project_id = int(project["id"]) if project else None
            attach_default_project(connection, user_id)
            token, _ = create_session(connection, user_id, project_id, settings.session_days)
            if project_id:
                log_activity(
                    connection,
                    project_id,
                    user_id,
                    "setup",
                    "完成系统初始化并创建超级管理员账户",
                    "user",
                    user_id,
                )
            connection.commit()
    except sqlite3.IntegrityError:
        return _setup_response(
            request,
            cookie_token,
            error="用户名或邮箱已被使用，请更换后重试。",
            form=form,
            status_code=409,
        )

    response = RedirectResponse("/dashboard", status_code=303)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_days * 86400,
        httponly=True,
        samesite="lax",
        secure=settings.secure_cookies,
        path="/",
    )
    response.set_cookie(
        WELCOME_COOKIE,
        "1",
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=settings.secure_cookies,
        path="/",
    )
    response.delete_cookie(SETUP_COOKIE, path="/")
    return response
