"""Workflow tree calculations and the vertical dendrogram layout."""

from __future__ import annotations

import sqlite3
from typing import Any

from .database import rows_to_dicts
from .services import TASK_STATUSES


def load_nodes(connection: sqlite3.Connection, project_id: int) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT n.*, u.display_name AS owner_name
        FROM workflow_nodes n
        LEFT JOIN users u ON u.role = n.owner_role
        WHERE n.project_id = ?
        ORDER BY n.sort_order ASC, n.id ASC
        """,
        (project_id,),
    ).fetchall()
    return rows_to_dicts(rows)


def build_forest(connection: sqlite3.Connection, project_id: int) -> list[dict[str, Any]]:
    nodes = load_nodes(connection, project_id)
    by_id: dict[int, dict[str, Any]] = {}
    for node in nodes:
        node["children"] = []
        node["progress_calc"] = int(node["progress"] or 0)
        node["leaf_count"] = 0
        node["done_count"] = 0
        by_id[int(node["id"])] = node
    roots: list[dict[str, Any]] = []
    for node in nodes:
        parent_id = node.get("parent_id")
        if parent_id and int(parent_id) in by_id:
            by_id[int(parent_id)]["children"].append(node)
        else:
            roots.append(node)

    def annotate(node: dict[str, Any]) -> tuple[float, int, int]:
        children = node["children"]
        if children:
            weighted_total = 0.0
            weight_sum = 0.0
            leaf_total = 0
            done_total = 0
            for child in children:
                value, leaves, done = annotate(child)
                weight = max(float(child.get("weight") or 1), 0.01)
                weighted_total += value * weight
                weight_sum += weight
                leaf_total += leaves
                done_total += done
            node["progress_calc"] = round(weighted_total / weight_sum) if weight_sum else 0
            node["leaf_count"] = leaf_total
            node["done_count"] = done_total
        else:
            node["leaf_count"] = 1
            node["done_count"] = 1 if node["status"] == "done" else 0
        return float(node["progress_calc"]), node["leaf_count"], node["done_count"]

    for root in roots:
        annotate(root)
    return roots


def _leaves(node: dict[str, Any]) -> list[dict[str, Any]]:
    if not node["children"]:
        return [node]
    leaves: list[dict[str, Any]] = []
    for child in node["children"]:
        leaves.extend(_leaves(child))
    return leaves


def overall_progress(roots: list[dict[str, Any]]) -> tuple[int, int, int]:
    leaves: list[dict[str, Any]] = []
    for root in roots:
        leaves.extend(_leaves(root))
    if not leaves:
        return 0, 0, 0
    weighted = sum(float(item["progress"]) * max(float(item.get("weight") or 1), 0.01) for item in leaves)
    weights = sum(max(float(item.get("weight") or 1), 0.01) for item in leaves)
    value = round(weighted / weights) if weights else 0
    done = sum(1 for item in leaves if item["status"] == "done")
    return value, done, len(leaves)


def branch_summaries(roots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    branches: list[dict[str, Any]] = []
    for root in roots:
        candidates = root["children"] if root["children"] else [root]
        for branch in candidates:
            leaves = _leaves(branch)
            done = sum(1 for item in leaves if item["status"] == "done")
            active = sum(1 for item in leaves if item["status"] in {"active", "blocked"})
            due_dates = [item["due_date"] for item in leaves if item.get("due_date")]
            branches.append(
                {
                    "id": branch["id"],
                    "title": branch["title"],
                    "color": branch["color"],
                    "owner_role": branch["owner_role"],
                    "progress": branch["progress_calc"],
                    "status": branch["status"],
                    "leaf_count": len(leaves),
                    "done_count": done,
                    "active_count": active,
                    "due_date": min(due_dates) if due_dates else None,
                }
            )
    return branches


def _wrap_label(text: str, size: int = 7) -> list[str]:
    cleaned = (text or "未命名").strip()
    if len(cleaned) <= size:
        return [cleaned]
    # Prefer a natural break at a space (e.g. "Ren'Py 工程", "Web 构建")
    # before splitting a compact CJK label in half.
    if " " in cleaned:
        left, right = cleaned.split(" ", 1)
        if len(left) <= size + 2 and len(right) <= size + 2:
            return [left, right]
    if len(cleaned) <= size * 2:
        return [cleaned[:size], cleaned[size:]]
    return [cleaned[:size], cleaned[size : size * 2 - 1] + "…"]


def tree_layout(nodes: list[dict[str, Any]], *, width: int = 1060) -> dict[str, Any]:
    """Lay out a forest as a top-down orthogonal dendrogram.

    The root sits at the top and leaves are distributed evenly across the
    canvas. Every parent is centered above its children, producing the
    branch-like silhouette used across RenFlow.
    """

    by_id: dict[int, dict[str, Any]] = {}
    for node in nodes:
        item = dict(node)
        item["children"] = []
        by_id[int(item["id"])] = item
    roots: list[dict[str, Any]] = []
    for node in nodes:
        item = by_id[int(node["id"])]
        parent_id = node.get("parent_id")
        if parent_id and int(parent_id) in by_id:
            by_id[int(parent_id)]["children"].append(item)
        else:
            roots.append(item)

    # Compute recursively to keep weights consistent with the forest API.
    def annotate(node: dict[str, Any]) -> None:
        if node["children"]:
            total = 0.0
            weight_sum = 0.0
            for child in node["children"]:
                annotate(child)
                weight = max(float(child.get("weight") or 1), 0.01)
                total += float(child["progress_calc"]) * weight
                weight_sum += weight
            node["progress_calc"] = round(total / weight_sum) if weight_sum else 0
        else:
            node["progress_calc"] = int(node.get("progress") or 0)

    for root in roots:
        annotate(root)

    ordered_leaves: list[dict[str, Any]] = []
    for root in roots:
        ordered_leaves.extend(_leaves(root))

    left = 28
    right = 28
    usable = max(width - left - right, 400)
    leaf_count = max(len(ordered_leaves), 1)
    col = usable / leaf_count

    for index, leaf in enumerate(ordered_leaves):
        leaf["_x"] = left + col * (index + 0.5)

    def position(node: dict[str, Any], depth: int = 0) -> None:
        node["_depth"] = depth
        if node["children"]:
            for child in node["children"]:
                position(child, depth + 1)
            node["_x"] = sum(child["_x"] for child in node["children"]) / len(node["children"])
        elif "_x" not in node:
            node["_x"] = width / 2

    for root in roots:
        position(root)

    max_depth = max((node["_depth"] for node in by_id.values()), default=0)
    level_gap = 116
    top = 48
    for node in by_id.values():
        node["_y"] = top + node["_depth"] * level_gap

    leaf_y = top + max_depth * level_gap
    bottom_padding = 82
    height = int(leaf_y + bottom_padding)

    def wrap_width() -> int:
        return max(70, min(92, col - 8))

    for leaf in ordered_leaves:
        leaf["_lines"] = _wrap_label(leaf["title"], 6 if col >= 74 else 5)
        leaf["_label_width"] = wrap_width()

    edges: list[dict[str, Any]] = []
    flat: list[dict[str, Any]] = []
    for node in by_id.values():
        is_leaf = not node["children"]
        node["_is_leaf"] = is_leaf
        node["_status_label"] = TASK_STATUSES.get(node["status"], {}).get("label", node["status"])
        node["_status_color"] = TASK_STATUSES.get(node["status"], {}).get("color", "#A8A69D")
        flat.append(node)
        for child in node.get("children", []):
            mid = (node["_y"] + child["_y"]) / 2
            edges.append(
                {
                    "parent_x": round(node["_x"], 2),
                    "parent_y": node["_y"],
                    "child_x": round(child["_x"], 2),
                    "child_y": child["_y"],
                    "mid_y": round(mid, 2),
                    "color": child.get("color") or "#2557E0",
                    "parent_id": node["id"],
                    "child_id": child["id"],
                }
            )

    for node in flat:
        node["_x"] = round(node["_x"], 2)
        node["_y"] = round(node["_y"], 2)

    flat.sort(key=lambda item: (item["_depth"], item["_x"]))
    branches = branch_summaries_for_layout(roots)
    return {
        "roots": roots,
        "nodes": flat,
        "leaves": ordered_leaves,
        "edges": edges,
        "branches": branches,
        "width": width,
        "height": height,
        "max_depth": max_depth,
        "leaf_count": len(ordered_leaves),
    }


def branch_summaries_for_layout(roots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Branch summary that works on the annotated layout forest."""

    result: list[dict[str, Any]] = []
    for root in roots:
        candidates = root["children"] if root["children"] else [root]
        for branch in candidates:
            leaves = _leaves(branch)
            result.append(
                {
                    "id": branch["id"],
                    "title": branch["title"],
                    "color": branch["color"],
                    "owner_role": branch["owner_role"],
                    "progress": branch["progress_calc"],
                    "leaf_count": len(leaves),
                    "done_count": sum(1 for item in leaves if item["status"] == "done"),
                    "active_count": sum(1 for item in leaves if item["status"] in {"active", "blocked"}),
                }
            )
    return result


