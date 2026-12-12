# RenFlow
<p align="center">
  <img src="app/static/img/favicon.svg" width="128" alt="RenFlow Logo">
</p>

RenFlow 是一个面向 Ren'Py 视觉小说团队的开源 Web 协作系统，提供资源版本管理、Web 构建试玩、开发进度看板和团队协作。它不替代 Git/GitLab 的代码仓库功能，而是把制作组每天需要查看和确认的内容集中在一个项目视图中。

**Copyright © 2026 NKocoka**

- 技术栈：Python · FastAPI · SQLite · Jinja2 · 原生 CSS/JS
- 部署方式：Windows EXE / 单机 / Docker / 反向代理
- 当前版本：**v0.2.0**
- 默认项目：**演示项目**（slug：`demo`，Ren'Py 标准制作模板）

![RenFlow 看板](docs/screenshots/dashboard.png)

## 功能

| 模块 | 能力 |
| --- | --- |
| 资源与版本 | 资源上传、版本号、变更记录、历史下载、图片版本对比 |
| 评价与讨论 | 5 星评分、评分统计、评论 |
| Web 构建 | 上传 Ren'Py Web ZIP、构建校验、浏览器内运行、构建版本自定义 |
| 看板 | 整体进度、项目阶段、资源/构建/评分指标、活动记录；制作人可设置项目背景 |
| 进度树 | 竖向树状工作流、资产统计、主分支结构与子任务新增；主分支与子任务由制作人管理 |
| 团队 | 成员目录、账户创建、账户配置、密码重置、停用/删除账户、自定义头像；支持制作人、美术、文案、程序、音频 |
| 首次登录 | 新账户首次登录时展示角色权限、可上传目录与可用功能 |
| 品牌 | 超级管理员可在设置中修改左上角名称、副标题与图标 |
| 项目 | 超级管理员创建、切换和永久删除项目；删除时级联清理资源、构建与上传文件 |
| 搜索 | 项目内搜索资源、构建和任务 |
| 安全 | 会话认证、CSRF、密码哈希、上传白名单、ZIP 路径安全检查、CSP 等 |

## 首次启动

RenFlow 不预置演示账户。第一次访问会进入初始化页，要求创建唯一的超级管理员：

1. 安装依赖并启动服务；
2. 打开 <http://127.0.0.1:8000>（同一局域网内也可使用 `http://<本机IP>:8000`）；
3. 在初始化页填写显示名称、邮箱、账户名和密码；
4. 密码至少 10 位，并同时包含字母和数字；
5. 创建完成后进入看板。
6. 若需要自定义IP及端口，可使用`--host [IP] --port [Port]`参数，同时EXE也可以使用这两个参数启动。

初始化后，系统会创建默认项目 **演示项目**（slug：`demo`），并套用 `Ren'Py 标准制作模板 v1.1`。后续账户由超级管理员在「团队」中创建。

![首次初始化](docs/screenshots/setup.png)

## 快速开始

要求 Python 3.11+。

```bash
git clone <your-repository-url> renflow
cd renflow

python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
# 默认监听 0.0.0.0:8000，可被同一局域网访问
python -m app
```

需要热重载或直接使用 uvicorn 时，显式指定监听地址：

```bash
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

如只允许本机访问，使用 `--host 127.0.0.1`。

也可以直接使用 CLI：

```bash
python -m app --port 8000
# 自定义监听地址
python -m app --host 127.0.0.1 --port 8123
# 或
pip install -e .
renflow --port 8000
```

### 自动重启与看门狗

官方启动入口（`python -m app`、`python run_renflow.py` 与 `RenFlow.exe`）现在默认启动一个轻量监督进程：

- 每天 **00:00** 强制重启工作进程
- 每 10 秒检查一次 `/healthz`
- 连续检测失败约 40 秒后判定卡死，强制重启
- 自动关闭 Windows 控制台的 QuickEdit 选择模式，避免误点控制台后服务被暂停
- 工作进程退出后自动重新拉起

可通过命令行自定义重启时间：

```bash
python -m app --restart-time 03:30
python run_renflow.py --restart-time 03:30
```

需要临时关闭监督进程（仅调试用）：

```bash
python -m app --no-supervisor
python run_renflow.py --no-supervisor
```

直接使用 `uvicorn app.main:app` 不会包含这层监督。

### Windows EXE

仓库包含 PyInstaller 打包配置。构建完成后会得到单文件程序 `dist/RenFlow.exe`：

```bash
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --clean --noconfirm renflow.spec
```

或直接运行：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build_exe.ps1
```

