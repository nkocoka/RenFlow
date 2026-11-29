# RenFlow 架构说明

## 技术栈

| 层 | 选择 | 原因 |
| --- | --- | --- |
| Web | FastAPI + Starlette | 轻量、类型友好、易部署 |
| 模板 | Jinja2 + 原生 CSS/JS | 无前端构建链，开箱即跑，便于自托管 |
| 数据 | SQLite（WAL） | 单机团队规模足够，备份简单 |
| 文件 | 本地文件系统 | 资源与构建可控，无需对象存储起步 |
| 认证 | 数据库会话 + HttpOnly Cookie | 可撤销、可审计，无需额外服务 |
| 部署 | Uvicorn / Docker | 单进程即可运行 |

RenFlow 刻意保持「单体应用 + 本地文件」的简单形态。第一版的目标是让制作组可以`docker compose up` 就开始用，而不是先搭一套基础设施。

## 请求生命周期

```text
Browser
  │
  ├─ GET /login ──────────────► auth router
  │
  └─ Cookie: renflow_session
        │
        ▼
  load_auth middleware
   ├─ hash cookie token（SHA-256）
   ├─ 查询 sessions + users
   ├─ 载入 projects 与当前项目
   └─ request.state.auth = AuthContext(user, session, project, csrf)
        │
        ▼
  security_headers middleware
   ├─ nosniff / Referrer-Policy / Permissions-Policy
   ├─ 页面 CSP
   └─ 页面 X-Frame-Options
        │
        ▼
  route handler
   ├─ require_user / require_project
   ├─ require_permission(action)
   ├─ assert_csrf(...)
   ├─ SQL / 文件操作
   └─ Jinja 模板 或 JSONResponse
```

- 会话令牌只以 SHA-256 摘要保存在数据库中；Cookie 为 `HttpOnly`、`SameSite=Lax`，生产环境应开启 `Secure`。
- CSRF：JSON/上传类接口读取 `X-CSRF-Token`；普通表单使用隐藏字段 `csrf_token`。两者都与会话中的 token 做常量时间比较。
- 登录失败有进程内限流（默认 8 次 / 5 分钟 / IP+用户名）。
- 页面请求的 401 会重定向到登录页并保留 `next`；API 请求返回 JSON 错误。

## 初始化与默认项目

首次启动只创建一个默认项目「演示项目」（slug：`demo`），不创建用户。项目由 `app/project_template.py` 中的 `Ren'Py 标准制作模板 v1.1` 生成：

- 6 条主分支、18 个子任务；
- 所有账户由首次 `/setup` 创建的超级管理员管理；
- 后续项目创建同样套用该模板。

登录前访问 `/login` 会跳转到 `/setup`。初始化完成后 `/setup` 自动关闭。

## 数据模型

```text
users ──< sessions
  │
  ├──< resources ──< resource_versions
  │         │
  │         ├──< comments   (target_type = resource)
  │         └──< ratings    (target_type = resource)
  │
  ├──< builds
  │     ├──< comments       (target_type = build)
  │     └──< ratings        (target_type = build)
  │
  ├──< activities
  │
projects ──< workflow_nodes (self-referencing tree)
  │
  └──< resources / builds / activities
```

`comments` 与 `ratings` 使用 `target_type + target_id` 的多态关联，便于未来扩展到项目级评论或里程碑反馈。

### 版本不可变

- `resource_versions` 只追加，不覆盖；
- 最新版本由 `created_at DESC, id DESC` 决定；
- 删除资源是软删除（`resources.is_deleted = 1`），版本文件仍保留，便于审计与恢复；
- 版本号在单个资源内唯一。

### 活动记录

`activities` 是面向制作组的轻量审计流：

- 谁上传了哪个版本；
- 谁在什么时间评分/评论；
- 构建发布与状态变化；
- 进度树节点调整；
- 账户与项目设置变更。

Dashboard 动态、通知弹层都读取同一份记录。

## 角色与权限

能力矩阵定义在 `app/permissions.py`，是模板与 API 的单一事实来源：

```python
ROLE_GRANTS = {
    "super_admin": {"view", "rate", "comment", "upload_resource", ...},
    "producer":    {"view", "rate", "comment", "upload_resource", "manage_resource", "manage_workflow", "manage_branches", ...},
    "artist":      {"view", "rate", "comment", "upload_resource", "update_workflow"},
    "writer":      {"view", "rate", "comment", "upload_resource", "update_workflow"},
    "programmer":  {"view", "rate", "comment", "upload_resource", "upload_build", "manage_build", "update_workflow"},
    "audio":       {"view", "rate", "comment", "upload_resource", "update_workflow"},
}
```

