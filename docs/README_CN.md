# Octop 自建市场（技能市场 · 插件市场 · 专家市场）

> 简明版（含界面截图）：[项目首页 README](../README.md) · English: [README_EN.md](README_EN.md)

一个可内网自托管的 Octop 市场服务：**Python + Flask + SQLite + 原生 HTML/CSS/JS**，同时提供  
Octop 进程直接调用的只读 API 与一个功能完整的中文后台管理界面。

- 对外接口严格遵循 Octop 协议：技能搜索、六大榜单、技能包下载、技能集分页列表/详情/压缩包、专家中心 `/api/experts/hub` 卡片与详情、插件目录、专家目录、安装包下载
- 后台管理：技能 / 技能集 / 插件 / 专家的增删改查、统一分类、ZIP 上传与合法性校验、JSON 目录批量导入、系统名称与源站配置、密码修改
- 数据全部落在本地：`data/market.db`（SQLite）+ `data/packages/`（安装包）
- 首次启动自动生成演示数据（10 个技能、3 个技能集、6 个插件、5 个专家 + 3 张技能集同名专家卡片），附带的安装包均符合 Octop 校验规则，开箱即可联调

---

## 1. 快速开始

环境要求：Python 3.9+（已在 Python 3.13 验证）。

```bash
cd octop-market
python -m pip install -r requirements.txt
python app.py
```

启动后：

| 地址                            | 说明                                      |
| ----------------------------- | --------------------------------------- |
| `http://<服务器IP>:9000/`        | 公开市场门面（浏览技能 / 插件 / 专家）                  |
| `http://<服务器IP>:9000/admin`   | 后台管理界面（默认密码 `admin123`，请登录后立即在「系统设置」修改） |
| `http://<服务器IP>:9000/healthz` | 健康检查                                    |

门面页标签从左到右为「专家市场、技能市场、技能包市场、插件市场」；点击任一市场条目的标题即可弹出该条目的详细信息（简介、设定/描述、标签、配套技能、下载等）。
Windows 可直接双击 `run.bat`；Linux/macOS 可执行 `bash run.sh`。

### 环境变量

| 变量                | 默认值        | 说明                                 |
| ----------------- | ---------- | ---------------------------------- |
| `MARKET_HOST`     | `0.0.0.0`  | 监听地址                               |
| `MARKET_PORT`     | `9000`     | 监听端口                               |
| `MARKET_DATA_DIR` | `./data`   | 数据目录（SQLite 与安装包）                  |
| `ADMIN_PASSWORD`  | `admin123` | **仅首次初始化数据库时**写入的管理员密码             |
| `MARKET_SYSTEM_NAME` | `Octop 私有市场` | 系统名称初始值（最长 60 字符）；后台「系统设置」可随时修改并覆盖 |
| `SECRET_KEY`      | 自动生成       | 会话密钥；留空时自动生成并保存到 `data/secret.key` |

---

## 2. 接入 Octop

在运行 `octop run` 的机器上，将下面四个变量写入 `~/.octop/env`（或 systemd 的 `Environment=`），然后重启 Octop。  
把 `market.internal:9000` 换成实际部署的「主机:端口」：

```bash
SKILL_MARKET_ORIGIN=http://market.internal:9000
SKILLSET_ORIGIN=http://market.internal:9000
OCTOP_PORTAL_ORIGIN=http://market.internal:9000
OCTOP_MARKET_REMOTE_ORIGIN=http://market.internal:9000
```

> 只写协议、主机和端口，不要带路径。后台「概览 / 系统设置」页会根据当前访问地址生成这四行，可一键复制。  
> 若 Octop 访问市场使用的主机名与你在后台访问时不同（例如 `127.0.0.1` 与 `market.internal`），  
> 请到「系统设置 → 对外源站地址」填入 `http://market.internal:9000`，这样目录里的 `download_url`  
> 才会与 `OCTOP_MARKET_REMOTE_ORIGIN` 完全一致。

---

## 3. 对外接口一览（均无需登录态）

### 3.1 技能市场（`SKILL_MARKET_ORIGIN`）

| 方法  | 路径                                  | 返回                                                                                                    |
| --- | ----------------------------------- | ----------------------------------------------------------------------------------------------------- |
| GET | `/api/v1/search?q=&limit=`          | `{"results":[Skill...]}`，`limit` 自动收敛到 1–100                                                          |
| GET | `/api/v1/showcase/{kind}`           | `{"section","total","skills":[...]}`，`kind ∈ hot / featured / newest / recommended / trending / paid` |
| GET | `/api/v1/download?slug=`            | ZIP 安装包（根目录或唯一顶层目录含 `SKILL.md`）；不存在返回 404                                                             |

