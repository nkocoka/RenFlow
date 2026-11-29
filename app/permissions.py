"""Role definitions, content scopes and capability checks."""

from __future__ import annotations

from fastapi import HTTPException

ROLE_META: dict[str, dict[str, str]] = {
    "super_admin": {
        "label": "超级管理员",
        "short": "超管",
        "color": "#D9A33A",
        "blurb": "系统管理、账户与全局设置。",
    },
    "producer": {
        "label": "制作人",
        "short": "制作",
        "color": "#C25E8A",
        "blurb": "制作管理，负责流程、内容与发布协调。",
    },
    "artist": {
        "label": "美术",
        "short": "美术",
        "color": "#2E8B57",
        "blurb": "角色、场景、CG 与界面资产。",
    },
    "writer": {
        "label": "文案",
        "short": "文案",
        "color": "#2557E0",
        "blurb": "剧本、分支与文本校对。",
    },
    "programmer": {
        "label": "程序",
        "short": "程序",
        "color": "#0F8B8D",
        "blurb": "Ren'Py 工程、Web 构建与运行验证。",
    },
    "audio": {
        "label": "音频",
        "short": "音频",
        "color": "#7C5CE0",
        "blurb": "BGM、配音与音频后期。",
    },
}

PERMISSION_LABELS: dict[str, str] = {
    "view": "浏览项目",
    "rate": "星级评价",
    "comment": "发表评论",
    "upload_resource": "上传资源 / 版本",
    "manage_resource": "管理资源",
    "upload_build": "上传 Web 构建",
    "manage_build": "管理构建",
    "manage_workflow": "编排工作流",
    "manage_branches": "管理主分支",
    "update_workflow": "更新本人子任务",
    "manage_users": "账户管理",
    "manage_project": "项目设置",
    "manage_project_background": "自定义项目背景",
    "manage_branding": "编辑品牌名称与图标",
}

ROLE_GRANTS: dict[str, set[str]] = {
    "super_admin": set(PERMISSION_LABELS.keys()),
    "producer": {
        "view",
        "rate",
        "comment",
        "upload_resource",
        "manage_resource",
        "manage_workflow",
        "manage_branches",
        "manage_project_background",
        "update_workflow",
    },
    "artist": {"view", "rate", "comment", "upload_resource", "update_workflow"},
    "writer": {"view", "rate", "comment", "upload_resource", "update_workflow"},
    "programmer": {
        "view",
        "rate",
        "comment",
        "upload_resource",
        "upload_build",
        "manage_build",
        "update_workflow",
    },
    "audio": {"view", "rate", "comment", "upload_resource", "update_workflow"},
}

ROLE_ORDER = ["super_admin", "producer", "artist", "writer", "programmer", "audio"]

# Workflow ownership uses human-readable labels (stored in workflow_nodes.owner_role).
ROLE_OWNER_LABEL: dict[str, str] = {
    "super_admin": "制作人",
    "producer": "制作人",
    "artist": "美术",
    "writer": "文案",
    "programmer": "程序",
    "audio": "音频",
}

# Content roles may only file assets into their own category folders.
ROLE_CATEGORIES: dict[str, set[str]] = {
    "super_admin": {"立绘", "背景", "CG", "剧本", "音频", "音效", "UI", "工程", "其他"},
    "producer": {"立绘", "背景", "CG", "剧本", "音频", "音效", "UI", "工程", "其他"},
    "artist": {"立绘", "背景", "CG", "UI"},
    "writer": {"剧本"},
    "programmer": {"UI", "工程"},
    "audio": {"音频", "音效"},
}

CATEGORY_ORDER = ["立绘", "背景", "CG", "剧本", "音频", "音效", "UI", "工程", "其他"]


def role_can(role: str | None, action: str) -> bool:
    if not role:
        return False
    return action in ROLE_GRANTS.get(role, set())


def require_can(role: str, action: str) -> None:
    if not role_can(role, action):
        raise HTTPException(status_code=403, detail="当前账户没有执行此操作的权限。")


def owner_label_for_role(role: str | None) -> str:
    return ROLE_OWNER_LABEL.get(role or "", "")


def allowed_category_names(role: str | None) -> list[str]:
    allowed = ROLE_CATEGORIES.get(role or "", set())
    return [name for name in CATEGORY_ORDER if name in allowed]


def can_manage_resource(role: str | None, category: str) -> bool:
    if role_can(role, "manage_resource"):
        return True
    return category == "UI" and role in {"artist", "programmer"}
