"""End-to-end tests for RenFlow 0.2."""

from __future__ import annotations

import io
import re
import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings
from app.database import db, iso
from app.main import create_app

BASE = Path(__file__).resolve().parent.parent
ADMIN_PASSWORD = "AdminTest@2026"
CREATOR_PASSWORD = "CreatorTest@2026"
ARTIST_PASSWORD = "ArtistTest@2026"
DEV_PASSWORD = "DevTest@2026"
WRITER_PASSWORD = "WriterTest@2026"


def png_bytes(color=(80, 120, 255), size=(8, 8)) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("renflow-data")
    settings = Settings(base_dir=BASE, data_dir=data_dir)
    return create_app(settings)


def csrf_from(client: TestClient) -> str:
    page = client.get("/dashboard")
    match = re.search(r'name="csrf-token" content="([^"]+)"', page.text)
    assert match, page.text[:500]
    return match.group(1)


def setup_token_from(client: TestClient) -> str:
    page = client.get("/setup")
    assert page.status_code == 200
    assert "初始化系统" in page.text
    match = re.search(r'name="setup_token" value="([^"]+)"', page.text)
    assert match, page.text[:500]
    return match.group(1)


def complete_setup(client: TestClient, username: str = "admin_test", password: str = ADMIN_PASSWORD):
    token = setup_token_from(client)
    response = client.post(
        "/setup",
        data={
            "display_name": "系统管理员",
            "username": username,
            "email": f"{username}@example.com",
            "password": password,
            "confirm_password": password,
            "setup_token": token,
        },
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    assert response.headers["location"] == "/dashboard"


def login(client: TestClient, username: str, password: str) -> str:
    response = client.post(
        "/login",
        data={"username": username, "password": password},
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    return csrf_from(client)


def create_user(admin: TestClient, *, username: str, password: str, role: str, display_name: str):
    csrf = csrf_from(admin)
    response = admin.post(
        "/api/users",
        headers={"X-CSRF-Token": csrf},
        data={
            "display_name": display_name,
            "username": username,
            "email": f"{username}@example.com",
            "role": role,
            "title": "",
            "password": password,
        },
    )
    assert response.status_code == 200, response.text


@pytest.fixture(scope="module")
def admin_client(app):
    with TestClient(app) as client:
        complete_setup(client)
        create_user(client, username="creator_test", password=CREATOR_PASSWORD, role="producer", display_name="制作人测试")
        create_user(client, username="artist_test", password=ARTIST_PASSWORD, role="artist", display_name="美术测试")
        create_user(client, username="dev_test", password=DEV_PASSWORD, role="programmer", display_name="程序测试")
        create_user(client, username="writer_test", password=WRITER_PASSWORD, role="writer", display_name="文案测试")
        yield client


@pytest.fixture(scope="module")
def creator_client(app, admin_client):
    with TestClient(app) as client:
        login(client, "creator_test", CREATOR_PASSWORD)
        yield client


@pytest.fixture(scope="module")
def artist_client(app, admin_client):
    with TestClient(app) as client:
        login(client, "artist_test", ARTIST_PASSWORD)
        yield client


@pytest.fixture(scope="module")
def dev_client(app, admin_client):
    with TestClient(app) as client:
        login(client, "dev_test", DEV_PASSWORD)
        yield client


@pytest.fixture(scope="module")
def writer_client(app, admin_client):
    with TestClient(app) as client:
        login(client, "writer_test", WRITER_PASSWORD)
        yield client


def test_launchers_default_to_all_interfaces_and_accept_overrides():
    from app.cli import build_parser as build_cli_parser
    from run_renflow import build_parser as build_launcher_parser

    for build_parser in (build_cli_parser, build_launcher_parser):
        defaults = build_parser().parse_args([])
        assert defaults.host == "0.0.0.0"
        assert defaults.port == 8000
        custom = build_parser().parse_args(["--host", "127.0.0.1", "--port", "8123"])
        assert custom.host == "127.0.0.1"
        assert custom.port == 8123

    from datetime import datetime

    from app.supervisor import next_restart_at, parse_restart_time

    assert parse_restart_time("00:00") == (0, 0)
    assert parse_restart_time("24:99") == (0, 0)
    late = datetime(2026, 12, 12, 23, 59, 30)
    target = next_restart_at(late, "00:00")
    assert target.day == 13 and target.hour == 0 and target.minute == 0


def test_health(tmp_path):
    test_app = create_app(Settings(base_dir=BASE, data_dir=tmp_path / "health"))
    with TestClient(test_app) as client:
        response = client.get("/healthz")
        assert response.status_code == 200
        assert response.json()["version"] == "0.2.0"


def test_first_run_requires_setup(tmp_path):
    test_app = create_app(Settings(base_dir=BASE, data_dir=tmp_path / "first-run"))
    with TestClient(test_app) as client:
        login_page = client.get("/login", follow_redirects=False)
        assert login_page.status_code == 303
        assert login_page.headers["location"] == "/setup"
        setup_page = client.get("/setup")
        assert setup_page.status_code == 200
        assert "初始化系统" in setup_page.text
        assert "NKOCOKA" in setup_page.text
        assert 'name="author" content="NKOCOKA"' in setup_page.text
        assert "演示账户" not in setup_page.text
        assert "data-demo-user" not in setup_page.text
        response = client.get("/dashboard", follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"].startswith("/login")


def test_setup_creates_admin_and_default_project(tmp_path):
    test_app = create_app(Settings(base_dir=BASE, data_dir=tmp_path / "setup"))
    with TestClient(test_app) as client:
        complete_setup(client, username="first_admin")
        dashboard = client.get("/dashboard")
        assert dashboard.status_code == 200
        assert "演示项目" in dashboard.text
        assert "标准制作模板" in dashboard.text
        with db(test_app.state.settings) as connection:
            users = connection.execute("SELECT username, role FROM users").fetchall()
            projects = connection.execute("SELECT name FROM projects").fetchall()
            nodes = connection.execute("SELECT COUNT(*) FROM workflow_nodes").fetchone()[0]
        assert [(row["username"], row["role"]) for row in users] == [("first_admin", "super_admin")]
        assert [row["name"] for row in projects] == ["演示项目"]
        assert nodes >= 19
        # Setup is no longer reachable after the administrator exists.
        assert client.get("/setup", follow_redirects=False).status_code == 303


def test_login_logout(admin_client):
    page = admin_client.get("/dashboard")
    csrf = re.search(r'name="csrf-token" content="([^"]+)"', page.text).group(1)
    response = admin_client.post("/logout", data={"csrf_token": csrf}, follow_redirects=False)
    assert response.status_code == 303
    assert admin_client.get("/dashboard", follow_redirects=False).status_code == 303
    login(admin_client, "admin_test", ADMIN_PASSWORD)


def test_pages(admin_client):
    for path in ["/dashboard", "/resources", "/builds", "/workflow", "/team", "/settings", "/search?q=test"]:
        response = admin_client.get(path)
        assert response.status_code == 200, path
        assert "RenFlow" in response.text
    dashboard = admin_client.get("/dashboard")
    assert "UPTIME" in dashboard.text
    assert "AUTHOR" not in dashboard.text
    assert "https://github.com/nkocoka/renflow" in dashboard.text
    assert "data-repo-fab-close" in dashboard.text


def test_creator_uploads_resource_and_version(creator_client):
    with db(creator_client.app.state.settings) as connection:
        leaf = connection.execute(
            "SELECT n.id, n.title FROM workflow_nodes n "
            "WHERE n.project_id = 1 AND n.parent_id IS NOT NULL "
            "AND NOT EXISTS (SELECT 1 FROM workflow_nodes c WHERE c.parent_id = n.id) "
            "ORDER BY n.sort_order ASC LIMIT 1"
        ).fetchone()
        assert leaf is not None
    csrf = csrf_from(creator_client)
    response = creator_client.post(
        "/api/resources",
        headers={"X-CSRF-Token": csrf},
        data={
            "title": "character_01_base",
            "category": "立绘",
            "version": "0.1.0",
            "changelog": "基础立绘。",
            "description": "测试资源。",
            "status": "待审核",
            "workflow_node_id": str(leaf["id"]),
        },
        files={"file": ("character_01.psd", b"test-psd-content", "image/vnd.adobe.photoshop")},
        follow_redirects=False,
    )
    assert response.status_code == 200, response.text
    resource_id = response.json()["resource_id"]
    detail = creator_client.get(f"/resources/{resource_id}")
    assert "character_01_base" in detail.text
    assert "所属子任务" in detail.text
    assert leaf["title"] in detail.text
    with db(creator_client.app.state.settings) as connection:
        stored_task = connection.execute(
            "SELECT workflow_node_id FROM resources WHERE id = ?", (resource_id,)
        ).fetchone()["workflow_node_id"]
    assert stored_task == leaf["id"]
    library = creator_client.get("/resources")
    assert 'name="workflow_node_id"' in library.text
    assert leaf["title"] in library.text
    with db(creator_client.app.state.settings) as connection:
        from app.tree import project_pulse

        assert project_pulse(connection, 1)["node_assets"].get(leaf["id"]) == 1

    csrf = csrf_from(creator_client)
    version_response = creator_client.post(
        f"/api/resources/{resource_id}/versions",
        headers={"X-CSRF-Token": csrf},
        data={"version": "0.2.0", "changelog": "补充表情差分。", "status": "已通过"},
        files={"file": ("character_01_v2.psd", b"test-psd-content-v2", "image/vnd.adobe.photoshop")},
    )
    assert version_response.status_code == 200, version_response.text
    with db(creator_client.app.state.settings) as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM resource_versions WHERE resource_id = ?", (resource_id,)
        ).fetchone()[0]
    assert count == 2


def test_artist_upload_scope_and_feedback(artist_client):
    csrf = csrf_from(artist_client)
    visual = artist_client.post(
        "/api/resources",
        headers={"X-CSRF-Token": csrf},
        data={
            "title": "artist_visual",
            "category": "立绘",
            "version": "0.0.1",
            "changelog": "美术上传测试。",
        },
        files={"file": ("artist.png", b"png-bytes", "image/png")},
    )
    assert visual.status_code == 200, visual.text
    resource_id = visual.json()["resource_id"]
    with db(artist_client.app.state.settings) as connection:
        stored = connection.execute(
            "SELECT file_path FROM resource_versions WHERE resource_id = ?", (resource_id,)
        ).fetchone()["file_path"]
    assert stored.startswith("uploads/characters/")

    blocked = artist_client.post(
        "/api/resources",
        headers={"X-CSRF-Token": csrf},
        data={
            "title": "artist_script",
            "category": "剧本",
            "version": "0.0.1",
            "changelog": "越权分类测试。",
        },
        files={"file": ("script.md", b"text", "text/markdown")},
    )
    assert blocked.status_code == 403

    rating = artist_client.post(
        "/api/resources/1/rating",
        headers={"X-CSRF-Token": csrf},
        data={"score": "5"},
    )
    assert rating.status_code == 200, rating.text
    comment = artist_client.post(
        "/api/resources/1/comments",
        headers={"X-CSRF-Token": csrf},
        data={"body": "结构测试评论。"},
    )
    assert comment.status_code == 200
    page = artist_client.get("/resources/1")
    assert "结构测试评论。" in page.text
    # Account roles are not exposed in the discussion UI.
    assert "comment-role" not in page.text


def test_writer_category_and_task_permissions(writer_client):
    csrf = csrf_from(writer_client)
    upload = writer_client.post(
        "/api/resources",
        headers={"X-CSRF-Token": csrf},
        data={
            "title": "writer_script",
            "category": "剧本",
            "version": "0.0.1",
            "changelog": "文案上传测试。",
        },
        files={"file": ("script.md", b"scene", "text/markdown")},
    )
    assert upload.status_code == 200, upload.text
    with db(writer_client.app.state.settings) as connection:
        path = connection.execute(
            "SELECT file_path FROM resource_versions WHERE resource_id = ?",
            (upload.json()["resource_id"],),
        ).fetchone()["file_path"]
        script_node = connection.execute(
            "SELECT id FROM workflow_nodes WHERE owner_role = '文案' "
            "AND NOT EXISTS (SELECT 1 FROM workflow_nodes c WHERE c.parent_id = workflow_nodes.id) "
            "ORDER BY id LIMIT 1"
        ).fetchone()
        visual_node = connection.execute(
            "SELECT id FROM workflow_nodes WHERE owner_role = '美术' "
            "AND NOT EXISTS (SELECT 1 FROM workflow_nodes c WHERE c.parent_id = workflow_nodes.id) "
            "ORDER BY id LIMIT 1"
        ).fetchone()
    assert path.startswith("uploads/scripts/")
    assert script_node and visual_node
    task_update = writer_client.post(
        f"/api/workflow/nodes/{script_node['id']}",
        headers={"X-CSRF-Token": csrf},
        data={"status": "done", "progress": "100"},
    )
    assert task_update.status_code == 200, task_update.text
    denied = writer_client.post(
        f"/api/workflow/nodes/{visual_node['id']}",
        headers={"X-CSRF-Token": csrf},
        data={"status": "done", "progress": "100"},
    )
    assert denied.status_code == 403


def test_workflow_page_is_role_limited(writer_client):
    page = writer_client.get("/workflow")
    assert page.status_code == 200
    assert "新增节点" not in page.text
    assert "保存子任务" in page.text
    assert "现有资产" in page.text
    assert "子任务" in page.text


def test_producer_can_create_a_subtask_under_a_branch(creator_client):
    settings = creator_client.app.state.settings
    with db(settings) as connection:
        project_id = connection.execute(
            "SELECT id FROM projects WHERE archived = 0 ORDER BY id ASC LIMIT 1"
        ).fetchone()["id"]
        branch = connection.execute(
            "SELECT n.id, n.title, n.color FROM workflow_nodes n "
            "WHERE n.project_id = ? AND n.parent_id IN "
            "(SELECT id FROM workflow_nodes WHERE project_id = ? AND parent_id IS NULL) "
            "ORDER BY n.sort_order ASC LIMIT 1",
            (project_id, project_id),
        ).fetchone()
        assert branch is not None
    csrf = csrf_from(creator_client)
    created = creator_client.post(
        "/api/workflow/nodes",
        headers={"X-CSRF-Token": csrf},
        data={
            "title": "新增子任务测试",
            "description": "验证子任务可以挂到主分支下。",
            "parent_id": branch["id"],
            "status": "planned",
            "progress": 0,
            "weight": 1,
            "owner_role": "美术",
            "due_date": "",
            "color": branch["color"],
        },
    )
    assert created.status_code == 200, created.text
    node_id = created.json()["node_id"]
    with db(settings) as connection:
        row = connection.execute(
            "SELECT parent_id, project_id FROM workflow_nodes WHERE id = ?", (node_id,)
        ).fetchone()
        assert row["parent_id"] == branch["id"]
        assert row["project_id"] == project_id
    page = creator_client.get("/workflow")
    assert "新增子任务" in page.text
    assert f'data-new-subtask="{branch["id"]}"' in page.text

    deleted = creator_client.post(
        f"/api/workflow/nodes/{node_id}/delete",
        headers={"X-CSRF-Token": csrf},
    )
    assert deleted.status_code == 200, deleted.text


def test_branch_management_is_producer_only(artist_client, creator_client):
    with db(creator_client.app.state.settings) as connection:
        root_id = connection.execute(
            "SELECT id FROM workflow_nodes WHERE parent_id IS NULL ORDER BY id LIMIT 1"
        ).fetchone()["id"]
    artist_csrf = csrf_from(artist_client)
    denied_branch = artist_client.post(
        "/api/workflow/nodes",
        headers={"X-CSRF-Token": artist_csrf},
        data={
            "title": "artist_branch",
            "parent_id": str(root_id),
            "status": "planned",
            "owner_role": "美术",
        },
    )
    assert denied_branch.status_code == 403
    assert "新增主分支" not in artist_client.get("/workflow").text

    producer_csrf = csrf_from(creator_client)
    created = creator_client.post(
        "/api/workflow/nodes",
        headers={"X-CSRF-Token": producer_csrf},
        data={
            "title": "制作分支",
            "parent_id": str(root_id),
            "status": "planned",
            "owner_role": "制作人",
            "color": "#C25E8A",
        },
    )
    assert created.status_code == 200, created.text
    branch_id = created.json()["node_id"]
    assert "新增主分支" in creator_client.get("/workflow").text

    denied_delete = artist_client.post(
        f"/api/workflow/nodes/{branch_id}/delete",
        headers={"X-CSRF-Token": artist_csrf},
    )
    assert denied_delete.status_code == 403
    deleted = creator_client.post(
        f"/api/workflow/nodes/{branch_id}/delete",
        headers={"X-CSRF-Token": producer_csrf},
    )
    assert deleted.status_code == 200, deleted.text
    with db(creator_client.app.state.settings) as connection:
        remaining = connection.execute(
            "SELECT COUNT(*) FROM workflow_nodes WHERE id = ? OR parent_id = ?",
            (branch_id, branch_id),
        ).fetchone()[0]
    assert remaining == 0


def test_project_background_permissions_and_template_visibility(
    admin_client, creator_client, artist_client
):
    admin_page = admin_client.get("/dashboard")
    assert "TEMPLATE" in admin_page.text
    producer_page = creator_client.get("/dashboard")
    assert "TEMPLATE" not in producer_page.text
    assert "项目背景" in producer_page.text
    artist_page = artist_client.get("/dashboard")
    assert "项目背景" not in artist_page.text

    csrf = csrf_from(creator_client)
    upload = creator_client.post(
        "/api/projects/background",
        data={"csrf_token": csrf},
        files={"file": ("background.png", png_bytes((255, 0, 0)), "image/png")},
    )
    assert upload.status_code == 200, upload.text
    with db(creator_client.app.state.settings) as connection:
        first_path = connection.execute(
            "SELECT cover_path FROM projects WHERE id = 1"
        ).fetchone()["cover_path"]
    assert first_path and first_path.startswith("uploads/projects/")
    cover = creator_client.get("/files/projects/1/cover")
    assert cover.status_code == 200
    first_cover = cover.content

    second = creator_client.post(
        "/api/projects/background",
        data={"csrf_token": csrf},
        files={"file": ("background-two.png", png_bytes((0, 180, 90)), "image/png")},
    )
    assert second.status_code == 200, second.text
    with db(creator_client.app.state.settings) as connection:
        second_path = connection.execute(
            "SELECT cover_path FROM projects WHERE id = 1"
        ).fetchone()["cover_path"]
    assert second_path and second_path != first_path
    second_cover = creator_client.get("/files/projects/1/cover")
    assert second_cover.status_code == 200
    assert second_cover.content != first_cover
    dashboard = creator_client.get("/dashboard")
    assert "project-hero-bg" in dashboard.text
    assert f"/files/projects/1/cover?v={second_path}" in dashboard.text

    artist_csrf = csrf_from(artist_client)
    denied = artist_client.post(
        "/api/projects/background",
        data={"csrf_token": artist_csrf},
        files={"file": ("background.png", png_bytes(), "image/png")},
    )
    assert denied.status_code == 403
    removed = creator_client.post(
        "/api/projects/background/remove",
        headers={"X-CSRF-Token": csrf},
    )
    assert removed.status_code == 200, removed.text


def test_audio_video_preview_and_ui_resource_permissions(
    creator_client, dev_client, artist_client
):
    csrf = csrf_from(creator_client)
    for title, category, filename, mime in [
        ("audio_preview", "音频", "voice.mp3", "audio/mpeg"),
        ("video_preview", "其他", "clip.mp4", "video/mp4"),
    ]:
        response = creator_client.post(
            "/api/resources",
            headers={"X-CSRF-Token": csrf},
            data={
                "title": title,
                "category": category,
                "version": "0.1.0",
                "changelog": "media preview test",
            },
            files={"file": (filename, b"media-bytes", mime)},
        )
        assert response.status_code == 200, response.text
        resource_id = response.json()["resource_id"]
        page = creator_client.get(f"/resources/{resource_id}")
        assert ("<audio" if mime.startswith("audio/") else "<video") in page.text

    dev_csrf = csrf_from(dev_client)
    ui = dev_client.post(
        "/api/resources",
        headers={"X-CSRF-Token": dev_csrf},
        data={
            "title": "ui_shared",
            "category": "UI",
            "version": "0.1.0",
            "changelog": "programmer UI upload",
        },
        files={"file": ("ui.png", b"png-bytes", "image/png")},
    )
    assert ui.status_code == 200, ui.text
    ui_id = ui.json()["resource_id"]
    with db(dev_client.app.state.settings) as connection:
        path = connection.execute(
            "SELECT file_path FROM resource_versions WHERE resource_id = ?", (ui_id,)
        ).fetchone()["file_path"]
    assert path.startswith("uploads/ui/")
    artist_csrf = csrf_from(artist_client)
    status = artist_client.post(
        f"/api/resources/{ui_id}/status",
        headers={"X-CSRF-Token": artist_csrf},
        data={"status": "已通过"},
    )
    assert status.status_code == 200, status.text


def test_csrf_required(creator_client):
    response = creator_client.post("/api/resources/1/rating", data={"score": "4"})
    assert response.status_code == 403


def test_rendered_forms_include_csrf(creator_client):
    page = creator_client.get("/resources/1")
    values = re.findall(r'name="csrf_token" value="([^"]+)"', page.text)
    assert values and all(values)


def test_workflow_admin_controls(admin_client, creator_client):
    csrf = csrf_from(admin_client)
    with db(admin_client.app.state.settings) as connection:
        branch_id = connection.execute(
            "SELECT id FROM workflow_nodes WHERE parent_id IS NOT NULL ORDER BY id LIMIT 1"
        ).fetchone()["id"]
    created = admin_client.post(
        "/api/workflow/nodes",
        headers={"X-CSRF-Token": csrf},
        data={
            "title": "test_node",
            "parent_id": str(branch_id),
            "status": "planned",
            "progress": "10",
            "weight": "1.0",
            "owner_role": "制作人",
        },
    )
    assert created.status_code == 200, created.text
    node_id = created.json()["node_id"]
    updated = admin_client.post(
        f"/api/workflow/nodes/{node_id}",
        headers={"X-CSRF-Token": csrf},
        data={
            "title": "test_node_done",
            "status": "done",
            "progress": "100",
            "weight": "1.0",
            "owner_role": "制作人",
        },
    )
    assert updated.status_code == 200, updated.text
    creator_csrf = csrf_from(creator_client)
    creator_created = creator_client.post(
        "/api/workflow/nodes",
        headers={"X-CSRF-Token": creator_csrf},
        data={
            "title": "creator_node",
            "parent_id": str(branch_id),
            "status": "planned",
            "progress": "0",
            "weight": "1",
            "owner_role": "制作人",
        },
    )
    assert creator_created.status_code == 200, creator_created.text
    creator_node_id = creator_created.json()["node_id"]
    creator_deleted = creator_client.post(
        f"/api/workflow/nodes/{creator_node_id}/delete",
        headers={"X-CSRF-Token": creator_csrf},
    )
    assert creator_deleted.status_code == 200
    deleted = admin_client.post(
        f"/api/workflow/nodes/{node_id}/delete", headers={"X-CSRF-Token": csrf}
    )
    assert deleted.status_code == 200


def _test_build_zip() -> bytes:
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr("index.html", "<!doctype html><title>test build</title>")
        archive.writestr("assets/app.css", "body{background:#000}")
        archive.writestr("assets/app.js", "console.log('ok')")
    return payload.getvalue()


def test_programmer_build_guide(dev_client, artist_client):
    page = dev_client.get("/builds")
    assert "如何生成 Web 构建" in page.text
    assert "renpy-web-build-guide.png" in page.text
    assert "如何生成 Web 构建" not in artist_client.get("/builds").text


def test_build_upload_and_play(dev_client, creator_client):
    csrf = csrf_from(dev_client)
    response = dev_client.post(
        "/api/builds",
        headers={"X-CSRF-Token": csrf},
        data={
            "name": "演示项目构建",
            "version": "0.1 内测",
            "notes": "测试构建。",
            "status": "测试中",
        },
        files={"file": ("test-build.zip", _test_build_zip(), "application/zip")},
    )
    assert response.status_code == 200, response.text
    build_id = response.json()["build_id"]
    detail = dev_client.get(f"/builds/{build_id}")
    assert detail.status_code == 200
    assert "构建版本：0.1 内测" in detail.text
    assert "试玩室" not in detail.text
    play = dev_client.get(f"/builds/{build_id}/play")
    assert play.status_code == 200
    assert "构建版本：0.1 内测" in play.text
    asset = dev_client.get(f"/builds/{build_id}/assets/assets/app.css")
    assert asset.status_code == 200

    creator_csrf = csrf_from(creator_client)
    denied = creator_client.post(
        "/api/builds",
        headers={"X-CSRF-Token": creator_csrf},
        data={"name": "denied build", "version": "0.0.1", "status": "测试中"},
        files={"file": ("x.zip", _test_build_zip(), "application/zip")},
    )
    assert denied.status_code == 403


def test_malicious_zip_rejected(dev_client):
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr("index.html", "safe")
        archive.writestr("../escape.html", "evil")
    csrf = csrf_from(dev_client)
    response = dev_client.post(
        "/api/builds",
        headers={"X-CSRF-Token": csrf},
        data={"name": "bad zip", "version": "0.0.2", "status": "测试中"},
        files={"file": ("evil.zip", payload.getvalue(), "application/zip")},
    )
    assert response.status_code == 400


def test_invalid_resource_file_type(creator_client):
    csrf = csrf_from(creator_client)
    response = creator_client.post(
        "/api/resources",
        headers={"X-CSRF-Token": csrf},
        data={
            "title": "blocked html",
            "category": "其他",
            "version": "0.0.1",
            "changelog": "test",
        },
        files={"file": ("evil.html", b"<script>alert(1)</script>", "text/html")},
    )
    assert response.status_code == 415


def test_comment_output_is_escaped(creator_client):
    csrf = csrf_from(creator_client)
    payload = "<script>window.XSS=1</script>"
    post = creator_client.post(
        "/api/resources/1/comments",
        headers={"X-CSRF-Token": csrf},
        data={"body": payload},
    )
    assert post.status_code == 200
    page = creator_client.get("/resources/1")
    assert "<script>window.XSS=1</script>" not in page.text
    assert "&lt;script&gt;" in page.text


def test_project_management_and_switch(admin_client):
    csrf = csrf_from(admin_client)
    created = admin_client.post(
        "/api/projects",
        data={
            "name": "second_project",
            "english_name": "SECOND",
            "description": "",
            "stage": "概念",
            "target_date": "2027-06-01",
            "accent_color": "#0F8B8D",
            "csrf_token": csrf,
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    dashboard = admin_client.get("/dashboard")
    assert "second_project" in dashboard.text
    with db(admin_client.app.state.settings) as connection:
        nodes = connection.execute(
            "SELECT COUNT(*) FROM workflow_nodes n JOIN projects p ON p.id = n.project_id WHERE p.name = 'second_project'"
        ).fetchone()[0]
        project_id = connection.execute("SELECT id FROM projects WHERE name = 'second_project'").fetchone()["id"]
    assert nodes >= 19
    csrf = csrf_from(admin_client)
    switch = admin_client.post(
        f"/switch-project/{project_id}",
        data={"csrf_token": csrf, "next": "/dashboard"},
        follow_redirects=False,
    )
    assert switch.status_code == 303
    assert "second_project" in admin_client.get("/dashboard").text


def test_project_permanent_delete_cleans_data_and_files(admin_client):
    settings = admin_client.app.state.settings
    csrf = csrf_from(admin_client)
    response = admin_client.post(
        "/api/projects",
        data={
            "name": "delete_target",
            "english_name": "DELETE",
            "description": "",
            "stage": "概念",
            "target_date": "",
            "accent_color": "#C25E8A",
            "csrf_token": csrf,
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    with db(settings) as connection:
        project_id = connection.execute(
            "SELECT id FROM projects WHERE name = 'delete_target'"
        ).fetchone()["id"]
        asset_path = "uploads/backgrounds/delete_target_test.txt"
        cover_path = "uploads/projects/delete_target_cover.txt"
        for path in (asset_path, cover_path):
            (settings.data_dir / path).parent.mkdir(parents=True, exist_ok=True)
            (settings.data_dir / path).write_text("test", encoding="utf-8")
        resource_id = connection.execute(
            "INSERT INTO resources (project_id, title, category, created_by, created_at, updated_at) "
            "VALUES (?, 'delete target asset', '背景', 1, ?, ?)",
            (project_id, iso(), iso()),
        ).lastrowid
        connection.execute(
            "INSERT INTO resource_versions (resource_id, version, file_path, file_name, mime_type, uploaded_by, created_at) "
            "VALUES (?, 'v1', ?, 'test.txt', 'text/plain', 1, ?)",
            (resource_id, asset_path, iso()),
        )
        connection.execute(
            "INSERT INTO comments (user_id, target_type, target_id, body, created_at) "
            "VALUES (1, 'resource', ?, 'delete me', ?)",
            (resource_id, iso()),
        )
        connection.execute(
            "INSERT INTO ratings (user_id, target_type, target_id, score, created_at, updated_at) "
            "VALUES (1, 'resource', ?, 5, ?, ?)",
            (resource_id, iso(), iso()),
        )
        connection.execute(
            "INSERT INTO builds (project_id, name, version, build_path, file_name, uploaded_by, created_at, updated_at) "
            "VALUES (?, 'delete build', 'v1', 'delete_target_build', 'build.zip', 1, ?, ?)",
            (project_id, iso(), iso()),
        )
        connection.execute(
            "UPDATE projects SET cover_path = ? WHERE id = ?", (cover_path, project_id)
        )
        connection.commit()
    settings_page = admin_client.get("/settings")
    assert f"/api/projects/{project_id}/delete" in settings_page.text
    build_dir = settings.build_dir / "delete_target_build"
    build_dir.mkdir(parents=True, exist_ok=True)
    (build_dir / "index.html").write_text("build", encoding="utf-8")

    deleted = admin_client.post(
        f"/api/projects/{project_id}/delete",
        headers={"X-CSRF-Token": csrf},
    )
    assert deleted.status_code == 200, deleted.text
    with db(settings) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM projects WHERE id = ?", (project_id,)
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM resources WHERE project_id = ?", (project_id,)
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM builds WHERE project_id = ?", (project_id,)
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM comments WHERE target_type = 'resource' AND target_id = ?",
            (resource_id,),
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM ratings WHERE target_type = 'resource' AND target_id = ?",
            (resource_id,),
        ).fetchone()[0] == 0
    assert not (settings.data_dir / asset_path).exists()
    assert not (settings.data_dir / cover_path).exists()
    assert not build_dir.exists()
    assert admin_client.get("/settings").status_code == 200


def test_only_inactive_accounts_can_be_permanently_deleted(admin_client):
    csrf = csrf_from(admin_client)
    created = admin_client.post(
        "/api/users",
        headers={"X-CSRF-Token": csrf},
        data={
            "display_name": "删除测试账户",
            "username": "delete_user_test",
            "email": "delete_user_test@example.com",
            "role": "artist",
            "title": "",
            "password": "DeleteUser@2026",
        },
    )
    assert created.status_code == 200, created.text
    user_id = created.json()["user_id"]

    active_delete = admin_client.post(
        f"/api/users/{user_id}/delete", headers={"X-CSRF-Token": csrf}
    )
    assert active_delete.status_code == 400

    toggled = admin_client.post(
        f"/api/users/{user_id}/toggle", headers={"X-CSRF-Token": csrf}
    )
    assert toggled.status_code == 200
    page = admin_client.get("/team")
    assert f"/api/users/{user_id}/delete" in page.text

    deleted = admin_client.post(
        f"/api/users/{user_id}/delete", headers={"X-CSRF-Token": csrf}
    )
    assert deleted.status_code == 200, deleted.text
    with db(admin_client.app.state.settings) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM users WHERE id = ?", (user_id,)
        ).fetchone()[0] == 0


def test_team_management(admin_client):
    csrf = csrf_from(admin_client)
    created = admin_client.post(
        "/api/users",
        headers={"X-CSRF-Token": csrf},
        data={
            "display_name": "tester_user",
            "username": "tester01",
            "email": "tester@example.com",
            "role": "artist",
            "title": "",
            "password": "TesterTest@2026",
        },
    )
    assert created.status_code == 200, created.text
    user_id = created.json()["user_id"]
    reset = admin_client.post(
        f"/api/users/{user_id}/reset-password",
        headers={"X-CSRF-Token": csrf},
        data={"password": "TesterReset@2026"},
    )
    assert reset.status_code == 200


def test_account_config_lists_content_roles(admin_client):
    page = admin_client.get("/team")
    for label in ["制作人", "美术", "文案", "程序", "音频"]:
        assert label in page.text


def test_first_login_onboarding_is_one_time(admin_client):
    csrf = csrf_from(admin_client)
    created = admin_client.post(
        "/api/users",
        headers={"X-CSRF-Token": csrf},
        data={
            "display_name": "首次登录测试",
            "username": "onboard_test",
            "email": "onboard_test@example.com",
            "role": "artist",
            "title": "",
            "password": "OnboardTest@2026",
        },
    )
    assert created.status_code == 200, created.text
    with TestClient(admin_client.app) as client:
        response = client.post(
            "/login",
            data={"username": "onboard_test", "password": "OnboardTest@2026"},
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert response.headers["location"] == "/dashboard"
        first = client.get("/dashboard")
        assert "账户权限" in first.text
        assert "可上传分类" in first.text
        second = client.get("/dashboard")
        assert "账户权限" not in second.text


def test_avatar_upload_and_limits(admin_client):
    csrf = csrf_from(admin_client)
    upload = admin_client.post(
        "/api/profile/avatar",
        data={"csrf_token": csrf},
        files={"file": ("avatar.png", png_bytes((20, 40, 60)), "image/png")},
    )
    assert upload.status_code == 200, upload.text
    with db(admin_client.app.state.settings) as connection:
        avatar_path = connection.execute(
            "SELECT avatar_path FROM users WHERE id = 1"
        ).fetchone()["avatar_path"]
    assert avatar_path and avatar_path.startswith("uploads/avatars/")
    assert admin_client.get("/files/avatars/1").status_code == 200
    assert "/files/avatars/1" in admin_client.get("/dashboard").text

    oversized = admin_client.post(
        "/api/profile/avatar",
        data={"csrf_token": csrf},
        files={"file": ("too-wide.png", png_bytes(size=(5001, 1)), "image/png")},
    )
    assert oversized.status_code == 400


def test_superadmin_branding_and_icon(admin_client, artist_client):
    csrf = csrf_from(admin_client)
    upload = admin_client.post(
        "/api/settings/branding",
        data={
            "csrf_token": csrf,
            "brand_name": "TestFlow",
            "brand_tagline": "Test Team",
        },
        files={"file": ("brand.png", png_bytes((250, 120, 40)), "image/png")},
    )
    assert upload.status_code == 200, upload.text
    dashboard = admin_client.get("/dashboard")
    assert "TestFlow" in dashboard.text
    assert "Test Team" in dashboard.text
    assert "/branding/icon" in dashboard.text
    assert admin_client.get("/branding/icon").status_code == 200

    artist_csrf = csrf_from(artist_client)
    denied = artist_client.post(
        "/api/settings/branding",
        data={"csrf_token": artist_csrf, "brand_name": "Bad", "brand_tagline": "Bad"},
    )
    assert denied.status_code == 403

    reset = admin_client.post(
        "/api/settings/branding",
        data={
            "csrf_token": csrf,
            "brand_name": "RenFlow",
            "brand_tagline": "Ren'Py团队协作系统",
            "remove_icon": "1",
        },
    )
    assert reset.status_code == 200, reset.text


def test_login_footer_links_to_author_bilibili(admin_client):
    with TestClient(admin_client.app) as client:
        page = client.get("/login")
        assert page.status_code == 200
        assert 'href="https://space.bilibili.com/49314353"' in page.text
        assert "RenFlow" in page.text
        assert "NKocoka" in page.text


def test_permission_matrix_not_exposed(artist_client):
    page = artist_client.get("/team")
    assert page.status_code == 200
    assert "权限边界" not in page.text
    assert "角色矩阵" not in page.text
    assert "创建账户" not in page.text


def test_path_traversal_blocked(dev_client):
    response = dev_client.get("/builds/1/assets/../../renflow.db")
    assert response.status_code in {307, 400, 404}
    response2 = dev_client.get("/builds/1/assets/%2e%2e/%2e%2e/renflow.db")
    assert response2.status_code == 404