**技能对象字段**：`slug`（必填）、`displayName`、`name`、`summary`、`description`、`version`、`description_zh`、  
`iconUrl`（未设置时自动指向本站可访问的 `/icons/skills/{slug}.svg` 字母头像）、`downloads`、`installs`、`stars`、  
`category`、`labels`。

**榜单规则**：后台写死「热门(`hot`)、精选(`featured`)、最新(`newest`)、推荐(`recommended`)」四个榜单并写入每个技能；  
Octop 额外请求的 `trending` 按 installs、`paid` 按 downloads 自动兜底，保证接口始终可用。

### 3.2 技能集与专家中心（`SKILLSET_ORIGIN`）

| 方法   | 路径                                       | 返回                                                                                              |
| ---- | ---------------------------------------- | ----------------------------------------------------------------------------------------------- |
| GET  | `/api/v1/skillsets?page=&pageSize=`      | 全量分页列表 `{"skillSets":[Skillset...],"total","page","pageSize","scenes"}`，Octop 按 100/页拉取后用来过滤专家卡片         |
| GET  | `/api/v1/skillsets/{slug}`               | 技能集详情 JSON；有 `skillSlugs` 时返回该字段，否则省略（Octop 会转而下载压缩包）                                             |
| GET  | `/api/v1/skillsets/{slug}/download`      | 技能集 ZIP，含 `manifest.json`（`skillSlugs` / `skillSets[].skillSlugs`）与工作流说明 `skillsets/{slug}.md`    |
| GET  | `/api/experts/hub?q=&scene=&skillset=1`  | 专家中心卡片 `{"items":[ExpertHubCard...],"scenes":[...]}`，字段与 Octop `GET /api/experts/hub` 完全一致      |
| GET  | `/api/experts/hub/{slug}`                | 专家卡片详情：卡片字段 + `content`（`{zh,en}`）+ `quick_prompts`                                                |
| POST | `/api/experts/hub/{slug}/install`        | 返回 501：安装（创建智能体）是 Octop 运行时行为，市场只提供目录与安装包                                                     |

**`Skillset`（技能集）**：`slug`、`displayName`、`name`、`displayNameEn`、`summary`、`summaryEn`、`description`、  
`iconUrl`（留空为本站 `/icons/skillsets/{slug}.svg`）、`scene`、`subScene`、`content`、`contentEn`、`skillSlugs`、  
`skillCount`。列表接口恒返回 `skillSlugs`；详情接口在为空时省略，触发 Octop 的压缩包兜底路径。

**`ExpertHubCard`（专家中心卡片）**：`id`、`slug`、`label{zh,en}`、`description{zh,en}`、`scene`、`sub_scene`、  
`icon_url`、`icon_name`、`color`、`skill_slugs`、`skill_count`、`source`（固定 `portal`）、`featured`、  
`task_examples{zh,en}`；详情额外带 `content{zh,en}|null` 与 `quick_prompts[{title,description,prompt,color,icon_name}]`。  

- 参数语义与 Octop 完全一致：`q` 匹配 `slug / label / description / scene / sub_scene`（中英文），`scene` 精确过滤，  
  `scenes` 始终返回过滤前（仅经 `skillset` 过滤后）的全部场景；`skillset=1` 只保留在技能集目录里也有同名 slug 的卡片  
  （技能包市场就是用它拉「可导入的技能集」）。
- 卡片来自专家表；每个已发布技能集都会自动同步一张同 slug 的专家卡片（启动时幂等回填，后台新建/修改技能集时立即同步），  
  其安装包位于 `/octop/market/experts/{slug}/{version}/{slug}-{version}.zip`，因此 `?skillset=1` 的结果与  
  `/api/v1/skillsets` 目录始终对齐。

### 3.3 插件与专家市场（`OCTOP_PORTAL_ORIGIN` / `OCTOP_MARKET_REMOTE_ORIGIN`）

