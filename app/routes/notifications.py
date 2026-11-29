"""JSON endpoint for the topbar activity popover."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ..database import db
from ..services import get_activities
from ..web import require_project

router = APIRouter()


@router.get("/api/notifications")
def notifications(request: Request):
    _, project = require_project(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        activities = get_activities(connection, project["id"], limit=8)
    payload = []
    for item in activities:
        href = ""
        if item["target_type"] == "resource" and item["target_id"]:
            href = f"/resources/{item['target_id']}"
        elif item["target_type"] == "build" and item["target_id"]:
            href = f"/builds/{item['target_id']}"
        elif item["target_type"] in {"workflow", "project"}:
            href = "/workflow"
        payload.append(
            {
                "id": item["id"],
                "actor_name": item["actor_name"] or "系统",
                "actor_color": item["actor_color"] or "#7A7F78",
                "action": item["action"],
                "message": item["message"],
                "created_at": item["created_at"],
                "href": href,
            }
        )
    return JSONResponse({"activities": payload})
