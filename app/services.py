"""Shared domain queries, constants and presentation helpers."""

from __future__ import annotations

import os
import re
import sqlite3
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .config import Settings
from .database import iso, row_to_dict, rows_to_dicts, utcnow

CATEGORIES: list[dict[str, str]] = [
    {"name": "立绘", "color": "#F26B3A", "icon": "user"},
    {"name": "背景", "color": "#2E8B57", "icon": "image"},
    {"name": "CG", "color": "#C25E8A", "icon": "spark"},
    {"name": "剧本", "color": "#2557E0", "icon": "script"},
    {"name": "音频", "color": "#7C5CE0", "icon": "music"},
    {"name": "音效", "color": "#B8860B", "icon": "music"},
    {"name": "UI", "color": "#0F8B8D", "icon": "layout"},
    {"name": "工程", "color": "#5B6470", "icon": "sliders"},
    {"name": "其他", "color": "#7A7F78", "icon": "file"},
]
CATEGORY_NAMES = [item["name"] for item in CATEGORIES]
CATEGORY_MAP = {item["name"]: item for item in CATEGORIES}

RESOURCE_STATUSES = ["待审核", "已通过", "需修改", "已归档"]
BUILD_STATUSES = ["测试中", "稳定版", "已归档"]
TASK_STATUSES = {
    "done": {"label": "已完成", "color": "#2E8B57"},
    "active": {"label": "进行中", "color": "#F26B3A"},
    "planned": {"label": "待开始", "color": "#A8A69D"},
    "blocked": {"label": "受阻", "color": "#C44536"},
}
STAGES = ["概念", "剧本", "制作", "打磨", "发布"]
OWNER_ROLES = ["制作人", "美术", "文案", "程序", "音频"]
DATE_FORMAT = "%Y-%m-%d"
TZ = UTC
try:
    DISPLAY_TZ = ZoneInfo(os.getenv("RENFLOW_TIMEZONE", "Asia/Shanghai"))
except ZoneInfoNotFoundError:  # pragma: no cover - image without tzdata
    DISPLAY_TZ = UTC


