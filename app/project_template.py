"""Reusable Ren'Py production workflow templates."""

from __future__ import annotations

import sqlite3

from .database import iso

TEMPLATE_VERSION = "1.1"
DEFAULT_TEMPLATE_KEY = "renpy_standard"
TEMPLATE_NAME = "Ren'Py 标准制作模板"

# Colors are intentionally restrained so the tree reads as a measurement
# instrument rather than a decorative illustration.
TEMPLATE_TREE: list[dict] = [
    {
        "title": "预制作",
        "color": "#2557E0",
        "owner": "制作人",
        "description": "范围、设定与资源清单。",
        "tasks": [
            ("项目初始化", "建立工程目录、版本规则与协作基线。", 1.0, "制作人"),
            ("设定文档", "角色、世界观与视觉规范。", 1.2, "制作人"),
            ("资源清单", "列出脚本、立绘、背景、音频与 UI 交付项。", 1.0, "制作人"),
        ],
    },
    {
        "title": "脚本",
        "color": "#0F8B8D",
        "owner": "文案",
        "description": "章节文本、分支结构与校对。",
        "tasks": [
            ("章节脚本", "完成当前章节的脚本正文。", 1.4, "文案"),
            ("分支结构", "定义选项、条件变量与回收点。", 1.2, "文案"),
            ("文本校对", "统一术语、标点与角色语气。", 0.8, "文案"),
        ],
    },
    {
        "title": "视觉资产",
        "color": "#2E8B57",
        "owner": "美术",
        "description": "角色、场景与界面资产。",
        "tasks": [
            ("角色立绘", "基础立绘与图层规范。", 1.4, "美术"),
            ("表情差分", "按脚本需求补齐表情与姿态。", 1.0, "美术"),
            ("背景与 UI", "场景背景、主界面与对话框组件。", 1.2, "美术"),
        ],
    },
    {
        "title": "音频",
        "color": "#B8860B",
        "owner": "音频",
        "description": "音乐、音效与语音资源。",
        "tasks": [
            ("BGM", "主题音乐与场景循环曲目。", 1.0, "音频"),
            ("音效", "交互、环境与转场音效。", 0.8, "音频"),
            ("配音", "角色语音与后期响度处理。", 1.2, "音频"),
        ],
    },
    {
        "title": "工程与构建",
        "color": "#5B6470",
        "owner": "程序",
        "description": "Ren'Py 工程、存档与 Web 构建。",
        "tasks": [
            ("Ren'Py 工程", "脚本接入、资源目录与构建配置。", 1.2, "程序"),
            ("存档与设置", "多存档位、设置项与平台适配。", 1.0, "程序"),
            ("Web 构建", "导出 Web 版本并验证浏览器运行。", 1.4, "程序"),
        ],
    },
    {
        "title": "测试与发布",
        "color": "#B34A3C",
        "owner": "制作人",
        "description": "测试、冻结与发布交付。",
        "tasks": [
            ("分支测试", "覆盖主要分支与存档恢复。", 1.2, "制作人"),
            ("回归测试", "验证修复项与既有功能。", 1.0, "制作人"),
            ("发布包", "冻结版本、生成发布说明与交付包。", 1.0, "制作人"),
        ],
    },
]


def create_project_from_template(
    connection: sqlite3.Connection,
    *,
    name: str,
    slug: str,
    english_name: str = "",
    description: str = "",
    stage: str = "概念",
    target_date: str | None = None,
    accent_color: str = "#2557E0",
    created_by: int | None = None,
) -> int:
    now = iso()
    cursor = connection.execute(
        """
        INSERT INTO projects (slug, name, english_name, tagline, description, stage, target_date,
            accent_color, created_by, created_at, updated_at)
        VALUES (?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            slug,
            name,
            english_name,
            description,
            stage,
            target_date,
            accent_color,
            created_by,
            now,
            now,
        ),
    )
    project_id = int(cursor.lastrowid)
    cursor = connection.execute(
        """
        INSERT INTO workflow_nodes
        (project_id, parent_id, title, description, status, progress, weight, owner_role,
         due_date, color, sort_order, created_at, updated_at)
        VALUES (?, NULL, ?, ?, 'active', 0, 1, '制作人', NULL, '#111A16', 1, ?, ?)
        """,
        (project_id, f"{name} · 制作管线", f"标准模板 v{TEMPLATE_VERSION}；按子任务归档现有资产。", now, now),
    )
    root_id = int(cursor.lastrowid)
    sort_order = 2
    for branch in TEMPLATE_TREE:
        cursor = connection.execute(
            """
            INSERT INTO workflow_nodes
            (project_id, parent_id, title, description, status, progress, weight, owner_role,
             due_date, color, sort_order, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'planned', 0, ?, ?, NULL, ?, ?, ?, ?)
            """,
            (
                project_id,
                root_id,
                branch["title"],
                branch["description"],
                max(0.6, len(branch["tasks"]) * 0.4),
                branch["owner"],
                branch["color"],
                sort_order,
                now,
                now,
            ),
        )
        branch_id = int(cursor.lastrowid)
        sort_order += 1
        for index, (task_title, task_description, weight, task_owner) in enumerate(branch["tasks"]):
            connection.execute(
                """
                INSERT INTO workflow_nodes
                (project_id, parent_id, title, description, status, progress, weight, owner_role,
                 due_date, color, sort_order, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'planned', 0, ?, ?, NULL, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    branch_id,
                    task_title,
                    task_description,
                    weight,
                    task_owner,
                    branch["color"],
                    sort_order + index,
                    now,
                    now,
                ),
            )
        sort_order += len(branch["tasks"]) + 2
    return project_id


def template_label() -> str:
    return f"{TEMPLATE_NAME} · v{TEMPLATE_VERSION}"