API 端始终调用 `require_permission(...)`；UI 只是根据 `auth.can(...)` 隐藏入口。内容角色上传时还会校验分类白名单，非管理员只能更新分配给自己角色的子任务。因此直接构造请求也无法越权。

## 进度树与加权进度

工作流节点存储在 `workflow_nodes`：

- `parent_id` 构建任意深度树；
- 子任务节点的 `progress` 是实际录入值；
- 父节点的 `progress_calc` 由子节点按 `weight` 加权平均；
- 项目整体进度由所有叶子的 `progress × weight` 汇总，而不是重复计算父节点；
- `status` 为 `done / active / planned / blocked`，决定节点视觉与统计；
- `color` 控制分支颜色，构建页面中的竖向 dendrogram；
- 制作人可编排分支内节点并新增/删除主分支，超级管理员保留系统级覆盖；其他角色只能更新自己负责的子任务；
- 进度树顶部与分支展示按分类统计的「现有资产」数量；任务明细保留进度输入，看板整体进度仍由子任务权重计算。

布局在 `app/tree.py`：

1. 深度优先收集叶子，按横向空间均匀分配 x 坐标；
2. 父节点 x = 子节点 x 的平均值；
3. y = 根节点 48px + 深度 × 116px；
4. 用正交折线连接父/子，形成树状图；
5. 模板输出 SVG，节点可点击进入详情/编辑器。

这个算法对任意数量分支和深度都可工作，并保持「根在顶部、叶子在底部、分支线正交」的参考图风格。

## 文件上传

### 资源文件

- 写入 `data/uploads/<category>/<uuid>.<ext>`；
- 分类目录：`characters`、`backgrounds`、`cg`、`scripts`、`audio`、`sfx`、`ui`、`engine`、`misc`；
- 文件名、MIME、大小、上传者写入 `resource_versions`；
- 下载通过 `/files/versions/{version_id}`，需要登录；
- 仅图片、音频、视频、PDF、纯文本允许 inline 展示；其他类型强制附件下载；
- 上传类型采用白名单，禁止 HTML/SVG 等主动内容。

### Web 构建

- 只接受 `.zip`；
- 逐条检查 ZIP entry：绝对路径、`..`、盘符、符号链接、解压总大小、文件数量；
- 解压到 `data/builds/<generated>/`；
- 寻找层级最浅的 `index.html` 作为入口；
- 通过 `/builds/{id}/assets/{path}` 提供资源，路径解析必须落在构建根目录；
- 构建页面与资源附带 COOP/COEP 与 CORP 头，尽量满足 WebAssembly/SharedArrayBuffer 的跨源隔离要求；
- 试玩页置于 `sandbox` iframe 中。

## 构建试玩的安全边界

当前版本为了兼容 Ren'Py Web 保存、资源请求等行为，构建 iframe 同时启用了 `allow-scripts` 与 `allow-same-origin`。这意味着构建与主应用同源，**只应上传团队内部可信构建**。这不是多租户级隔离。

下一步的改进方向：使用独立域名/端口/容器运行构建内容，主应用只签发短时访问令牌，彻底切断构建对主应用同源会话的访问。

## 目录与扩展点

| 需求 | 扩展点 |
| --- | --- |
| 新增页面 | `app/routes/*.py` + `app/templates/*.html` |
| 新增角色/能力 | `app/permissions.py`、`ROLE_META` |
| 数据库迁移 | `app/database.py`，建议引入 Alembic 后使用迁移脚本 |
| 通知渠道 | `log_activity()` 后增加事件分发 |
| 对象存储 | `app/uploads.py` 抽象存储接口 |
| PostgreSQL | 将 `database.py` 的 SQLite 访问替换为 SQLAlchemy/Repository |

## 性能与并发

- SQLite 开启 WAL 与 busy timeout；适合中小团队。
- 单 uvicorn worker 是默认推荐配置。
- 上传与 ZIP 解压是同步文件操作，构建较大时会占用一个请求线程；后续可移入后台任务队列。
- 进度树在每次页面加载时重新计算；当前节点量级下开销可以忽略。
