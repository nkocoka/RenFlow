"""Authentication primitives, sessions and CSRF helpers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import sqlite3
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from fastapi import HTTPException, Request

from .database import iso, parse_iso, utcnow
from .permissions import role_can

SESSION_COOKIE = "renflow_session"
WELCOME_COOKIE = "renflow_welcome"
PASSWORD_ALGORITHM = "pbkdf2_sha256"
PASSWORD_ITERATIONS = 260_000


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS)
    return "$".join(
        [
            PASSWORD_ALGORITHM,
            str(PASSWORD_ITERATIONS),
            base64.b64encode(salt).decode("ascii"),
            base64.b64encode(digest).decode("ascii"),
        ]
    )


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations, salt_b64, digest_b64 = encoded.split("$", 3)
        if algorithm != PASSWORD_ALGORITHM:
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass
class AuthContext:
    user: dict[str, Any] | None = None
    session: dict[str, Any] | None = None
    project: dict[str, Any] | None = None
    projects: list[dict[str, Any]] = field(default_factory=list)
    csrf: str | None = None

    @property
    def authenticated(self) -> bool:
        return self.user is not None

    @property
    def role(self) -> str:
        return self.user["role"] if self.user else ""

    def can(self, action: str) -> bool:
        return bool(self.user) and role_can(self.role, action)


def create_session(
    connection: sqlite3.Connection,
    user_id: int,
    project_id: int | None,
    days: int,
) -> tuple[str, str]:
    token = secrets.token_urlsafe(36)
    csrf = secrets.token_urlsafe(32)
    now = utcnow()
    connection.execute(
        """
        INSERT INTO sessions (token_hash, user_id, csrf_token, current_project_id, created_at, expires_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            token_digest(token),
            user_id,
            csrf,
            project_id,
            iso(now),
            iso(now + timedelta(days=days)),
        ),
    )
    return token, csrf


def session_from_cookie(
    connection: sqlite3.Connection,
    cookie_value: str | None,
    *,
    include_projects: bool = True,
) -> AuthContext:
    empty = AuthContext()
    if not cookie_value:
        return empty
    row = connection.execute(
        """
        SELECT s.token_hash, s.csrf_token, s.current_project_id, s.expires_at,
               u.id AS user_id, u.username, u.email, u.display_name, u.role, u.title,
               u.bio, u.avatar_color, u.avatar_path, u.is_active, u.created_at AS user_created_at
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.token_hash = ?
        """,
        (token_digest(cookie_value),),
    ).fetchone()
    if row is None:
        return empty
    expires = parse_iso(row["expires_at"])
    if expires is None or expires <= utcnow() or not row["is_active"]:
        connection.execute("DELETE FROM sessions WHERE token_hash = ?", (row["token_hash"],))
        connection.commit()
        return empty

    user = {
        "id": row["user_id"],
        "username": row["username"],
        "email": row["email"],
        "display_name": row["display_name"],
        "role": row["role"],
        "title": row["title"],
        "bio": row["bio"],
        "avatar_color": row["avatar_color"],
        "avatar_path": row["avatar_path"],
        "is_active": row["is_active"],
    }
    session = {
        "token_hash": row["token_hash"],
        "csrf_token": row["csrf_token"],
        "current_project_id": row["current_project_id"],
    }
    context = AuthContext(user=user, session=session, csrf=row["csrf_token"])
    if not include_projects:
        return context

    project_rows = connection.execute(
        "SELECT * FROM projects WHERE archived = 0 ORDER BY created_at ASC, id ASC"
    ).fetchall()
    context.projects = [dict(item) for item in project_rows]
    selected = next((p for p in context.projects if p["id"] == row["current_project_id"]), None)
    context.project = selected or (context.projects[0] if context.projects else None)
    if context.project and context.project["id"] != row["current_project_id"]:
        connection.execute(
            "UPDATE sessions SET current_project_id = ? WHERE token_hash = ?",
            (context.project["id"], row["token_hash"]),
        )
        connection.commit()
    return context


def assert_csrf(request: Request, supplied: str | None) -> None:
    auth: AuthContext | None = getattr(request.state, "auth", None)
    if not auth or not auth.csrf or not supplied:
        raise HTTPException(status_code=403, detail="安全校验失败，请刷新页面后重试。")
    if not hmac.compare_digest(str(supplied), str(auth.csrf)):
        raise HTTPException(status_code=403, detail="安全校验失败，请刷新页面后重试。")


class LoginThrottle:
    """Small in-process guard against brute-force login attempts."""

    def __init__(self, max_attempts: int = 8, window_seconds: int = 300) -> None:
        self.max_attempts = max_attempts
        self.window = timedelta(seconds=window_seconds)
        self._attempts: dict[str, list] = {}

    def _key(self, request: Request, username: str) -> str:
        host = request.client.host if request.client else "unknown"
        return f"{host}:{username.strip().lower()}"

    def is_blocked(self, request: Request, username: str) -> bool:
        now = utcnow()
        key = self._key(request, username)
        attempts = [stamp for stamp in self._attempts.get(key, []) if now - stamp < self.window]
        self._attempts[key] = attempts
        return len(attempts) >= self.max_attempts

    def fail(self, request: Request, username: str) -> None:
        key = self._key(request, username)
        self._attempts.setdefault(key, []).append(utcnow())

    def reset(self, request: Request, username: str) -> None:
        self._attempts.pop(self._key(request, username), None)


login_throttle = LoginThrottle()
