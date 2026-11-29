"""SQLite access layer and schema for RenFlow."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from .config import Settings

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('super_admin', 'producer', 'artist', 'writer', 'programmer', 'audio')),
    title TEXT NOT NULL DEFAULT '',
    bio TEXT NOT NULL DEFAULT '',
    avatar_color TEXT NOT NULL DEFAULT '#2557E0',
    avatar_path TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    last_login_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    english_name TEXT NOT NULL DEFAULT '',
    tagline TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL DEFAULT '概念',
    target_date TEXT,
    accent_color TEXT NOT NULL DEFAULT '#2557E0',
    cover_path TEXT,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    archived INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    csrf_token TEXT NOT NULL,
    current_project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '待审核',
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    workflow_node_id INTEGER REFERENCES workflow_nodes(id) ON DELETE SET NULL,
    is_deleted INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resource_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    version TEXT NOT NULL,
    changelog TEXT NOT NULL DEFAULT '',
    file_path TEXT NOT NULL,
    file_name TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    file_size INTEGER NOT NULL DEFAULT 0,
    uploaded_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    UNIQUE (resource_id, version)
);

CREATE TABLE IF NOT EXISTS builds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    version TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    build_path TEXT NOT NULL,
    entry_path TEXT NOT NULL DEFAULT 'index.html',
    status TEXT NOT NULL DEFAULT '测试中',
    file_name TEXT NOT NULL,
    file_size INTEGER NOT NULL DEFAULT 0,
    uploaded_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    play_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (project_id, version)
);

CREATE TABLE IF NOT EXISTS ratings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    target_type TEXT NOT NULL,
    target_id INTEGER NOT NULL,
    score INTEGER NOT NULL CHECK (score BETWEEN 1 AND 5),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (user_id, target_type, target_id)
);

CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    target_type TEXT NOT NULL,
    target_id INTEGER NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workflow_nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    parent_id INTEGER REFERENCES workflow_nodes(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('done', 'active', 'planned', 'blocked')),
    progress INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
    weight REAL NOT NULL DEFAULT 1,
    owner_role TEXT NOT NULL DEFAULT '制作人',
    due_date TEXT,
    color TEXT NOT NULL DEFAULT '#2E8B57',
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS activities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    message TEXT NOT NULL,
    target_type TEXT,
    target_id INTEGER,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_resources_project ON resources(project_id, is_deleted);
CREATE INDEX IF NOT EXISTS idx_versions_resource ON resource_versions(resource_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_builds_project ON builds(project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_comments_target ON comments(target_type, target_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_ratings_target ON ratings(target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_nodes_project ON workflow_nodes(project_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_activities_project ON activities(project_id, created_at DESC);
"""


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(dt: datetime | None = None) -> str:
    value = dt or utcnow()
    return value.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def ago(**kwargs: float) -> str:
    return iso(utcnow() - timedelta(**kwargs))


def connect(settings: Settings) -> sqlite3.Connection:
    settings.ensure_directories()
    connection = sqlite3.connect(
        settings.database_path,
        timeout=30,
        check_same_thread=False,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


@contextmanager
def db(settings: Settings) -> Iterator[sqlite3.Connection]:
    connection = connect(settings)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _migrate_roles(connection: sqlite3.Connection) -> None:
    """Upgrade older installations whose users table only allowed four roles."""

    row = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'users'"
    ).fetchone()
    schema_sql = (row[0] if row else "") or ""
    if (
        "'producer'" in schema_sql
        and "'creator'" not in schema_sql
        and "'sound_design'" not in schema_sql
    ):
        return
    if "'sound_design'" in schema_sql:
        connection.execute("UPDATE users SET role = 'audio' WHERE role = 'sound_design'")
        connection.execute(
            "UPDATE workflow_nodes SET owner_role = '音频' WHERE owner_role = '音效设计'"
        )
    connection.execute("PRAGMA foreign_keys = OFF")
    connection.executescript(
        """
        CREATE TABLE users_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            display_name TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN (
                'super_admin', 'producer', 'artist', 'writer',
                'programmer', 'audio'
            )),
            title TEXT NOT NULL DEFAULT '',
            bio TEXT NOT NULL DEFAULT '',
            avatar_color TEXT NOT NULL DEFAULT '#2557E0',
            avatar_path TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            last_login_at TEXT,
            created_at TEXT NOT NULL
        );
        INSERT INTO users_new (
            id, username, email, password_hash, display_name, role, title, bio,
            avatar_color, is_active, last_login_at, created_at
        )
        SELECT
            id, username, email, password_hash, display_name,
            CASE WHEN role = 'creator' THEN 'producer' ELSE role END,
            title, bio, avatar_color, is_active, last_login_at, created_at
        FROM users;
        DROP TABLE users;
        ALTER TABLE users_new RENAME TO users;
        """
    )
    connection.execute("PRAGMA foreign_keys = ON")


