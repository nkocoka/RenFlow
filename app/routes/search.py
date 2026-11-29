"""Project-scoped search."""

from __future__ import annotations

from fastapi import APIRouter, Request

from ..database import db
from ..services import get_builds, get_resources
from ..tree import load_nodes
from ..web import render, require_project

router = APIRouter()


@router.get("/search")
def search(request: Request, q: str = ""):
    _, project = require_project(request)
    query = q.strip()[:80]
    resources = []
    builds = []
    tasks = []
    if query:
        settings = request.app.state.settings
        with db(settings) as connection:
            resources = get_resources(connection, project["id"], query=query, sort="updated")
            builds = [
                item
                for item in get_builds(connection, project["id"])
                if query.lower() in f"{item['name']} {item['version']} {item['notes']}".lower()
            ]
            tasks = [
                item
                for item in load_nodes(connection, project["id"])
                if query.lower() in f"{item['title']} {item['description']} {item['owner_role']}".lower()
            ]
    total = len(resources) + len(builds) + len(tasks)
    return render(
        request,
        "search.html",
        active_nav="",
        page_title=f"搜索 · {query or 'RenFlow'}",
        q=query,
        resources=resources,
        builds=builds,
        tasks=tasks,
        total=total,
    )