| 方法  | 路径                                                            | 返回                                                                |
| --- | ------------------------------------------------------------- | ----------------------------------------------------------------- |
| GET | `/api/market/plugins`                                         | `{"success":true,"data":{"items":[Plugin...]}}`，按 `updated_at` 倒序 |
| GET | `/api/market/experts`                                         | `{"success":true,"data":{"items":[Expert...]}}`，按 `updated_at` 倒序 |
| GET | `/octop/market/plugins/{id}/{version}/{id}-{version}.zip`     | 插件安装包（对应 `download_url`）                                          |
| GET | `/octop/market/experts/{slug}/{version}/{slug}-{version}.zip` | 专家安装包（对应 `download_url`）                                          |

- `Plugin`：`id`、`version`、`name`（Localized）、`description`（Localized）、`kind`、`icon`、`group`、`requires`、`download_url`、`updated_at`。
- `Expert`：`id`、`slug`、`label`（Localized）、`description`（Localized）、`scene`、`sub_scene`、`icon_url`、`icon_name`、  
  `color`、`skill_slugs`、`skill_count`、`content`（Localized，完整携带以支持 Octop 本地搜索和详情）、  
  `quick_prompts`、`task_examples`、`welcome_message`、`download_url`、`updated_at`。
- `Localized` 中英文都有值**且内容不同**时输出 `{"zh": "...", "en": "..."}`；后台统一只填一份，因此普通目录条目输出单语字符串；专家中心 `/api/experts/hub` 仍按 Octop 契约输出 `{"zh": ..., "en": ...}`（两份内容相同）。
- `download_url` 留空时自动生成，以「当前请求 Host」或「系统设置 → 对外源站地址」为前缀，保证协议/主机/端口与 `OCTOP_MARKET_REMOTE_ORIGIN` 一致。

### 3.4 其他

|   |   |   |
| - | - | - |

- `GET /icons/{skills|plugins|experts|skillsets}/{slug}.svg`：本地字母头像（避免图标指向公网）。
- `GET /healthz`：`{"status":"ok","time":"..."}`。

---

## 4. 后台管理界面

登录后左侧导航包含七个页面：

| 页面        | 能力                                                                      |
| --------- | ----------------------------------------------------------------------- |
| **概览**    | 四类条目统计、Octop 环境变量一键复制、榜单分布柱状图、接口清单、存储占用、默认密码提醒                          |
| **技能管理**  | 列表搜索；新增/编辑/删除；设置下载/安装/收藏数；上传或替换 `SKILL.md` 安装包（所属榜单由后台写死，无需填写）       |
| **技能包管理** | 维护显示名称、简介、分类、子场景、工作流 Markdown、专家中心展示设定 `content`；`skillSlugs` 留空则走压缩包下发；上传技能包 ZIP；保存后自动同步同 slug 专家卡片 |
| **插件管理**  | 维护显示名称、简介、分类、依赖、图标；上传插件 ZIP                                            |
| **专家管理**  | 维护显示名称、简介、欢迎语、设定 `content`、快捷提示、任务示例等字段与 `featured` 推荐标记；上传专家 ZIP |
| **导入目录**  | 上传 `plugins.json` / `experts.json` 批量导入（自动改写字站下载地址、替换公网图标）              |
| **系统设置**  | 配置系统名称、分类管理（增删改分类并同步更新该分类下所有技能/技能包/插件/专家）、门面定制（Hero 图标/品牌文字/主标题/短介绍与页脚文案，支持 `{system_name}` 占位符）、对外源站地址、修改管理员密码、查看数据目录与枚举值 |

### 统一录入规则

所有表单按以下规则简化，**数据库表结构保持不变**，由后端把同一份内容复用到对应列：

1. **统一分类**：技能 `category`、插件 `group`、专家与技能集 `scene` 共用同一套分类，默认五个选项 `研发设计`、`制造生产`、`经营分析`、`行政综合`、`工具`；可在后台「系统设置 → 分类管理」新增、重命名或删除（最多 30 个，名称最长 20 字）。重命名分类会同步更新该分类下所有技能、技能包、插件、专家的分类配置；删除已使用的分类时需指定迁移目标分类。
2. **所属榜单隐藏**：后台固定写入 `hot / featured / newest / recommended`（热门、精选、最新、推荐）。
3. **英文名称不再填写**：自动与显示名称一致（`name = display_name`、`display_name_en = display_name`、`name_en = name_zh`、`label_en = label_zh`）。
4. **描述与中文描述合并**：只填「描述」，同时写入 `description` 与 `description_zh`。
5. **简介与英文简介合并**：只填一份，同时写入对应中英文列。
6. **专家中心设定合并**：`content.zh` 与 `content.en` 合并为一个「设定」输入框；欢迎语、任务示例、快捷提示同样只填一份。
7. **已有数据自动归一化**：服务启动时幂等执行（旧英文分类按映射表归入当前分类、中英文列复用、榜单重写），并保留后台自定义/重命名后的分类；无需手工迁移或改表。分类配置保存在 `settings` 表 `categories` 键，数据库表结构不变。

