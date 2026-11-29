"""RenFlow application factory."""

from __future__ import annotations

import logging
import mimetypes
from datetime import UTC, datetime
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import APP_VERSION, Settings, get_settings
from .database import db, init_db
from .routes import (
    auth,
    builds,
    dashboard,
    files,
    notifications,
    resources,
    search,
    setup,
    team,
    workflow,
)
from .routes import settings as settings_routes
from .security import SESSION_COOKIE, AuthContext, session_from_cookie
from .seed import ensure_default_project
from .web import render, setup_templates

logger = logging.getLogger("renflow")

# Windows can map .js to text/plain in the registry; strict MIME checking then
# blocks every script in the application.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("font/woff2", ".woff2")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.ensure_directories()
    init_db(settings)
    created_default = ensure_default_project(settings)
    if created_default:
        logger.info("Default demo project created in %s", settings.data_dir)

    app = FastAPI(
        title="RenFlow",
        description="A workflow-first collaboration cockpit for Ren'Py visual novel teams.",
        version=APP_VERSION,
        docs_url="/api/docs" if not settings.is_production else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.started_at = datetime.now(UTC)
    if settings.is_production and not settings.secure_cookies:
        logger.warning(
            "RENFLOW_SECURE_COOKIES is disabled in production. "
            "Enable it after HTTPS is configured."
        )
    templates = Jinja2Templates(directory=str(settings.template_dir))
    if hasattr(templates.env, "auto_reload"):
        templates.env.auto_reload = not settings.is_production
    setup_templates(templates)
    app.state.templates = templates
    app.mount("/static", StaticFiles(directory=str(settings.static_dir)), name="static")

    @app.middleware("http")
    async def load_auth(request: Request, call_next):
        path = request.url.path
        request.state.auth = AuthContext()
        if not path.startswith("/static/") and path not in {"/healthz", "/favicon.ico"}:
            token = request.cookies.get(SESSION_COOKIE)
            is_build_asset = path.startswith("/builds/") and "/assets/" in path
            include_projects = not (path.startswith("/files/") or is_build_asset)
            with db(settings) as connection:
                try:
                    request.state.auth = session_from_cookie(
                        connection, token, include_projects=include_projects
                    )
                except Exception:
                    logger.exception("Failed to load session")
                    request.state.auth = AuthContext()
        response = await call_next(request)
        return response

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        content_type = response.headers.get("content-type", "")
        is_build_asset = path.startswith("/builds/") and "/assets/" in path
        is_file = path.startswith("/files/")
        if not is_build_asset and not is_file and "text/html" in content_type:
            response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
            response.headers.setdefault("Cache-Control", "no-store")
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
                "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
                "connect-src 'self'; frame-src 'self' blob:; object-src 'none'; "
                "base-uri 'self'; form-action 'self'",
            )
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        if request.url.path.startswith("/api/"):
            return JSONResponse(
                {"ok": False, "error": exc.detail or "请求失败。"},
                status_code=exc.status_code,
            )
        if exc.status_code == 401:
            next_path = request.url.path
            if request.url.query:
                next_path += f"?{request.url.query}"
            return RedirectResponse(f"/login?next={quote(next_path)}", status_code=303)
        return render(
            request,
            "error.html",
            page_title=f"{exc.status_code} · RenFlow",
            status_code=exc.status_code,
            error_title="这里没有你要找的内容" if exc.status_code == 404 else "没有访问权限",
            error_message=str(exc.detail) if exc.detail else "请返回看板继续。",
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        if request.url.path.startswith("/api/"):
            return JSONResponse({"ok": False, "error": "提交的数据格式不正确。"}, status_code=422)
        return render(
            request,
            "error.html",
            page_title="400 · RenFlow",
            status_code=400,
            error_title="提交的数据不完整",
            error_message="请检查表单内容后重试。",
        )

    @app.exception_handler(Exception)
    async def unhandled_exception(request: Request, exc: Exception):
        logger.exception("Unhandled error: %s", exc)
        if request.url.path.startswith("/api/"):
            return JSONResponse({"ok": False, "error": "服务器开小差了，请稍后重试。"}, status_code=500)
        return render(
            request,
            "error.html",
            page_title="500 · RenFlow",
            status_code=500,
            error_title="服务器错误",
            error_message="服务器遇到了一个未预期的问题，请稍后重试。",
        )

    @app.get("/healthz")
    def healthz():
        return {"status": "ok", "app": "RenFlow", "version": APP_VERSION}

    @app.get("/favicon.ico")
    def favicon():
        return RedirectResponse("/static/img/favicon.svg", status_code=307)

    app.include_router(auth.router)
    app.include_router(setup.router)
    app.include_router(dashboard.router)
    app.include_router(resources.router)
    app.include_router(builds.router)
    app.include_router(workflow.router)
    app.include_router(team.router)
    app.include_router(settings_routes.router)
    app.include_router(search.router)
    app.include_router(notifications.router)
    app.include_router(files.router)
    return app


app = create_app()
