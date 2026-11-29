"""First-run workspace initialization.

RenFlow no longer ships demo accounts or story projects. The only project
created automatically is the 演示项目, a blank implementation of the
standard Ren'Py production template. The first visitor creates the super
administrator account through /setup.
"""

from __future__ import annotations

import sqlite3

from .config import Settings
from .database import db
from .project_template import create_project_from_template


def ensure_default_project(settings: Settings) -> bool:
    with db(settings) as connection:
        existing = connection.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        if existing:
            return False
        create_project_from_template(
            connection,
            name="演示项目",
            slug="demo",
            english_name="DEMO PROJECT",
            description="默认演示项目。使用 Ren'Py 标准制作模板，可在设置中更新项目资料。",
            stage="制作",
            accent_color="#2557E0",
            created_by=None,
        )
        connection.commit()
    return True


def attach_default_project(connection: sqlite3.Connection, admin_id: int) -> None:
    """Claim unowned default project/build records during first-run setup."""

    connection.execute(
        "UPDATE projects SET created_by = ? WHERE created_by IS NULL", (admin_id,)
    )
    connection.execute(
        "UPDATE builds SET uploaded_by = ? WHERE uploaded_by IS NULL", (admin_id,)
    )
