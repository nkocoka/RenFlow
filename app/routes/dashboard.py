"""Project dashboard."""

from __future__ import annotations

from fastapi import APIRouter, Request

from ..database import db
from ..project_template import template_label
from ..services import get_activities, get_builds, get_resources, project_metrics
from ..tree import attach_tree_assets, load_nodes, project_pulse, subtask_choices, tree_layout
from ..web import render, require_project

router = APIRouter()


@router.get("/dashboard")
def dashboard(request: Request):
    _, project = require_project(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        metrics = project_metrics(connection, project["id"])
        pulse = project_pulse(connection, project["id"])
        tree = tree_layout(load_nodes(connection, project["id"]), width=1160)
        attach_tree_assets(
                tree, pulse["branches"], pulse["asset_categories"], pulse.get("node_assets")
            )
        activities = get_activities(connection, project["id"], limit=7)
        latest_resources = get_resources(connection, project["id"], sort="updated", limit=4)
        builds = get_builds(connection, project["id"])
        workflow_tasks = subtask_choices(connection, project["id"])
        team_count = connection.execute("SELECT COUNT(*) FROM users WHERE is_active = 1").fetchone()[0]
        team_members = [
            dict(row)
            for row in connection.execute(
                "SELECT id, display_name, avatar_color, avatar_path, role FROM users WHERE is_active = 1 "
                "ORDER BY CASE role WHEN 'super_admin' THEN 0 WHEN 'producer' THEN 1 WHEN 'artist' THEN 2 WHEN 'writer' THEN 3 WHEN 'programmer' THEN 4 WHEN 'audio' THEN 5 ELSE 6 END, created_at ASC LIMIT 3"
            ).fetchall()
        ]
        comment_count = connection.execute(
            "SELECT COUNT(*) FROM comments c JOIN resources r ON c.target_type = 'resource' AND c.target_id = r.id "
            "WHERE r.project_id = ? AND r.is_deleted = 0",
            (project["id"],),
        ).fetchone()[0]
    stage_index = 0
    stages = ["概念", "剧本", "制作", "打磨", "发布"]
    if project["stage"] in stages:
        stage_index = stages.index(project["stage"])
    latest_build = builds[0] if builds else None
    next_milestone = pulse["milestones"][0] if pulse["milestones"] else None
    return render(
        request,
        "dashboard.html",
        active_nav="dashboard",
        page_title=f"{project['name']} · 看板",
        metrics=metrics,
        pulse=pulse,
        tree=tree,
        activities=activities,
        latest_resources=latest_resources,
        builds=builds[:2],
        latest_build=latest_build,
        workflow_tasks=workflow_tasks,
        team_count=team_count,
        team_members=team_members,
        comment_count=comment_count,
        stage_index=stage_index,
        next_milestone=next_milestone,
        template_label=template_label(),
    )
