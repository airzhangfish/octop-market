# 服务器部署说明（Docker 离线镜像）

本目录用于在 Linux 服务器上直接运行已发布的镜像，**无需在服务器上安装 Python 或构建源码**。镜像已发布到 GitHub Container Registry：

```text
ghcr.io/airzhangfish/octop-market:1.0.3b2
```

服务器能访问 `ghcr.io` 时直接 `docker compose pull`；纯内网环境则使用随项目提供的离线镜像包 `octop-market_1.0.3b2_linux-amd64.tar.gz`（与 GHCR 同 tag，`docker load -i` 后用法完全一致）。

相关文档：项目首页 [README.md](../README.md) · 中文完整文档 [docs/README_CN.md](../docs/README_CN.md) · English guide [docs/README_EN.md](../docs/README_EN.md)。

部署时把**整个 `octop-market` 项目文件夹**解压到服务器，然后在 `deploy/` 目录执行 `docker compose up -d`。`deploy/docker-compose.yml` 中容器内 `/data` 映射到相对路径 `../data`，即项目根目录下的 `octop-market/data`，解压后即可直接沿用其中预置的数据。

## 文件清单

| 文件 / 目录 | 说明 |
| --- | --- |
| `octop-market_1.0.3b2_linux-amd64.tar.gz` | 离线镜像包（linux/amd64，约 58 MB，含 vim，tag 为 `ghcr.io/airzhangfish/octop-market:1.0.3b2`，与 GHCR 发布镜像一致） |
| `docker-compose.yml` | 服务器端编排文件（只引用 `ghcr.io/airzhangfish/octop-market:1.0.3b2`，不构建；`../data:/data`） |
| `README.md` | 本说明 |
| `../data/` | 项目数据目录（对应容器内 `/data`），已预置当前数据库、安装包与会话密钥 |

## 一、服务器要求

- Linux x86_64，已安装 Docker（20.10+；有 `docker compose` 插件或 `docker-compose` 均可）
- 放行入站端口 `9000`（或自定义宿主机端口）
- 项目 `data/` 目录对 uid/gid 1000 可写

## 二、部署步骤

```bash
# 1. 把整个 octop-market 项目文件夹解压到服务器，例如 /opt/octop-market
#    目录结构应包含：/opt/octop-market/deploy/docker-compose.yml 与 /opt/octop-market/data/

# 2. 修正数据目录属主（容器以 uid 1000 的 market 用户运行）
sudo chown -R 1000:1000 /opt/octop-market/data

# 3. 进入 deploy 目录
cd /opt/octop-market/deploy

# 4. 准备镜像（二选一）
# 4a. 在线拉取 GHCR 镜像（服务器可访问 ghcr.io）
docker compose pull
docker images | grep octop-market          # 应看到 ghcr.io/airzhangfish/octop-market   1.0.3b2

# 4b. 纯内网离线导入（docker load 直接支持 .tar.gz，导入后 tag 与 4a 相同）
docker load -i octop-market_1.0.3b2_linux-amd64.tar.gz
docker images | grep octop-market          # 应看到 ghcr.io/airzhangfish/octop-market   1.0.3b2

# 5. 启动（若 data/ 为空，会自动初始化数据库与演示数据）
ADMIN_PASSWORD='换成你的强密码' docker compose up -d
# 若服务器只有旧版 compose：ADMIN_PASSWORD='...' docker-compose up -d

# 6. 查看状态与日志
docker compose ps                          # STATUS 应为 healthy
docker compose logs -f --tail=50

# 7. 验证
curl http://127.0.0.1:9000/healthz         # {"status":"ok",...}
```

启动后访问：

- 后台管理：`http://<服务器IP>:9000/admin`（账号无，直接输入管理员密码；默认 `admin123` 或启动时传入的 `ADMIN_PASSWORD`）
- 公开门面：`http://<服务器IP>:9000/`

> `ADMIN_PASSWORD` 只在**第一次初始化空数据库**时写入。`data/market.db` 已存在后再改这个变量不会改密码，请到后台「系统设置」修改，或先移走 `data/` 目录再初始化。
> `docker compose` 的相对路径以 `docker-compose.yml` 所在目录（`deploy/`）为基准，因此无论在项目根目录用 `-f deploy/docker-compose.yml` 还是进入 `deploy/` 直接运行，`../data` 都指向项目下的 `data/`。

## 三、数据目录结构与备份

`octop-market/data/`（对应容器内 `/data`）包含：

