# 部署指南

> Windows 便携版 EXE 的构建与运行见 [BUILD_WINDOWS.md](BUILD_WINDOWS.md)。

RenFlow 是一个单体 Python 应用：FastAPI 负责页面与 API，SQLite 保存结构化数据，本地目录保存资源与构建。它适合部署在一台小团队服务器、NAS 或云主机上。

## 1. Docker Compose（推荐）

```bash
git clone <your-repository-url> renflow
cd renflow
cp .env.example .env
```

编辑 `.env`，至少设置：

```dotenv
RENFLOW_ENV=production
RENFLOW_SECURE_COOKIES=1
```

> 如果暂时通过 `http://IP:8000` 访问，可先保持 `RENFLOW_SECURE_COOKIES=0`；接入 HTTPS 后立刻改为 `1` 并重启容器。

启动：

```bash
docker compose up -d --build
docker compose logs -f renflow
```

访问 `http://localhost:8000`，首次打开会进入 `/setup`，创建超级管理员账户。RenFlow 不提供默认演示账户。

更新：

```bash
docker compose pull || true
docker compose up -d --build
```

数据保存在命名卷 `renflow_data`。如果改成 bind mount（例如 `./data:/app/data`），需要确保容器内用户 UID `10001` 对宿主机目录可写：

```bash
sudo chown -R 10001:10001 ./data
```

## 2. 裸机 / VPS（systemd）

```bash
sudo useradd --system --create-home --shell /usr/sbin/nologin renflow
sudo mkdir -p /srv/renflow
sudo chown renflow:renflow /srv/renflow
sudo -u renflow git clone <your-repository-url> /srv/renflow/app
cd /srv/renflow/app
sudo -u renflow python3 -m venv .venv
sudo -u renflow .venv/bin/pip install -r requirements.txt
```

创建 `/etc/renflow.env`：

```dotenv
RENFLOW_ENV=production
RENFLOW_DATA_DIR=/srv/renflow/data
RENFLOW_SECURE_COOKIES=1
RENFLOW_TIMEZONE=Asia/Shanghai
RENFLOW_MAX_UPLOAD_MB=96
RENFLOW_MAX_BUILD_MB=512
```

创建 `/etc/systemd/system/renflow.service`：

```ini
[Unit]
Description=RenFlow
After=network.target

[Service]
Type=simple
User=renflow
Group=renflow
WorkingDirectory=/srv/renflow/app
EnvironmentFile=/etc/renflow.env
ExecStart=/srv/renflow/app/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips=127.0.0.1
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now renflow
sudo systemctl status renflow
```

首次启动会自动创建数据库与默认「演示项目」，并在浏览器中进入 `/setup` 创建超级管理员。初始化完成后 `/setup` 会关闭。

> 初始化前不要把实例暴露给不可信网络；第一个完成 `/setup` 的人将成为超级管理员。

## 3. 反向代理

### Nginx + HTTPS

```nginx
server {
    listen 80;
    server_name renflow.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name renflow.example.com;

    ssl_certificate     /etc/letsencrypt/live/renflow.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/renflow.example.com/privkey.pem;

    # Web 构建可能达到数百 MB
    client_max_body_size 600m;
    client_body_timeout 300s;
    proxy_read_timeout 300s;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Certbot：

```bash
sudo certbot --nginx -d renflow.example.com
```

### Caddy

```caddyfile
renflow.example.com {
    encode zstd gzip
    reverse_proxy 127.0.0.1:8000 {
        transport http {
            read_buffer 64KB
        }
    }
    request_body {
        max_size 600MB
    }
}
```

Caddy 会自动处理 HTTPS 证书与代理头。

### 代理注意事项

- 必须传递 `X-Forwarded-For` / `X-Forwarded-Proto`，并以 `--proxy-headers` 启动 uvicorn；
- 放行至少 600 MB 请求体，否则大构建上传会被代理直接拒绝；
- 不要用路径前缀（如 `/renflow/`）反向代理：构建与 iframe 资源使用根路径；
- 开启 HTTPS 后设置 `RENFLOW_SECURE_COOKIES=1`。

## 4. 上传体积与资源限制

| 配置 | 默认 | 说明 |
| --- | --- | --- |
| `RENFLOW_MAX_UPLOAD_MB` | 96 | 单份资源 |
| `RENFLOW_MAX_BUILD_MB` | 512 | Web 构建 ZIP |
| 解压总大小 | 2 GB | 代码中的硬上限 |
| ZIP 文件数量 | 12,000 | 代码中的硬上限 |

调整服务端限制时，同时调整反向代理的 `client_max_body_size`。

## 5. 备份与恢复

### 在线备份 SQLite

```bash
mkdir -p backups
sqlite3 data/renflow.db ".backup 'backups/renflow-$(date +%F-%H%M).db'"
```

### 完整备份（推荐停机或低峰期）

```bash
docker compose stop renflow
tar czf backups/renflow-data-$(date +%F).tar.gz data/
docker compose start renflow
```

或在裸机模式下：

```bash
sudo systemctl stop renflow
sudo tar czf /srv/renflow-backup-$(date +%F).tar.gz /srv/renflow/data
sudo systemctl start renflow
```

恢复时保持目录结构一致，并确保运行用户对 `data/` 有写权限。SQLite 的 WAL 文件应包含在备份中，或使用 `.backup` 命令导出一致性快照。

## 6. 健康检查与日志

```bash
curl -fsS http://127.0.0.1:8000/healthz
# {"status":"ok","app":"RenFlow","version":"0.1.0"}
```

Docker 镜像内置 `HEALTHCHECK`，检查同一端点。

日志默认输出到 stdout/stderr：

```bash
docker compose logs -f --tail=200 renflow
sudo journalctl -u renflow -f
```

## 7. 安全清单

- [ ] 在可信网络中完成 `/setup`，创建自定义超级管理员
- [ ] 使用 HTTPS，并启用 `RENFLOW_SECURE_COOKIES=1`
- [ ] 不将 `data/` 暴露为静态目录或 Web 根目录
- [ ] 反向代理设置上传体积上限与超时
- [ ] 定期备份 `data/` 与数据库
- [ ] 仅允许可信团队成员上传 Web 构建
- [ ] 在公网访问前阅读 [SECURITY.md](../SECURITY.md)
- [ ] 对服务器配置防火墙；SQLite 不需要单独开放数据库端口

## 8. 常见问题

**登录后立刻跳回登录页**

HTTPS 下 `RENFLOW_SECURE_COOKIES=1` 而实际访问是 HTTP，浏览器会拒收 Cookie。检查协议与配置是否一致。

**上传大构建返回 413**

同时调大 RenFlow 的 `RENFLOW_MAX_BUILD_MB` 与反向代理的 `client_max_body_size`。

**构建页面空白**

确认 ZIP 内包含 `index.html`，入口没有被拒绝；查看浏览器开发者工具 Console/Network。某些 Ren'Py 导出依赖特定响应头或额外文件，请保留完整导出目录。

**构建里无法保存进度**

部分浏览器会限制 sandbox iframe 的存储；可先用“新窗口打开”测试。构建与主应用同源策略见 SECURITY.md。

**多 worker 下偶发数据库锁**

SQLite 更适合单 worker。需要更高并发时优先迁移到 PostgreSQL，而不是盲目增加 workers。
