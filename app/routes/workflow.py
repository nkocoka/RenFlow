"""Workflow tree page and super-admin task controls."""

from __future__ import annotations

import re
import sqlite3

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse

from ..database import db, iso
from ..permissions import owner_label_for_role
from ..security import assert_csrf
from ..services import OWNER_ROLES, TASK_STATUSES, clean_text, log_activity, valid_date
from ..tree import (
    attach_tree_assets,
    load_nodes,
    node_choices,
    project_pulse,
    tree_layout,
)
from ..web import render, require_permission, require_project

router = APIRouter()
HEX_PATTERN = re.compile(r"^#[0-9A-Fa-f]{6}$")


def csrf_header(request: Request) -> None:
    assert_csrf(request, request.headers.get("x-csrf-token"))


def _node_for_project(connection: sqlite3.Connection, node_id: int, project_id: int) -> sqlite3.Row:
    row = connection.execute(
        "SELECT * FROM workflow_nodes WHERE id = ? AND project_id = ?",
        (node_id, project_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="流程节点不存在。")
    return row


def _is_main_branch(connection: sqlite3.Connection, node: sqlite3.Row, project_id: int) -> bool:
    parent_id = node["parent_id"]
    if not parent_id:
        return False
    parent = connection.execute(
        "SELECT parent_id FROM workflow_nodes WHERE id = ? AND project_id = ?",
        (parent_id, project_id),
    ).fetchone()
    return bool(parent and parent["parent_id"] is None)


def _validated_fields(
    connection: sqlite3.Connection,
    project_id: int,
    *,
    title: str,
    status: str,
    progress: int,
    weight: float,
    owner_role: str,
    due_date: str,
    color: str,
    parent_id: str = "",
) -> dict:
    title = clean_text(title, max_length=80)
    if len(title) < 2:
        raise HTTPException(status_code=400, detail="节点名称至少需要 2 个字符。")
    if status not in TASK_STATUSES:
        raise HTTPException(status_code=400, detail="无效的任务状态。")
    progress = max(0, min(100, int(progress)))
    if status == "done":
        progress = 100
    elif progress >= 100:
        status = "done"
    weight = round(max(0.1, min(20.0, float(weight))), 2)
    if owner_role not in OWNER_ROLES:
        raise HTTPException(status_code=400, detail="无效的负责人角色。")
    parsed_due = valid_date(due_date)
    if due_date and not parsed_due:
        raise HTTPException(status_code=400, detail="截止日期格式应为 YYYY-MM-DD。")
    if color and not HEX_PATTERN.fullmatch(color):
        raise HTTPException(status_code=400, detail="节点颜色格式无效。")
    parsed_parent: int | None = None
    if parent_id:
        try:
            parsed_parent = int(parent_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="父节点无效。") from exc
        parent = connection.execute(
            "SELECT id, color FROM workflow_nodes WHERE id = ? AND project_id = ?",
            (parsed_parent, project_id),
        ).fetchone()
        if parent is None:
            raise HTTPException(status_code=400, detail="父节点不存在。")
        if not color:
            color = parent["color"]
    return {
        "title": title,
        "status": status,
        "progress": progress,
        "weight": weight,
        "owner_role": owner_role,
        "due_date": parsed_due,
        "color": color or "#2557E0",
        "parent_id": parsed_parent,
    }


@router.get("/workflow")
def workflow_page(request: Request):
    auth, project = require_project(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        nodes = load_nodes(connection, project["id"])
        tree = tree_layout(nodes, width=1240)
        pulse = project_pulse(connection, project["id"])
        attach_tree_assets(
                tree, pulse["branches"], pulse["asset_categories"], pulse.get("node_assets")
            )
        choices = node_choices(tree["roots"])
        task_rows = []
        for node in tree["nodes"]:
            if node["_is_leaf"]:
                task_rows.append(node)
        task_rows.sort(key=lambda item: (item["_x"], item["id"]))
    active_leaf_count = sum(1 for item in task_rows if item["status"] in {"active", "blocked"})
    branch_count = len(tree["branches"])
    can_manage = auth.can("manage_workflow")
    can_manage_branches = auth.can("manage_branches")
    can_update = auth.can("update_workflow")
    my_owner_role = owner_label_for_role(auth.role)
    root_id = tree["roots"][0]["id"] if tree["roots"] else None
    editor_nodes = []
    for node in tree["nodes"]:
        editor_nodes.append(
            {
                "id": node["id"],
                "parent_id": node.get("parent_id"),
                "title": node["title"],
                "description": node["description"],
                "status": node["status"],
                "progress": node["progress"],
                "progress_calc": node["progress_calc"],
                "weight": node["weight"],
                "owner_role": node["owner_role"],
                "due_date": node["due_date"] or "",
                "color": node["color"],
                "depth": node["_depth"],
                "is_leaf": node["_is_leaf"],
                "asset_count": node.get("_asset_count", 0),
                "main_branch": node["_depth"] == 1,
                "editable": (
                    False
                    if node["_depth"] == 0
                    else (
                        can_manage_branches
                        if node["_depth"] == 1
                        else can_manage
                        or (
                            can_update
                            and node["_is_leaf"]
                            and node["owner_role"] == my_owner_role
                        )
                    )
                ),
            }
        )
    return render(
        request,
        "workflow.html",
        active_nav="workflow",
        page_title=f"工作流 · {project['name']}",
        tree=tree,
        pulse=pulse,
        choices=choices,
        task_rows=task_rows,
        editor_nodes=editor_nodes,
        can_edit=can_manage,
        can_manage=can_manage,
        can_manage_branches=can_manage_branches,
        can_update=can_update,
        my_owner_role=my_owner_role,
        root_id=root_id,
        max_depth=tree["max_depth"],
        active_leaf_count=active_leaf_count,
        branch_count=branch_count,
    )


@router.post("/api/workflow/nodes")
def create_node(
    request: Request,
    title: str = Form(""),
    description: str = Form(""),
    parent_id: str = Form(""),
    status: str = Form("planned"),
    progress: int = Form(0),
    weight: float = Form(1),
    owner_role: str = Form("制作人"),
    due_date: str = Form(""),
    color: str = Form(""),
    _: None = Depends(csrf_header),
):
    auth = require_permission(request, "manage_workflow")
    auth, project = require_project(request)
    settings = request.app.state.settings
    with db(settings) as connection:
        fields = _validated_fields(
            connection,
            project["id"],
            title=title,
            status=status,
            progress=progress,
            weight=weight,
            owner_role=owner_role,
            due_date=due_date,
            color=color,
            parent_id=parent_id,
        )
        parent_id_value = fields["parent_id"]
        if parent_id_value is None:
            if not auth.can("manage_branches"):
                raise HTTPException(status_code=403, detail="只有制作人可以创建主分支。")
        else:
            parent_row = connection.execute(
                "SELECT parent_id FROM workflow_nodes WHERE id = ? AND project_id = ?",
                (parent_id_value, project["id"]),
            ).fetchone()
            if parent_row and parent_row["parent_id"] is None and not auth.can("manage_branches"):
                raise HTTPException(status_code=403, detail="只有制作人可以创建主分支。")
        sort_order = int(
            connection.execute(
                "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM workflow_nodes WHERE project_id = ?",
                (project["id"],),
            ).fetchone()[0]
        )
        cursor = connection.execute(
            """
            INSERT INTO workflow_nodes
            (project_id, parent_id, title, description, status, progress, weight, owner_role,
             due_date, color, sort_order, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project["id"],
                fields["parent_id"],
                fields["title"],
                clean_text(description, max_length=1000),
                fields["status"],
                fields["progress"],
                fields["weight"],
                fields["owner_role"],
                fields["due_date"],
                fields["color"],
                sort_order,
                iso(),
                iso(),
            ),
        )
        node_id = int(cursor.lastrowid)
        log_activity(
            connection,
            project["id"],
            auth.user["id"],
            "workflow",
            f"新增{'子任务' if fields['parent_id'] is not None else '流程节点'}「{fields['title']}」"
            f" · {TASK_STATUSES[fields['status']]['label']}",
            "workflow",
            node_id,
        )
        connection.commit()
    return JSONResponse(
        {
            "ok": True,
            "node_id": node_id,
            "message": "子任务已创建。" if fields["parent_id"] is not None else "流程节点已创建。",
            "redirect_url": "/workflow",
        }
    )


@router.post("/api/workflow/nodes/{node_id}")
def update_node(
    request: Request,
    node_id: int,
    title: str = Form(""),
    description: str = Form(""),
    status: str = Form("planned"),
    progress: int | None = Form(None),
    weight: float = Form(1),
    owner_role: str = Form("制作人"),
    due_date: str = Form(""),
    color: str = Form(""),
    _: None = Depends(csrf_header),
):
    auth, project = require_project(request)
    can_manage = auth.can("manage_workflow")
    can_update = auth.can("update_workflow")
    if not can_manage and not can_update:
        raise HTTPException(status_code=403, detail="当前账户没有更新任务的权限。")
    settings = request.app.state.settings
    with db(settings) as connection:
        existing = _node_for_project(connection, node_id, project["id"])
        main_branch = _is_main_branch(connection, existing, project["id"])
        if main_branch and not auth.can("manage_branches"):
            raise HTTPException(status_code=403, detail="主分支只能由制作人修改。")
        if not can_manage:
            if existing["owner_role"] != owner_label_for_role(auth.role):
                raise HTTPException(status_code=403, detail="只能更新分配给自己角色的子任务。")
            child_count = connection.execute(
                "SELECT COUNT(*) FROM workflow_nodes WHERE parent_id = ?", (node_id,)
            ).fetchone()[0]
            if child_count:
                raise HTTPException(status_code=403, detail="只能更新子任务，分支节点由管理员维护。")
            if status not in TASK_STATUSES:
                raise HTTPException(status_code=400, detail="无效的任务状态。")
            effective_progress = int(existing["progress"] or 0)
            if status == "done":
                effective_progress = 100
            connection.execute(
                "UPDATE workflow_nodes SET status = ?, progress = ?, updated_at = ? WHERE id = ?",
                (status, effective_progress, iso(), node_id),
            )
            message = f"将「{existing['title']}」更新为 {TASK_STATUSES[status]['label']}"
            log_activity(
                connection,
                project["id"],
                auth.user["id"],
                "workflow",
                message,
                "workflow",
                node_id,
            )
            connection.commit()
            return JSONResponse({"ok": True, "message": "子任务已更新。", "redirect_url": "/workflow"})
        effective_progress = int(existing["progress"] or 0) if progress is None else progress
        fields = _validated_fields(
            connection,
            project["id"],
            title=title,
            status=status,
            progress=effective_progress,
            weight=weight,
            owner_role=owner_role,
            due_date=due_date,
            color=color or existing["color"],
        )
        connection.execute(
            """
            UPDATE workflow_nodes
            SET title = ?, description = ?, status = ?, progress = ?, weight = ?, owner_role = ?,
                due_date = ?, color = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                fields["title"],
                clean_text(description, max_length=1000),
                fields["status"],
                fields["progress"],
                fields["weight"],
                fields["owner_role"],
                fields["due_date"],
                fields["color"],
                iso(),
                node_id,
            ),
        )
        message = f"更新了流程节点「{fields['title']}」"
        if existing["status"] != fields["status"]:
            message = (
                f"将「{fields['title']}」更新为 "
                f"{TASK_STATUSES[fields['status']]['label']}"
            )
        log_activity(connection, project["id"], auth.user["id"], "workflow", message, "workflow", node_id)
        connection.commit()
    return JSONResponse({"ok": True, "message": "流程节点已更新。", "redirect_url": "/workflow"})


@router.post("/api/workflow/nodes/{node_id}/delete")
def delete_node(
    request: Request,
    node_id: int,
    _: None = Depends(csrf_header),
):
    auth, project = require_project(request)
    can_manage = auth.can("manage_workflow")
    can_branches = auth.can("manage_branches")
    if not can_manage:
        raise HTTPException(status_code=403, detail="当前账户没有删除节点的权限。")
    settings = request.app.state.settings
    with db(settings) as connection:
        existing = _node_for_project(connection, node_id, project["id"])
        if existing["parent_id"] is None:
            raise HTTPException(status_code=400, detail="项目根节点不能删除。")
        main_branch = _is_main_branch(connection, existing, project["id"])
        if main_branch and not can_branches:
            raise HTTPException(status_code=403, detail="主分支只能由制作人删除。")
        child = connection.execute(
            "SELECT COUNT(*) FROM workflow_nodes WHERE parent_id = ?", (node_id,)
        ).fetchone()[0]
        if child and not (main_branch and can_branches):
            raise HTTPException(status_code=400, detail="该节点仍有子任务，请先删除或移动子任务。")
        connection.execute("DELETE FROM workflow_nodes WHERE id = ?", (node_id,))
        log_activity(
            connection,
            project["id"],
            auth.user["id"],
            "workflow",
            f"删除了{'主分支' if main_branch else '流程节点'}「{existing['title']}」",
            "workflow",
            None,
        )
        connection.commit()
    return JSONResponse({"ok": True, "message": "分支及子任务已删除。" if main_branch else "流程节点已删除。", "redirect_url": "/workflow"})