def _ensure_user_columns(connection: sqlite3.Connection) -> None:
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(users)").fetchall()}
    if "avatar_path" not in columns:
        connection.execute("ALTER TABLE users ADD COLUMN avatar_path TEXT")


def _ensure_resource_columns(connection: sqlite3.Connection) -> None:
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(resources)").fetchall()}
    if "workflow_node_id" not in columns:
        connection.execute(
            "ALTER TABLE resources ADD COLUMN workflow_node_id INTEGER "
            "REFERENCES workflow_nodes(id) ON DELETE SET NULL"
        )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_resources_workflow_node ON resources(workflow_node_id)"
    )


def _migrate_workflow_roles(connection: sqlite3.Connection) -> None:
    connection.execute("UPDATE workflow_nodes SET owner_role = '制作人' WHERE owner_role IN ('发行', '主创')")
    connection.execute(
        "UPDATE workflow_nodes SET owner_role = '制作人' "
        "WHERE title IN ('预制作', '项目初始化', '设定文档', '资源清单', "
        "'测试与发布', '分支测试', '回归测试', '发布包') "
        "AND owner_role IN ('主创', '发行')"
    )
    connection.execute(
        "UPDATE workflow_nodes SET owner_role = '文案' "
        "WHERE title IN ('脚本', '章节脚本', '分支结构', '文本校对') AND owner_role = '主创'"
    )
    connection.execute(
        "UPDATE workflow_nodes SET owner_role = '音频' "
        "WHERE title IN ('音频', 'BGM', '配音') AND owner_role = '主创'"
    )
    connection.execute(
        "UPDATE workflow_nodes SET owner_role = '音频' WHERE owner_role = '音效设计'"
    )
    connection.execute(
        "UPDATE workflow_nodes SET description = REPLACE(description, 'v1.0', 'v1.1') "
        "WHERE description LIKE '%标准模板 v1.0%'"
    )
    connection.execute(
        "UPDATE workflow_nodes SET description = REPLACE(description, '叶子任务', '子任务') "
        "WHERE description LIKE '%叶子任务%'"
    )
    connection.execute(
        "UPDATE workflow_nodes SET description = REPLACE(description, '按子任务权重汇总进度', '按子任务归档现有资产') "
        "WHERE description LIKE '%按子任务权重汇总进度%'"
    )


def init_db(settings: Settings) -> None:
    settings.ensure_directories()
    with db(settings) as connection:
        connection.executescript(SCHEMA)
        _migrate_roles(connection)
        _ensure_user_columns(connection)
        _ensure_resource_columns(connection)
        _migrate_workflow_roles(connection)


def row_to_dict(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    return {key: row[key] for key in row.keys()}


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict]:
    return [row_to_dict(row) for row in rows if row is not None]  # type: ignore[misc]


def scalar(connection: sqlite3.Connection, sql: str, params: tuple = ()) -> object:
    row = connection.execute(sql, params).fetchone()
    return row[0] if row else None