双击 `RenFlow.exe` 后会在当前目录启动本地服务并打开浏览器。**首次运行**自动创建：

```text
RenFlow.exe
data/
├── renflow.db
├── uploads/
└── builds/
```

数据目录位于 EXE 同级，便于便携使用和备份。若 EXE 所在目录不可写，可指定数据目录：

```powershell
.\RenFlow.exe --data-dir D:\RenFlowData
```

其他参数：`--port 8123`、`--no-browser`。程序未做代码签名，Windows SmartScreen 可能提示；详细说明见 [docs/BUILD_WINDOWS.md](docs/BUILD_WINDOWS.md)。

### 默认项目与模板

演示项目使用如下制作模板：

- **预制作**：项目初始化、设定文档、资源清单
- **脚本**：章节脚本、分支结构、文本校对
- **视觉资产**：角色立绘、表情差分、背景与 UI
- **音频**：BGM、音效、配音
- **工程与构建**：Ren'Py 工程、存档与设置、Web 构建
- **测试与发布**：分支测试、回归测试、发布包

模板节点默认为未开始状态。制作人与超级管理员可调整节点、权重和日期；其他角色可更新分配给自己的子任务。后续新建项目会复用此模板。模板定义位于 `app/project_template.py`。

## 截图

| 工作流进度树 | 登录 |
| --- | --- |
| ![工作流](docs/screenshots/workflow.png) | ![登录](docs/screenshots/login.png) |

## 使用说明

### 资源版本

1. 进入「资源库」→「上传新资源」。
2. 填写名称、自定义版本号、分类、版本说明并选择文件。分类选项会按账户角色过滤，文件进入对应内容目录；美术与程序都可以上传并维护 UI 资源。
3. 新版本通过资源详情页的「新版本」上传；历史版本保留并可下载。
4. 图片资源可在「版本对比」中拖动分割线查看差异。

支持图片、PDF、文本、Markdown、音频、视频、PSD/PSB、CLIP、压缩包和 Ren'Py 脚本等类型；音频与视频可在资源详情内直接预览。资源上传默认上限 96 MB，可通过环境变量调整。

### 构建版本

1. 使用 Ren'Py 导出 Web 构建，确保 ZIP 内包含 `index.html`。
2. 进入「构建」→「上传 Web 构建」。
3. **构建版本**由上传者自行填写，例如 `0.1.0`、`0.2-beta`；页面统一以「构建版本：0.1.0」形式显示。
4. 上传完成后可在线启动试玩；系统会校验 ZIP 路径、符号链接、解压体积和入口文件。
5. Ren'Py Web 构建所需资源通过登录保护的 `/builds/{id}/assets/` 路径提供，并发送 COOP/COEP/CORP 头。

默认项目不附带任何构建包。需要从磁盘导入构建时：

```bash
python scripts/import_build.py path/to/Your_Project-web.zip \
  --project demo --version 0.2.0 --name "Your Project Web Build"
```

### 账号与项目

- 第一个访问者通过 `/setup` 创建超级管理员。
- 超级管理员在「团队」中创建和配置账户。
- 项目的创建、资料修改和阶段推进由超级管理员完成。

## 配置

环境变量可通过 `.env`、系统环境变量或 Docker Compose 设置。

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `RENFLOW_ENV` | `development` | `production` 关闭 API 文档输出 |
| `RENFLOW_DATA_DIR` | `./data` | SQLite、上传文件与构建目录 |
| `RENFLOW_SECURE_COOKIES` | `0` | HTTPS 下设为 `1` |
| `RENFLOW_SESSION_DAYS` | `14` | 会话有效期 |
| `RENFLOW_TIMEZONE` | `Asia/Shanghai` | 界面日期时区 |
| `RENFLOW_SERVER_NAME` | 主机名 | 侧边栏显示的服务器名称 |
| `RENFLOW_MAX_UPLOAD_MB` | `96` | 单个资源上限 |
| `RENFLOW_MAX_BUILD_MB` | `512` | Web 构建 ZIP 上限 |
| `RENFLOW_WORKERS` | `1` | Docker 中 Uvicorn worker 数 |

