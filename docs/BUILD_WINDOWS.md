# Windows EXE 构建与运行

RenFlow 可以作为单文件 Windows 程序运行：`RenFlow.exe` 内打包了 Python 运行时、FastAPI、模板、样式与字体，不需要目标机器预装 Python。

## 构建

要求：

- Windows x64
- Python 3.11+
- 能够安装 `requirements.txt` 中的依赖

在仓库根目录执行：

```powershell
python -m pip install --disable-pip-version-check -r requirements.txt pyinstaller
python -m PyInstaller --clean --noconfirm renflow.spec
```

也可以使用脚本：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build_exe.ps1
```

输出：

```text
dist/RenFlow.exe
```

构建配置说明：

- `renflow.spec`：PyInstaller 单文件配置
- `run_renflow.py`：程序入口，负责选择端口、创建数据目录、启动本地服务、打开浏览器
- `renflow_version_info.txt`：Windows 文件属性
- `app/static/img/renflow.ico`：EXE 图标

## 首次运行

双击 `RenFlow.exe`。程序会在 EXE 同级创建：

```text
RenFlow.exe
data/
├── renflow.db
├── uploads/
└── builds/
```

随后默认浏览器会打开 `http://127.0.0.1:8000`，服务默认监听 `0.0.0.0:8000`，同一局域网内可通过本机 IP 访问。首次运行时进入 `/setup`，创建超级管理员账户。

如果 8000 端口被占用，程序会自动寻找后续可用端口，并在控制台输出实际地址。

## 数据与备份

`data/` 是完整的运行数据目录：

- `renflow.db`：账户、项目、任务、评论、评分与构建记录
- `uploads/`：资源文件与历史版本
- `builds/`：Ren'Py Web 构建

备份时停止程序，复制整个 `data/` 即可。恢复到新机器时，把 `RenFlow.exe` 与 `data/` 放在同一目录。

删除 `data/` 后重新启动，会回到“创建超级管理员”的首次运行状态。

## 命令行参数

```powershell
.\RenFlow.exe --port 8123
.\RenFlow.exe --no-browser
.\RenFlow.exe --data-dir D:\RenFlowData
.\RenFlow.exe --host 0.0.0.0 --port 8000
```

| 参数 | 说明 |
| --- | --- |
| `--host` | 绑定地址，默认 `0.0.0.0`；使用 `127.0.0.1` 可限制为本机 |
| `--port` | 首选端口，默认 `8000`；被占用时自动递增 |
| `--data-dir` | 自定义数据目录 |
| `--no-browser` | 不自动打开浏览器 |
| `--log-level` | 日志级别 |
| `--restart-time` | 每天强制重启时间，默认 `00:00`，格式 `HH:MM` |
| `--no-supervisor` | 不启用看门狗与自动重启，仅用于调试 |

## 停止

关闭控制台窗口或按 `Ctrl+C` 停止服务。浏览器页面本身不包含停止按钮。

## 自动重启

启动器会保留一个监督进程：

- 每天 `00:00` 强制重启工作进程
- 健康检查连续失败后自动重启
- Windows QuickEdit 默认关闭，避免在 CMD 中误选文本导致服务暂停

## 注意

- EXE 默认监听全部网卡，便于局域网访问；首次启动后请立即完成 `/setup` 创建超级管理员。
- 如只需本机使用，启动时加 `--host 127.0.0.1`，避免把服务暴露到局域网。
- 未进行代码签名的 EXE 可能触发 Windows SmartScreen；这是未签名构建的正常行为。
- PyInstaller 单文件程序首次启动需要解压运行时，可能比源码启动慢几秒。
- 升级 EXE 时保留原 `data/` 目录即可保留数据。