def flatten_nodes(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []

    def walk(node: dict[str, Any], depth: int = 0) -> None:
        item = dict(node)
        item["_depth"] = depth
        item["_status_label"] = TASK_STATUSES.get(item["status"], {}).get("label", item["status"])
        item["_status_color"] = TASK_STATUSES.get(item["status"], {}).get("color", "#A8A69D")
        item.pop("children", None)
        result.append(item)
        for child in node.get("children", []):
            walk(child, depth + 1)

    for root in nodes:
        walk(root)
    return result


def node_choices(roots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Flat parent choices for the admin editor."""

    choices: list[dict[str, Any]] = []

    def walk(node: dict[str, Any], depth: int = 0) -> None:
        choices.append(
            {
                "id": node["id"],
                "title": node["title"],
                "depth": depth,
                "display": ("— " * depth) + node["title"],
            }
        )
        for child in node.get("children", []):
            walk(child, depth + 1)

    for root in roots:
        walk(root)
    return choices


TASK_ASSET_CATEGORIES: dict[str, set[str]] = {
    "项目初始化": set(),
    "设定文档": {"其他"},
    "资源清单": set(),
    "章节脚本": {"剧本"},
    "分支结构": set(),
    "文本校对": set(),
    "角色立绘": {"立绘"},
    "表情差分": set(),
    "背景与 UI": {"背景", "CG", "UI"},
    "BGM": {"音频"},
    "音效": {"音效"},
    "配音": set(),
    "Ren'Py 工程": {"工程"},
    "存档与设置": set(),
    "Web 构建": set(),
    "分支测试": set(),
    "回归测试": set(),
    "发布包": set(),
}

BRANCH_ASSET_CATEGORIES: dict[str, set[str]] = {
    "预制作": {"其他"},
    "脚本": {"剧本"},
    "视觉资产": {"立绘", "背景", "CG", "UI"},
    "音频": {"音频", "音效"},
    "工程与构建": {"工程"},
    "测试与发布": set(),
}


def asset_counts(
    connection: sqlite3.Connection, project_id: int
) -> tuple[int, dict[str, int], dict[int, int]]:
    """Split assets into legacy category buckets and explicit subtask links."""

    rows = connection.execute(
        "SELECT category, workflow_node_id FROM resources "
        "WHERE project_id = ? AND is_deleted = 0",
        (project_id,),
    ).fetchall()
    by_category: dict[str, int] = {}
    by_node: dict[int, int] = {}
    for row in rows:
        node_id = row["workflow_node_id"]
        if node_id is None:
            by_category[row["category"]] = by_category.get(row["category"], 0) + 1
        else:
            by_node[int(node_id)] = by_node.get(int(node_id), 0) + 1
    return len(rows), by_category, by_node


def attach_tree_assets(
    tree: dict[str, Any],
    branches: list[dict[str, Any]],
    category_counts: dict[str, int] | None = None,
    node_counts: dict[int, int] | None = None,
) -> None:
    by_title = {branch["title"]: int(branch.get("asset_count", 0)) for branch in branches}
    for branch in tree.get("branches", []):
        branch["asset_count"] = by_title.get(branch["title"], 0)
    category_counts = category_counts or {}
    node_counts = node_counts or {}
    for node in tree.get("nodes", []):
        if node.get("_is_leaf"):
            categories = TASK_ASSET_CATEGORIES.get(node["title"], set())
            node["_asset_count"] = node_counts.get(int(node["id"]), 0) + sum(
                category_counts.get(category, 0) for category in categories
            )
        elif node.get("_depth", 0) > 0:
            node["_asset_count"] = by_title.get(node["title"], 0)


def project_pulse(connection: sqlite3.Connection, project_id: int) -> dict[str, Any]:
    roots = build_forest(connection, project_id)
    overall, done, total = overall_progress(roots)
    branches = branch_summaries(roots)
    asset_total, category_assets, node_assets = asset_counts(connection, project_id)
    branch_assets: dict[str, int] = {}
    for root in roots:
        for branch in (root["children"] if root["children"] else [root]):
            descendant_ids = {int(node["id"]) for node in flatten_nodes([branch])}
            explicit = sum(node_assets.get(node_id, 0) for node_id in descendant_ids)
            legacy = sum(
                category_assets.get(category, 0)
                for category in BRANCH_ASSET_CATEGORIES.get(branch["title"], set())
            )
            branch_assets[branch["title"]] = explicit + legacy
    for branch in branches:
        branch["asset_count"] = branch_assets.get(branch["title"], 0)
    milestones = []
    for root in roots:
        for node in flatten_nodes([root]):
            if node.get("due_date") and node["status"] != "done":
                milestones.append(node)
    milestones.sort(key=lambda item: item["due_date"])
    return {
        "overall": overall,
        "done": done,
        "total": total,
        "branches": branches,
        "asset_total": asset_total,
        "asset_categories": category_assets,
        "node_assets": node_assets,
        "milestones": milestones,
        "roots": roots,
    }


def subtask_choices(connection: sqlite3.Connection, project_id: int) -> list[dict[str, Any]]:
    """Leaf tasks available as an asset's workflow destination."""

    rows = connection.execute(
        """
        SELECT n.id, n.title, n.owner_role, p.title AS branch_title, p.color AS branch_color
        FROM workflow_nodes n
        JOIN workflow_nodes p ON p.id = n.parent_id
        WHERE n.project_id = ? AND n.parent_id IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM workflow_nodes c WHERE c.parent_id = n.id)
        ORDER BY p.sort_order ASC, n.sort_order ASC, n.id ASC
        """,
        (project_id,),
    ).fetchall()
    return [dict(row) for row in rows]