## Docker

```bash
cp .env.example .env
docker compose up -d --build
```

打开 <http://localhost:8000>，完成 `/setup` 初始化。数据库、上传文件和构建持久化在命名卷 `renflow_data`。

生产环境请使用 HTTPS，并设置 `RENFLOW_SECURE_COOKIES=1`。详细部署与反向代理配置见 [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)。

## 数据与备份

```text
data/
├── renflow.db
├── uploads/
└── builds/
```

推荐使用 SQLite 在线备份：

```bash
sqlite3 data/renflow.db ".backup 'backup-$(date +%F).db'"
tar czf renflow-data-$(date +%F).tar.gz data/
```

也可以停止服务后复制整个 `data/`。升级前请先备份。

## 开发

```text
app/
├── main.py              # FastAPI 应用、中间件与异常处理
├── config.py            # 环境配置
├── database.py          # SQLite schema
├── security.py          # 密码、会话、CSRF、登录限流
├── permissions.py       # 服务端能力矩阵
├── project_template.py  # Ren'Py 标准制作模板
├── services.py          # 领域查询
├── tree.py              # 进度树权重与 SVG 布局
├── uploads.py           # 文件保存与 ZIP 安全解压
├── seed.py              # 默认演示项目
├── routes/              # 页面与 JSON API
├── templates/           # Jinja2 页面
└── static/              # CSS、JS、字体、图标
docs/                    # 架构、部署、截图
tests/                   # 端到端测试
run_renflow.py           # 本地启动器 / EXE 入口
renflow.spec             # PyInstaller 打包配置
AUTHORS.md               # 项目署名
LICENSE                  # MIT 许可证
```

```bash
pip install pytest httpx
python -m pytest
python -m ruff check app tests
```

架构细节：[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 设计规范

- **字体**：思源黑体（Source Han Sans）为主，得意黑（Smiley Sans）用于品牌字和数字辅助。
- **图标**：RenFlow 自有 SVG 流程图标（三条流动色块）。
- **界面**：低饱和度中性色、网格、等宽标签、清晰的数据层级；不使用叙事性宣传文案。
- **命名**：「看板」（Dashboard）、「构建」（Build）、「试玩」（Play）为固定界面词汇。

## 安全边界

- 首次启动必须在可信环境中完成 `/setup`，完成后 `/setup` 自动关闭。
- Web 构建在同源 sandbox iframe 中运行。只允许程序账户上传团队内部可信构建；恶意构建可能访问同源资源。
- 资源文件不会作为 HTML 执行；上传类型使用白名单。
- 没有公开注册入口；账户由超级管理员创建。

更多信息见 [SECURITY.md](SECURITY.md)。

## 已知限制

- 版本对比目前针对图片资源；未提供任意二进制 diff。
- Web 构建与主应用同源运行，尚未实现独立构建域名/进程隔离。
- SQLite 与本地文件适合单机部署；多实例水平扩展需要 PostgreSQL 与对象存储。
- 不包含邮件邀请、SSO、MFA、实时协作。

## Roadmap

- [ ] 独立构建域名与强隔离
- [ ] 资源依赖关系与引用位置
- [ ] 音频波形与视频缩略图
- [ ] 里程碑日历与发布管理
- [ ] PostgreSQL / S3 存储
- [ ] 通知集成与审计导出

## 第三方资源

- Source Han Sans CN © Adobe，SIL Open Font License 1.1。
- Smiley Sans © atelier-anchor，SIL Open Font License 1.1。
- 字体许可文本随字体文件位于 `app/static/fonts/`。

## License

Copyright © 2026 NKocoka. Licensed under the MIT License. 详见 [LICENSE](LICENSE) 与 [AUTHORS.md](AUTHORS.md)。