### 安装包校验规则（上传时自动检查，不合规直接拒绝并提示原因）

| 类型  | ZIP 内必须包含                                          | 交叉校验                                      |
| --- | -------------------------------------------------- | ----------------------------------------- |
| 技能  | 根目录或唯一顶层目录下的 `SKILL.md`                            | 上传 ≤ 32 MiB                               |
| 技能集 | `manifest.json` + `skillsets/*.md` 或 `identify.md` | —                                         |
| 插件  | `plugin.yaml`                                      | `plugin.yaml` 的 `id`、`version` 必须与登记值逐字一致 |
| 专家  | `manifest.json`                                    | `manifest.json` 的 `id` 必须等于专家 `slug`      |

通用安全校验：ZIP 条目 ≤ 2000、解压总体积 ≤ 64 MiB、拒绝加密条目 / 符号链接 / 绝对路径 / `..`。  
修改条目的 slug、id 或 version 时，已上传的安装包会自动迁移到新路径，旧地址随之失效。

### 导入真实目录 JSON

「导入目录」页支持直接上传工作目录下的 `plugins.json`（27 条）与 `experts.json`（79 条）——  
兼容 `{"success":true,"data":{"items":[...]}}` 完整信封或条目数组。导入只写目录元数据：  
`download_url` 重写为本站地址，公网图标自动替换为 emoji / `icon_name`，后续可为需要的条目上传 ZIP。  
导入不会覆盖已有安装包，可重复执行（按 id / slug 更新）。

---

## 5. 目录结构

```text
octop-market/
├── app.py              # Flask 入口：应用工厂、初始化、错误处理、页面路由
├── config.py           # 路径、端口、大小限制等常量
├── db.py               # SQLite 连接、表结构（skills/skill_rankings/skillsets/plugins/experts/settings）
├── utils.py            # Localized、ZIP 安全校验、plugin.yaml 简析、字母头像 SVG 等
├── seed.py             # 演示数据 + 合法示例 ZIP 生成
├── market_api.py       # Octop 只读接口（技能市场 / 技能集与专家中心 / 插件与专家市场 / 安装包 / 图标）
├── admin_api.py        # 后台管理接口（/admin/api/*）
├── templates/
│   ├── admin.html      # 后台管理单页
│   └── storefront.html # 公开市场门面
├── static/
│   ├── admin.css
│   └── admin.js
├── test_market.py      # 31 项端到端自动化测试
├── requirements.txt
├── run.bat / run.sh
├── Dockerfile          # 镜像构建（python:3.13-slim + gunicorn，非 root，健康检查）
├── docker-compose.yml  # 源码目录一键构建运行
├── .dockerignore
├── README.md           # GitHub 首页简明说明（含界面截图）
├── docs/               # 完整文档与系统截图（README_CN.md / README_EN.md / demopage1~3.png）
├── deploy/             # 服务器离线部署包（见 ../deploy/README.md）
│   ├── octop-market_1.0.3b2_linux-amd64.tar.gz   # 已构建的 linux/amd64 镜像
│   ├── docker-compose.yml                      # ../data:/data（相对项目根目录的 data/）
│   └── README.md
└── data/               # 运行时生成：market.db、secret.key、packages/
```

## 6. 测试与重置

```bash
python test_market.py     # 使用临时数据目录，不影响 data/ 下真实数据
```

重置数据：停止服务后删除 `data/` 目录，再次启动会重新初始化管理员密码与演示数据。

## 7. 部署建议

### 7.1 Docker 部署（推荐，Linux 服务器）

镜像基于 `python:3.13-slim` + gunicorn（单进程 8 线程，避免 SQLite 多进程写锁竞争），以非 root 用户 `market`（uid 1000）运行，容器内 `/data` 映射到项目目录下的 **`octop-market/data`**（`deploy/docker-compose.yml` 写为 `../data:/data`），内置 `GET /healthz` 健康检查。镜像已发布到 GitHub Container Registry：**`ghcr.io/airzhangfish/octop-market:1.0.3b2`**。