- `market.db`：SQLite 数据库（技能、技能集、插件、专家、榜单、系统设置、管理员密码哈希）
- `packages/`：所有上传/生成的安装包 ZIP
- `secret.key`：会话密钥（删除后所有管理员需重新登录）

备份（直接压缩项目 `data/` 目录，无需进入容器）：

```bash
tar czf /opt/octop-market-backup-$(date +%F).tar.gz -C /opt/octop-market data
```

恢复：先停服务，替换 `data/` 目录并修正属主：

```bash
cd /opt/octop-market/deploy && docker compose down
sudo rm -rf /opt/octop-market/data
sudo tar xzf /opt/octop-market-backup-YYYY-MM-DD.tar.gz -C /opt/octop-market
sudo chown -R 1000:1000 /opt/octop-market/data
docker compose up -d
```

> 目录挂载时属主必须为 `1000:1000`（容器内运行用户），否则容器启动会因无法创建/写入 `market.db`、`secret.key` 而报错。
> 若 SELinux 为 enforcing，可给目录加标签：`sudo chcon -Rt svirt_sandbox_file_t /opt/octop-market/data`。

## 四、自选端口与常用操作

```bash
# 改宿主机端口（例如 9100）
sed -i 's/"9000:9000"/"9100:9000"/' docker-compose.yml
docker compose up -d

# 停止 / 重启 / 更新镜像
docker compose down
docker compose restart
# 在线更新：拉取新 tag 后重建容器（需先改 docker-compose.yml 中的版本号）
docker compose pull && docker compose up -d
# 离线更新：导入新离线包后重建容器
docker load -i octop-market_新版本.tar.gz && docker compose up -d

# 手动等价启动命令（在项目根目录执行，不使用 compose 时）
docker pull ghcr.io/airzhangfish/octop-market:1.0.3b2
docker run -d --name octop-market --restart unless-stopped \
  -p 9000:9000 \
  -v "$(pwd)/data:/data" \
  -e ADMIN_PASSWORD='强密码' \
  ghcr.io/airzhangfish/octop-market:1.0.3b2
```

## 五、接入 Octop

在运行 Octop 的机器上写入环境变量并重启 Octop（主机名、端口换成实际值）：

```bash
SKILL_MARKET_ORIGIN=http://<服务器IP>:9000
SKILLSET_ORIGIN=http://<服务器IP>:9000
OCTOP_PORTAL_ORIGIN=http://<服务器IP>:9000
OCTOP_MARKET_REMOTE_ORIGIN=http://<服务器IP>:9000
```

若 Octop 使用的主机名与浏览器访问后台时不同，请登录后台「系统设置 → 对外源站地址」填入 `http://<服务器IP>:9000`，确保目录中的 `download_url` 与之一致。

## 六、其他架构 / 重新构建

- 本离线包为 **linux/amd64**。若服务器是 ARM64，请在有 Docker 的机器上（x86 可开启 buildx 模拟）于源码目录重新构建，并打上与 GHCR 相同的镜像名：
  ```bash
  docker buildx build --platform linux/arm64 -t ghcr.io/airzhangfish/octop-market:1.0.3b2 --load .
  docker save ghcr.io/airzhangfish/octop-market:1.0.3b2 | gzip > deploy/octop-market_1.0.3b2_linux-arm64.tar.gz
  ```
  如需让 GHCR 同时提供多架构镜像，可在具备 buildx 的机器上 `docker buildx build --platform linux/amd64,linux/arm64 -t ghcr.io/airzhangfish/octop-market:1.0.3b2 --push .`。
- 源码目录下带 `Dockerfile` 与 `docker-compose.yml`，联网机器可直接 `docker compose up -d --build`（本地构建会打上与 GHCR 相同的 tag `ghcr.io/airzhangfish/octop-market:1.0.3b2`）。
- 容器以非 root 用户 `market`（uid/gid 1000）运行，使用 gunicorn 单进程 8 线程承载（避免 SQLite 多进程写入争锁），内置健康检查 `GET /healthz`，并预装 `vim` 便于进入容器修改文件（`docker exec -it octop-market vim /app/config.py`；`/app` 对 market 用户可写，修改后需 `docker restart octop-market` 生效；注意代码改动只存在于当前容器，重建容器会丢失，业务数据请保存在项目 `data/` 目录）。
- 系统名称可在后台「系统设置」中修改（后台登录页、侧边栏、门面页同步生效）；也可在首次启动时通过 `-e MARKET_SYSTEM_NAME='XX公司私有市场'` 设定初始名称（最长 60 字符）。
