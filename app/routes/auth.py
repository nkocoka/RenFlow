"""Login, logout and root redirect."""

from __future__ import annotations

from urllib.parse import urlparse

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from ..config import Settings
from ..database import db, iso
from ..security import (
    SESSION_COOKIE,
    WELCOME_COOKIE,
    create_session,
    login_throttle,
    verify_password,
)
from ..web import render, require_form_csrf

router = APIRouter()


def _safe_next(value: str | None) -> str:
    if not value:
        return "/"
    parsed = urlparse(value)
    if parsed.scheme or parsed.netloc or not value.startswith("/") or value.startswith("//"):
        return "/"
    return value


@router.get("/login")
def login_page(request: Request, next: str = "", error: str = ""):
    if getattr(request.state.auth, "authenticated", False):
        return RedirectResponse("/", status_code=303)
    settings = request.app.state.settings
    with db(settings) as connection:
        user_count = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if user_count == 0:
        return RedirectResponse("/setup", status_code=303)
    return render(
        request,
        "login.html",
        page_title="登录 · RenFlow",
        next_path=_safe_next(next),
        error=error,
    )


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    next: str = Form(""),
):
    settings: Settings = request.app.state.settings
    username = username.strip()
    with db(settings) as connection:
        if connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            return RedirectResponse("/setup", status_code=303)
    if login_throttle.is_blocked(request, username):
        return render(
            request,
            "login.html",
            page_title="登录 · RenFlow",
            next_path=_safe_next(next),
            error="尝试次数过多，请 5 分钟后再试。",
            username=username,
        )
    with db(settings) as connection:
        row = connection.execute(
            """
            SELECT id, username, email, display_name, role, password_hash, is_active,
                   last_login_at
            FROM users WHERE lower(username) = lower(?) OR lower(email) = lower(?)
            """,
            (username, username),
        ).fetchone()
        if row is None or not row["is_active"] or not verify_password(password, row["password_hash"]):
            login_throttle.fail(request, username)
            return render(
                request,
                "login.html",
                page_title="登录 · RenFlow",
                next_path=_safe_next(next),
                error="账户或密码不正确。",
                username=username,
                status_code=401,
            )
        project = connection.execute(
            "SELECT id FROM projects WHERE archived = 0 ORDER BY created_at ASC, id ASC LIMIT 1"
        ).fetchone()
        project_id = int(project["id"]) if project else None
        first_login = row["last_login_at"] is None
        connection.execute("DELETE FROM sessions WHERE expires_at < ?", (iso(),))
        token, _ = create_session(connection, int(row["id"]), project_id, settings.session_days)
        connection.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (iso(), row["id"]))
        connection.commit()
    login_throttle.reset(request, username)
    target = "/dashboard" if first_login else _safe_next(next)
    response = RedirectResponse(target, status_code=303)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_days * 86400,
        httponly=True,
        samesite="lax",
        secure=settings.secure_cookies,
        path="/",
    )
    if first_login:
        response.set_cookie(
            WELCOME_COOKIE,
            "1",
            max_age=600,
            httponly=True,
            samesite="lax",
            secure=settings.secure_cookies,
            path="/",
        )
    return response


@router.post("/logout")
def logout(request: Request, csrf_token: str = Form("")):
    require_form_csrf(request, csrf_token)
    settings: Settings = request.app.state.settings
    auth = request.state.auth
    if auth.session:
        with db(settings) as connection:
            connection.execute("DELETE FROM sessions WHERE token_hash = ?", (auth.session["token_hash"],))
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.get("/")
def index(request: Request):
    if not getattr(request.state.auth, "authenticated", False):
        return RedirectResponse("/login", status_code=303)
    return RedirectResponse("/dashboard", status_code=303)