**方式 A：服务器在线拉取 GHCR 镜像（推荐，服务器可访问 ghcr.io）** —— 把整个 `octop-market` 项目文件夹解压到服务器，在 `deploy/` 目录运行：

```bash
sudo chown -R 1000:1000 /opt/octop-market/data
cd /opt/octop-market/deploy
docker compose pull               # 拉取 ghcr.io/airzhangfish/octop-market:1.0.3b2
ADMIN_PASSWORD='换成你的强密码' docker compose up -d
curl http://127.0.0.1:9000/healthz
```

数据就在项目 `data/` 目录内（已预置当前数据库、安装包与会话密钥）；若 `data/` 为空会自动初始化。目录权限、备份恢复、改端口、ARM64 重建等详见 **`../deploy/README.md`**。

**方式 A2：纯内网离线部署（服务器无法访问 ghcr.io）** —— 跳过 `docker compose pull`，改用随项目提供的离线镜像包（与 GHCR 同 tag）：

```bash
docker load -i octop-market_1.0.3b2_linux-amd64.tar.gz
ADMIN_PASSWORD='换成你的强密码' docker compose up -d
```

**方式 B：源码目录构建运行**（联网机器，需要 Docker 20.10+ 与 compose 插件）：

```bash
cd octop-market
docker compose up -d --build      # 本地构建并打上与 GHCR 相同的 tag
```

**等价的手动 `docker run`（在项目根目录执行）**：

```bash
docker pull ghcr.io/airzhangfish/octop-market:1.0.3b2
docker run -d --name octop-market --restart unless-stopped \
  -p 9000:9000 -v "$(pwd)/data:/data" -e ADMIN_PASSWORD='强密码' \
  ghcr.io/airzhangfish/octop-market:1.0.3b2
```

> 宿主机目录映射时请保证 `data/` 对 uid 1000 可写（Linux 下 `sudo chown -R 1000:1000 data`）。
> 环境变量 `ADMIN_PASSWORD` 仅在首次初始化空数据库时生效；`MARKET_DATA_DIR` 在镜像中固定为 `/data`。

### 7.2 裸机 / systemd 运行

- 市场按协议设计为**内网无鉴权只读服务**，请部署在可信内网，不要直接暴露公网；如需暴露，可在前面加 Nginx 并限制来源 IP。
- 生产环境可用 `waitress` 或 `gunicorn` 承载 WSGI（`app:app`），例如：


  ```bash
  pip install waitress
  waitress-serve --host 0.0.0.0 --port 9000 app:app
  ```
  （Linux 下 `gunicorn -w 2 -b 0.0.0.0:9000 app:app`。SQLite 为多进程共享文件，写操作集中在后台，一般并发足够。）
- 反向代理示例（Nginx）：
  ```nginx
  server {
      listen 9000;
      server_name market.internal;
      client_max_body_size 40m;
      location / { proxy_pass http://127.0.0.1:9001; proxy_set_header Host $host:$server_port; }
  }
  ```
  注意保留 `Host` 头（含端口），后台生成的 `download_url` 才会正确。
- 备份：定期备份 `data/` 整个目录即可（SQLite + 安装包 + 会话密钥）；Docker 部署则备份数据卷 `/data`。

## 8. 常见问题

| 现象                   | 排查                                                                                                                           |
| -------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| Octop 插件/专家市场提示暂时不可用 | 在 Octop 机器上 `curl http://market.internal:9000/api/market/plugins`，确认 8 秒内返回 `"success": true`；检查 `OCTOP_PORTAL_ORIGIN` 是否带路径 |
| 卡片可见但安装提示没有安装包       | 条目未上传 ZIP；或 `download_url` 的主机/端口与 `OCTOP_MARKET_REMOTE_ORIGIN` 不一致（到「系统设置」固定对外源站地址）                                         |
| 安装后版本对不上             | 插件 `plugin.yaml` 的 `id/version` 或专家 `manifest.json` 的 `id` 与登记不一致——上传时后台已强制校验，修改版本后请重新上传对应 ZIP                               |
| 技能市场仍是公网内容           | `SKILL_MARKET_ORIGIN` 未进入 `octop run` 环境或未重启 Octop                                                                           |
| 改了条目页面不变             | Octop 会缓存目录约 30 秒，稍等或重启 Octop                                                                                                |
| 登录后台忘记密码             | 停止服务，删除 `data/market.db` 中 `settings` 表的 `admin_password` 记录（或删除整个 `data/` 重置），下次启动恢复为 `admin123` / `ADMIN_PASSWORD`         |