def format_uptime(seconds: float) -> str:
    total = max(0, int(seconds))
    days, remainder = divmod(total, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, secs = divmod(remainder, 60)
    if days:
        return f"{days}d {hours:02d}h {minutes:02d}m"
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def log_activity(
    connection: sqlite3.Connection,
    project_id: int,
    actor_id: int | None,
    action: str,
    message: str,
    target_type: str | None = None,
    target_id: int | None = None,
) -> None:
    connection.execute(
        """
        INSERT INTO activities (project_id, actor_id, action, message, target_type, target_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (project_id, actor_id, action, message, target_type, target_id, iso()),
    )


def safe_filename(filename: str) -> str:
    name = filename.replace("\\", "/").split("/")[-1].strip()
    name = re.sub(r"[\x00-\x1f<>:\"|?*]+", "_", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    return (name or "file")[:180]


def clean_text(value: str | None, *, max_length: int = 2000, fallback: str = "") -> str:
    text = (value or "").strip()
    if len(text) > max_length:
        text = text[:max_length].rstrip()
    return text or fallback


def valid_date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return datetime.strptime(value.strip(), DATE_FORMAT).strftime(DATE_FORMAT)
    except ValueError:
        return None


def parse_iso_value(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def relative_time(value: str | None) -> str:
    dt = parse_iso_value(value)
    if not dt:
        return "—"
    now = utcnow()
    seconds = max(0, int((now - dt).total_seconds()))
    if seconds < 60:
        return "刚刚"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} 分钟前"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} 小时前"
    days = hours // 24
    if days == 1:
        return "昨天"
    if days < 30:
        return f"{days} 天前"
    return dt.astimezone(DISPLAY_TZ).strftime("%Y.%m.%d")


def date_label(value: str | None) -> str:
    dt = parse_iso_value(value)
    if dt:
        return dt.astimezone(DISPLAY_TZ).strftime("%Y.%m.%d")
    if value:
        try:
            return datetime.strptime(value, DATE_FORMAT).strftime("%Y.%m.%d")
        except ValueError:
            return value
    return "未设定"


def format_bytes(size: int | None) -> str:
    amount = float(size or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if amount < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(amount)} {unit}"
            return f"{amount:.1f} {unit}"
        amount /= 1024
    return f"{amount:.1f} GB"


def initials(name: str) -> str:
    cleaned = (name or "?").strip()
    if not cleaned:
        return "?"
    if re.search(r"[\u4e00-\u9fff]", cleaned):
        return cleaned[-2:] if len(cleaned) > 2 else cleaned
    parts = cleaned.split()
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return cleaned[:2].upper()


RESOURCE_SELECT = """
    SELECT r.*,
           u.display_name AS creator_name,
           u.avatar_color AS creator_color,
           u.role AS creator_role,
           u.id AS creator_id,
           u.avatar_path AS creator_avatar_path,
           (SELECT COUNT(*) FROM resource_versions rv WHERE rv.resource_id = r.id) AS version_count,
           (SELECT rv.version FROM resource_versions rv WHERE rv.resource_id = r.id
             ORDER BY rv.created_at DESC, rv.id DESC LIMIT 1) AS latest_version,
           (SELECT rv.id FROM resource_versions rv WHERE rv.resource_id = r.id
             ORDER BY rv.created_at DESC, rv.id DESC LIMIT 1) AS latest_version_id,
           (SELECT rv.file_path FROM resource_versions rv WHERE rv.resource_id = r.id
             ORDER BY rv.created_at DESC, rv.id DESC LIMIT 1) AS latest_file_path,
           (SELECT rv.mime_type FROM resource_versions rv WHERE rv.resource_id = r.id
             ORDER BY rv.created_at DESC, rv.id DESC LIMIT 1) AS latest_mime,
           (SELECT rv.file_name FROM resource_versions rv WHERE rv.resource_id = r.id
             ORDER BY rv.created_at DESC, rv.id DESC LIMIT 1) AS latest_file_name,
           wn.title AS workflow_task_title,
           ROUND(COALESCE((SELECT AVG(score) FROM ratings ra
             WHERE ra.target_type = 'resource' AND ra.target_id = r.id), 0), 1) AS avg_rating,
           (SELECT COUNT(*) FROM ratings ra WHERE ra.target_type = 'resource' AND ra.target_id = r.id) AS rating_count,
           (SELECT COUNT(*) FROM comments c WHERE c.target_type = 'resource' AND c.target_id = r.id) AS comment_count
    FROM resources r
    LEFT JOIN users u ON u.id = r.created_by
    LEFT JOIN workflow_nodes wn ON wn.id = r.workflow_node_id
"""


def get_resources(
    connection: sqlite3.Connection,
    project_id: int,
    *,
    query: str = "",
    category: str = "",
    status: str = "",
    sort: str = "updated",
    limit: int | None = None,
) -> list[dict[str, Any]]:
    clauses = ["r.project_id = ?", "r.is_deleted = 0"]
    params: list[Any] = [project_id]
    if query:
        clauses.append("(r.title LIKE ? OR r.description LIKE ?)")
        like = f"%{query}%"
        params.extend([like, like])
    if category and category in CATEGORY_NAMES:
        clauses.append("r.category = ?")
        params.append(category)
    if status and status in RESOURCE_STATUSES:
        clauses.append("r.status = ?")
        params.append(status)
    order = {
        "updated": "r.updated_at DESC",
        "created": "r.created_at DESC",
        "rating": "avg_rating DESC, rating_count DESC",
        "title": "r.title COLLATE NOCASE ASC",
    }.get(sort, "r.updated_at DESC")
    sql = f"{RESOURCE_SELECT} WHERE {' AND '.join(clauses)} ORDER BY {order}"
    if limit:
        sql += " LIMIT ?"
        params.append(limit)
    return rows_to_dicts(connection.execute(sql, tuple(params)).fetchall())


def get_resource(connection: sqlite3.Connection, resource_id: int, project_id: int) -> dict[str, Any] | None:
    row = connection.execute(
        f"{RESOURCE_SELECT} WHERE r.id = ? AND r.project_id = ? AND r.is_deleted = 0",
        (resource_id, project_id),
    ).fetchone()
    return row_to_dict(row)


def get_versions(connection: sqlite3.Connection, resource_id: int) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT rv.*, u.display_name AS uploader_name, u.avatar_color AS uploader_color,
               u.role AS uploader_role, u.id AS uploader_id, u.avatar_path AS uploader_avatar_path
        FROM resource_versions rv
        LEFT JOIN users u ON u.id = rv.uploaded_by
        WHERE rv.resource_id = ?
        ORDER BY rv.created_at DESC, rv.id DESC
        """,
        (resource_id,),
    ).fetchall()
    return rows_to_dicts(rows)


def get_ratings(
    connection: sqlite3.Connection, target_type: str, target_id: int
) -> dict[str, Any]:
    row = connection.execute(
        """
        SELECT ROUND(COALESCE(AVG(score), 0), 1) AS average, COUNT(*) AS count
        FROM ratings WHERE target_type = ? AND target_id = ?
        """,
        (target_type, target_id),
    ).fetchone()
    distribution = {star: 0 for star in range(1, 6)}
    rows = connection.execute(
        """
        SELECT score, COUNT(*) AS total FROM ratings
        WHERE target_type = ? AND target_id = ? GROUP BY score
        """,
        (target_type, target_id),
    ).fetchall()
    for item in rows:
        distribution[int(item["score"])] = int(item["total"])
    return {
        "average": float(row["average"] or 0),
        "count": int(row["count"] or 0),
        "distribution": distribution,
    }


def get_my_rating(
    connection: sqlite3.Connection, user_id: int, target_type: str, target_id: int
) -> int | None:
    row = connection.execute(
        "SELECT score FROM ratings WHERE user_id = ? AND target_type = ? AND target_id = ?",
        (user_id, target_type, target_id),
    ).fetchone()
    return int(row["score"]) if row else None


def get_comments(
    connection: sqlite3.Connection,
    target_type: str,
    target_id: int,
    *,
    limit: int = 50,
) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT c.*, u.display_name AS author_name, u.avatar_color AS author_color,
               u.role AS author_role, u.id AS author_id, u.avatar_path AS author_avatar_path
        FROM comments c
        LEFT JOIN users u ON u.id = c.user_id
        WHERE c.target_type = ? AND c.target_id = ?
        ORDER BY c.created_at DESC, c.id DESC
        LIMIT ?
        """,
        (target_type, target_id, limit),
    ).fetchall()
    return rows_to_dicts(rows)


BUILD_SELECT = """
    SELECT b.*, u.display_name AS uploader_name, u.avatar_color AS uploader_color,
           u.role AS uploader_role, u.id AS uploader_id, u.avatar_path AS uploader_avatar_path,
           (SELECT COUNT(*) FROM comments c WHERE c.target_type = 'build' AND c.target_id = b.id) AS comment_count,
           ROUND(COALESCE((SELECT AVG(score) FROM ratings ra
              WHERE ra.target_type = 'build' AND ra.target_id = b.id), 0), 1) AS avg_rating,
           (SELECT COUNT(*) FROM ratings ra WHERE ra.target_type = 'build' AND ra.target_id = b.id) AS rating_count
    FROM builds b
    LEFT JOIN users u ON u.id = b.uploaded_by
"""


def get_builds(connection: sqlite3.Connection, project_id: int) -> list[dict[str, Any]]:
    rows = connection.execute(
        f"{BUILD_SELECT} WHERE b.project_id = ? ORDER BY b.created_at DESC, b.id DESC",
        (project_id,),
    ).fetchall()
    return rows_to_dicts(rows)


def get_build(connection: sqlite3.Connection, build_id: int, project_id: int) -> dict[str, Any] | None:
    row = connection.execute(
        f"{BUILD_SELECT} WHERE b.id = ? AND b.project_id = ?",
        (build_id, project_id),
    ).fetchone()
    return row_to_dict(row)


def get_activities(
    connection: sqlite3.Connection, project_id: int, *, limit: int = 8
) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT a.*, u.display_name AS actor_name, u.avatar_color AS actor_color, u.role AS actor_role
        FROM activities a
        LEFT JOIN users u ON u.id = a.actor_id
        WHERE a.project_id = ?
        ORDER BY a.created_at DESC, a.id DESC
        LIMIT ?
        """,
        (project_id, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def project_metrics(connection: sqlite3.Connection, project_id: int) -> dict[str, Any]:
    resource_count = connection.execute(
        "SELECT COUNT(*) FROM resources WHERE project_id = ? AND is_deleted = 0", (project_id,)
    ).fetchone()[0]
    version_count = connection.execute(
        """
        SELECT COUNT(*) FROM resource_versions rv
        JOIN resources r ON r.id = rv.resource_id
        WHERE r.project_id = ? AND r.is_deleted = 0
        """,
        (project_id,),
    ).fetchone()[0]
    build_count = connection.execute(
        "SELECT COUNT(*) FROM builds WHERE project_id = ?", (project_id,)
    ).fetchone()[0]
    play_count = connection.execute(
        "SELECT COALESCE(SUM(play_count), 0) FROM builds WHERE project_id = ?", (project_id,)
    ).fetchone()[0]
    comments = connection.execute(
        """
        SELECT COUNT(*) FROM comments c
        JOIN resources r ON c.target_type = 'resource' AND c.target_id = r.id
        WHERE r.project_id = ? AND r.is_deleted = 0
        """,
        (project_id,),
    ).fetchone()[0]
    avg = connection.execute(
        """
        SELECT COALESCE(AVG(ra.score), 0) FROM ratings ra
        JOIN resources r ON ra.target_type = 'resource' AND ra.target_id = r.id
        WHERE r.project_id = ? AND r.is_deleted = 0
        """,
        (project_id,),
    ).fetchone()[0]
    active_tasks = connection.execute(
        """
        SELECT COUNT(*) FROM workflow_nodes n
        WHERE n.project_id = ? AND n.status IN ('active','blocked')
          AND NOT EXISTS (SELECT 1 FROM workflow_nodes c WHERE c.parent_id = n.id)
        """,
        (project_id,),
    ).fetchone()[0]
    done_tasks = connection.execute(
        """
        SELECT COUNT(*) FROM workflow_nodes n
        WHERE n.project_id = ? AND n.status = 'done'
          AND NOT EXISTS (SELECT 1 FROM workflow_nodes c WHERE c.parent_id = n.id)
        """,
        (project_id,),
    ).fetchone()[0]
    return {
        "resource_count": resource_count,
        "version_count": version_count,
        "build_count": build_count,
        "play_count": play_count,
        "comments": comments,
        "avg_rating": round(float(avg or 0), 1),
        "active_tasks": active_tasks,
        "done_tasks": done_tasks,
    }


def next_project_slug(connection: sqlite3.Connection, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not base or not re.search(r"[a-z]", base):
        base = "project"
    slug = base
    index = 2
    while connection.execute("SELECT 1 FROM projects WHERE slug = ?", (slug,)).fetchone():
        slug = f"{base}-{index}"
        index += 1
    return slug


def ensure_project_storage(settings: Settings) -> None:
    settings.ensure_directories()
