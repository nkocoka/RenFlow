#!/usr/bin/env python
"""Import a Ren'Py Web build ZIP into an existing project.

This is useful for bringing a build into the default demo workspace without
going through the browser upload form.

Usage:
    python scripts/import_build.py path/to/Your_Project-web.zip \
        --project demo --version 0.1.0 --name "Your Project Web Build"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from starlette.datastructures import UploadFile

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.database import db, init_db, iso  # noqa: E402
from app.seed import ensure_default_project  # noqa: E402
from app.uploads import extract_web_build  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Import a Ren'Py Web build ZIP")
    parser.add_argument("zip_path", type=Path)
    parser.add_argument("--project", default="demo")
    parser.add_argument("--version", default="1.0.0")
    parser.add_argument("--name", default="演示项目 Web 构建")
    parser.add_argument("--status", default="测试中", choices=["测试中", "稳定版", "已归档"])
    parser.add_argument("--notes", default="Ren'Py Web 导出构建。")
    args = parser.parse_args()

    if not args.zip_path.is_file():
        parser.error(f"file not found: {args.zip_path}")

    settings = get_settings()
    settings.ensure_directories()
    init_db(settings)
    ensure_default_project(settings)
    with db(settings) as connection:
        project = connection.execute(
            "SELECT id FROM projects WHERE slug = ?", (args.project,)
        ).fetchone()
        if project is None:
            parser.error(f"project not found: {args.project}")
        duplicate = connection.execute(
            "SELECT 1 FROM builds WHERE project_id = ? AND version = ?",
            (project["id"], args.version),
        ).fetchone()
        if duplicate:
            parser.error(f"build version already exists: {args.version}")

    with args.zip_path.open("rb") as source:
        upload = UploadFile(file=source, filename=args.zip_path.name)
        extracted = extract_web_build(upload, settings)

    try:
        with db(settings) as connection:
            cursor = connection.execute(
                """
                INSERT INTO builds (project_id, name, version, notes, build_path, entry_path,
                    status, file_name, file_size, uploaded_by, play_count, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 0, ?, ?)
                """,
                (
                    project["id"],
                    args.name,
                    args.version,
                    args.notes,
                    extracted["build_path"],
                    extracted["entry_path"],
                    args.status,
                    extracted["file_name"],
                    extracted["file_size"],
                    iso(),
                    iso(),
                ),
            )
            connection.commit()
            build_id = int(cursor.lastrowid)
    except Exception:
        from app.uploads import delete_build_directory

        delete_build_directory(settings, extracted["build_path"])
        raise

    print(f"Imported build #{build_id} ({args.version}) into {args.project}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
