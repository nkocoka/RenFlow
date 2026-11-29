"""Template environment, icons and rendering helpers."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from markupsafe import Markup

from .branding import load_branding
from .config import APP_AUTHOR, APP_NAME, APP_TAGLINE, APP_VERSION
from .permissions import (
    PERMISSION_LABELS,
    ROLE_META,
    ROLE_ORDER,
    allowed_category_names,
    role_can,
)
from .security import WELCOME_COOKIE, AuthContext, assert_csrf
from .services import (
    BUILD_STATUSES,
    CATEGORIES,
    CATEGORY_MAP,
    OWNER_ROLES,
    RESOURCE_STATUSES,
    STAGES,
    TASK_STATUSES,
    date_label,
    format_bytes,
    format_uptime,
    initials,
    relative_time,
)

ICON_PATHS = {    "dashboard": '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    "layers": '<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5"/><path d="m3 16 9 5 9-5"/>',
    "play": '<circle cx="12" cy="12" r="9"/><path d="m10 8 6 4-6 4V8Z" fill="currentColor" stroke="none"/>',
    "branch": '<circle cx="6" cy="5" r="2.2"/><circle cx="18" cy="6" r="2.2"/><circle cx="6" cy="19" r="2.2"/><path d="M6 7.2v9.6M8.2 5h5.3A4.5 4.5 0 0 1 18 9.5V16"/>',
    "users": '<path d="M16 21v-1.8A4.2 4.2 0 0 0 11.8 15H5.2A4.2 4.2 0 0 0 1 19.2V21"/><circle cx="8.5" cy="7" r="4"/><path d="M22 21v-1.8a4.2 4.2 0 0 0-3.2-4.1M16 3.2a4.2 4.2 0 0 1 0 8.1"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9V10a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
    "bell": '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"/><path d="M10.3 21a2 2 0 0 0 3.4 0"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "arrow-right": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "arrow-up-right": '<path d="M7 17 17 7M7 7h10v10"/>',
    "download": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5M12 15V3"/>',
    "upload": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5M12 3v12"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "check": '<path d="m5 12 4.5 4.5L19 7"/>',
    "close": '<path d="m6 6 12 12M18 6 6 18"/>',
    "more": '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    "image": '<rect x="3" y="3" width="18" height="18" rx="2.5"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "music": '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
    "file": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M9 13h6M9 17h6"/>',
    "script": '<path d="M4 3h11l5 5v13H4Z"/><path d="M15 3v5h5M8 12h8M8 16h6"/>',
    "layout": '<rect x="3" y="3" width="18" height="18" rx="2.5"/><path d="M3 9h18M9 21V9"/>',
    "spark": '<path d="m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3Z"/><path d="m19 17 .8 2.2L22 20l-2.2.8L19 23l-.8-2.2L16 20l2.2-.8L19 17Z"/>',
    "trash": '<path d="M3 6h18M8 6V4h8v2M19 6l-1 15H6L5 6M10 11v6M14 11v6"/>',
    "refresh": '<path d="M20 11a8 8 0 0 0-14.2-4L3 10"/><path d="M3 4v6h6M4 13a8 8 0 0 0 14.2 4L21 14"/><path d="M21 20v-6h-6"/>',
    "eye": '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/><path d="m9 12 2 2 4-4"/>',
    "logout": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5M21 12H9"/>',
    "chevron-down": '<path d="m6 9 6 6 6-6"/>',
    "chevron-right": '<path d="m9 6 6 6-6 6"/>',
    "menu": '<path d="M4 6h16M4 12h16M4 18h16"/>',
    "fullscreen": '<path d="M8 3H5a2 2 0 0 0-2 2v3M16 3h3a2 2 0 0 1 2 2v3M8 21H5a2 2 0 0 1-2-2v-3M16 21h3a2 2 0 0 0 2-2v-3"/>',
    "external": '<path d="M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 11h18"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>',
    "sliders": '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
    "lock": '<rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/>',
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
    "message": '<path d="M21 15a4 4 0 0 1-4 4H8l-5 3V6a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4Z"/>',
    "star": '<path d="m12 2.6 2.9 5.9 6.5.9-4.7 4.6 1.1 6.5-5.8-3-5.8 3 1.1-6.5L2.6 9.4l6.5-.9Z"/>',
    "warning": '<path d="M10.3 3.8 2.2 18a2 2 0 0 0 1.7 3h16.2a2 2 0 0 0 1.7-3L13.7 3.8a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4M12 17h.01"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    "filter": '<path d="M3 5h18M6 12h12M10 19h4"/>',
    "grid": '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    "list": '<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.5" cy="6" r=".7" fill="currentColor"/><circle cx="3.5" cy="12" r=".7" fill="currentColor"/><circle cx="3.5" cy="18" r=".7" fill="currentColor"/>',
    "play-small": '<path d="m8 5 11 7-11 7V5Z" fill="currentColor" stroke="none"/>',
    "archive": '<rect x="3" y="4" width="18" height="5" rx="1"/><path d="M5 9v10h14V9M10 13h4"/>',
    "link": '<path d="M10 13a5 5 0 0 0 7 0l2-2a5 5 0 0 0-7-7l-1 1"/><path d="M14 11a5 5 0 0 0-7 0l-2 2a5 5 0 0 0 7 7l1-1"/>',
}


def svg_icon(name: str, size: int = 18, cls: str = "") -> Markup:
    inner = ICON_PATHS.get(name, ICON_PATHS["info"])
    return Markup(
        f'<svg class="icon {cls}" width="{size}" height="{size}" viewBox="0 0 24 24" '
        f'fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true">{inner}</svg>'
    )


NAV_LABELS = {
    "dashboard": "看板",
    "resources": "资源库",
    "builds": "构建",
    "workflow": "工作流",
    "team": "团队",
    "settings": "设置",
}


def setup_templates(templates: Any) -> None:
    env = templates.env
    env.filters["timeago"] = relative_time
    env.filters["datelabel"] = date_label
    env.filters["filesize"] = format_bytes
    env.filters["initials"] = initials
    env.globals.update(
        icon=svg_icon,
        role_meta=ROLE_META,
        role_order=ROLE_ORDER,
        permission_labels=PERMISSION_LABELS,
        categories=CATEGORIES,
        category_map=CATEGORY_MAP,
        resource_statuses=RESOURCE_STATUSES,
        build_statuses=BUILD_STATUSES,
        task_statuses=TASK_STATUSES,
        owner_roles=OWNER_ROLES,
        stages=STAGES,
        app_name=APP_NAME,
        app_version=APP_VERSION,
        app_tagline=APP_TAGLINE,
        app_author=APP_AUTHOR,
        current_year=datetime.now().year,
        role_can=role_can,
    )


def render(request: Request, template_name: str, **context: Any) -> Any:
    auth: AuthContext = getattr(request.state, "auth", AuthContext())
    templates = request.app.state.templates
    runtime = request.app.state.settings
    status_code = int(context.pop("status_code", 200))
    active_nav = context.pop("active_nav", "")
    ctx: dict[str, Any] = {
        "request": request,
        "auth": auth,
        "user": auth.user,
        "project": auth.project,
        "projects": auth.projects,
        "csrf": auth.csrf,
        "active_nav": active_nav,
        "nav_labels": NAV_LABELS,
        "breadcrumb": context.pop("breadcrumb", NAV_LABELS.get(active_nav, "")),
        "page_title": context.pop("page_title", APP_NAME),
        "app_name": APP_NAME,
        "app_version": APP_VERSION,
        "app_tagline": APP_TAGLINE,
        "app_author": APP_AUTHOR,
        "categories": CATEGORIES,
        "category_map": CATEGORY_MAP,
        "resource_statuses": RESOURCE_STATUSES,
        "build_statuses": BUILD_STATUSES,
        "task_statuses": TASK_STATUSES,
        "stages": STAGES,
        "permission_labels": PERMISSION_LABELS,
        "current_year": datetime.now().year,
        "path": request.url.path,
        "server_name": runtime.server_name,
        "max_upload_mb": runtime.max_upload_mb,
        "max_build_mb": runtime.max_build_mb,
        "upload_categories": allowed_category_names(auth.role),
    }
    started_at = getattr(request.app.state, "started_at", None)
    uptime = "—"
    if started_at is not None:
        uptime = format_uptime((datetime.now(UTC) - started_at).total_seconds())
    ctx["server_uptime"] = uptime
    onboarding = None
    welcome_active = request.cookies.get(WELCOME_COOKIE) == "1"
    if welcome_active and auth.user:
        role_meta = ROLE_META.get(auth.role, {"label": auth.role, "color": "#2557E0"})
        permissions = [
            label for action, label in PERMISSION_LABELS.items() if role_can(auth.role, action)
        ]
        features: list[str] = []
        if role_can(auth.role, "manage_branches"):
            features.append("新增与删除工作流主分支")
        if role_can(auth.role, "manage_workflow"):
            features.append("编排分支内的节点与子任务")
        elif role_can(auth.role, "update_workflow"):
            features.append("更新本人负责的子任务状态")
        if role_can(auth.role, "upload_build"):
            features.append("上传 Ren'Py Web 构建")
        if role_can(auth.role, "manage_project_background"):
            features.append("自定义项目背景")
        upload_categories = allowed_category_names(auth.role)
        if "UI" in upload_categories and auth.role in {"artist", "programmer"}:
            features.append("上传并管理 UI 资源")
        if upload_categories:
            features.append("可上传分类：" + " / ".join(upload_categories))
        onboarding = {
            "role_label": role_meta["label"],
            "permissions": permissions,
            "features": features,
        }
    ctx["onboarding"] = onboarding
    branding = load_branding(runtime)
    ctx["brand_name"] = branding["brand_name"]
    ctx["brand_tagline"] = branding["brand_tagline"]
    ctx["brand_icon"] = branding["brand_icon"]
    ctx["brand_icon_url"] = (
        f"/branding/icon?v={branding['brand_icon_version']}" if branding["brand_icon"] else ""
    )
    ctx["login_title"] = branding["login_title"]
    ctx["login_subtitle"] = branding["login_subtitle"]
    ctx["app_name"] = branding["brand_name"]
    ctx["app_tagline"] = branding["brand_tagline"]
    ctx.update(context)
    response = templates.TemplateResponse(
        request=request, name=template_name, context=ctx, status_code=status_code
    )
    if welcome_active:
        response.delete_cookie(WELCOME_COOKIE, path="/")
    return response


def require_user(request: Request) -> AuthContext:
    auth: AuthContext = getattr(request.state, "auth", AuthContext())
    if not auth.authenticated:
        raise HTTPException(status_code=401, detail="请先登录。")
    return auth


def require_project(request: Request) -> tuple[AuthContext, dict[str, Any]]:
    auth = require_user(request)
    if not auth.project:
        raise HTTPException(status_code=404, detail="当前没有可用项目。")
    return auth, auth.project


def require_permission(request: Request, action: str) -> AuthContext:
    auth = require_user(request)
    if not auth.can(action):
        raise HTTPException(status_code=403, detail="当前账户没有执行此操作的权限。")
    return auth


def require_form_csrf(request: Request, token: str | None) -> None:
    assert_csrf(request, token)


def redirect(url: str, message: str | None = None, kind: str = "success", status_code: int = 303) -> RedirectResponse:
    if message:
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}toast={quote(message)}&toast_type={quote(kind)}"
    return RedirectResponse(url=url, status_code=status_code)
