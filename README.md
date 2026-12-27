<p align="center">
  <strong>Octop Self-Hosted Market — Skills · Plugins · Experts</strong>
</p>

<p align="center">
  <a href="https://www.python.org/downloads/"><img alt="Python 3.9+" src="https://img.shields.io/badge/python-3.9%2B-blue?logo=python&logoColor=white" /></a>
  <a href="https://flask.palletsprojects.com/"><img alt="Flask" src="https://img.shields.io/badge/Flask-3.x-green?logo=flask&logoColor=white" /></a>
  <a href="https://www.sqlite.org/"><img alt="SQLite" src="https://img.shields.io/badge/SQLite-3-blue" /></a>
  <a href="https://www.docker.com/"><img alt="Docker" src="https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white" /></a>
  <img alt="Version" src="https://img.shields.io/badge/version-1.0.3b2-orange" />
</p>

<p align="center">
  <a href="#-screenshots">Screenshots</a> ·
  <a href="#-highlights">Highlights</a> ·
  <a href="#-quick-start">Quick Start</a> ·
  <a href="#-connect-octop">Connect Octop</a> ·
  <a href="#-api">API</a> ·
  <a href="#-docker">Docker</a> ·
  <a href="#-documentation">Documentation</a>
</p>

<p align="center">
  <b>English</b> · <a href="docs/README_CN.md">中文</a> · <a href="docs/README_EN.md">Full English Guide</a>
</p>

---

A self-hosted, intranet-ready **Octop market** serving skills, skillsets, plugins, and experts. Built with **Python + Flask + SQLite + vanilla HTML/CSS/JS** — no external services required. It implements the Octop read-only market protocols and ships with a complete admin dashboard.

## 📸 Screenshots

**Public storefront — skill market (customizable hero, four market tabs, searchable cards)**

![Storefront — skill market](docs/demopage1.png)

**Item detail modal — click any card to view summary, description, basic info, tags, and download**

![Item detail modal](docs/demopage2.png)

**Admin dashboard — edit skill / market display, package upload**

![Admin dashboard — edit entry](docs/demopage3.png)

## ✨ Highlights

| | Feature | Description |
|---|---------|-------------|
| 🔌 | **Octop protocol compatible** | Skill search & six showcases, skillset index/detail/archive, Expert Hub `/api/experts/hub`, plugin & expert catalogs, package downloads |
| 🛠️ | **Admin dashboard** | Full CRUD for skills, skillsets, plugins, experts; ZIP upload with safety checks; JSON catalog bulk import; system name & public origin settings |
| 🗄️ | **Local-first** | All state in `data/market.db` (SQLite) and `data/packages/` — no internet needed at runtime |
| 📦 | **Ready to test** | Demo data seeded on first boot: 10 skills, 3 skillsets, 6 plugins, 5 experts + valid example ZIPs |
| 🐳 | **Docker-ready** | `python:3.13-slim` + gunicorn, non-root, `vim` preinstalled, `/healthz` health check; image published as `ghcr.io/airzhangfish/octop-market:1.0.3b2` (+ offline `docker save` bundle) |
| ✅ | **Tested** | 31 end-to-end automated tests (`python test_market.py`) |

## 📖 Documentation

- **[中文完整文档](docs/README_CN.md)** — Chinese full guide (API fields, admin rules, ZIP validation, deployment, FAQ)
- **[Full English Guide](docs/README_EN.md)** — English translation of the complete guide
- **[Server Deployment](deploy/README.md)** — GHCR pull / offline deployment, backup/restore, ARM64 rebuild


## 🚀 Quick Start

Requires Python 3.9+ (verified on 3.13).

```bash
cd octop-market
python -m pip install -r requirements.txt
python app.py
```

| URL | Description |
|-----|-------------|
| `http://<server-ip>:9000/` | Public storefront |
| `http://<server-ip>:9000/admin` | Admin dashboard (default password `admin123` — change it after login) |
| `http://<server-ip>:9000/healthz` | Health check |

Windows: double-click `run.bat`. Linux/macOS: `bash run.sh`.

| Variable | Default | Description |
|----------|---------|-------------|
| `MARKET_PORT` | `9000` | Listen port |
| `MARKET_DATA_DIR` | `./data` | Data directory |
| `ADMIN_PASSWORD` | `admin123` | First-initialization admin password only |
| `MARKET_SYSTEM_NAME` | `Octop 私有市场` | Initial system name (editable in admin) |
| `SECRET_KEY` | Auto-generated | Session secret saved to `data/secret.key` |

## 🔗 Connect Octop

Add to `~/.octop/env` on the Octop host (or systemd `Environment=`), then restart Octop:

```bash
SKILL_MARKET_ORIGIN=http://market.internal:9000
SKILLSET_ORIGIN=http://market.internal:9000
OCTOP_PORTAL_ORIGIN=http://market.internal:9000
OCTOP_MARKET_REMOTE_ORIGIN=http://market.internal:9000
```

Scheme, host, and port only — no path. If Octop uses a different hostname than your browser, set **System Settings → Public Origin** in the dashboard so `download_url` matches `OCTOP_MARKET_REMOTE_ORIGIN`.

## 📡 API

All public endpoints are read-only and require no login:

| Surface | Endpoints |
|---------|-----------|
| Skills | `GET /api/v1/search`, `GET /api/v1/showcase/{kind}`, `GET /api/v1/download?slug=` |
| Skillsets & Expert Hub | `GET /api/v1/skillsets`, `GET /api/v1/skillsets/{slug}`, `GET /api/v1/skillsets/{slug}/download`, `GET /api/experts/hub`, `GET /api/experts/hub/{slug}`, `POST /api/experts/hub/{slug}/install` |
| Plugins & Experts | `GET /api/market/plugins`, `GET /api/market/experts`, `/octop/market/{plugins,experts}/.../*.zip` |
| Other | `GET /icons/{skills,plugins,experts,skillsets}/{slug}.svg`, `GET /healthz` |

Configurable categories (default: `研发设计` · `制造生产` · `经营分析` · `行政综合` · `工具`; editable in **System Settings → 分类管理**, with synchronous updates to every skill, skill package, plugin, and expert under a renamed category). Showcases: `hot` · `featured` · `newest` · `recommended` (with `trending` / `paid` fallback too).

## 🐳 Docker

The image is published to GitHub Container Registry: `ghcr.io/airzhangfish/octop-market:1.0.3b2`.

Unpack the whole `octop-market` folder on a Linux server, then:

```bash
sudo chown -R 1000:1000 /opt/octop-market/data
cd /opt/octop-market/deploy
docker compose pull
ADMIN_PASSWORD='your-strong-password' docker compose up -d
curl http://127.0.0.1:9000/healthz
```

`deploy/docker-compose.yml` references `ghcr.io/airzhangfish/octop-market:1.0.3b2` and maps `../data:/data` (the project's `data/` directory), so all data stays on the host. For air-gapped servers, skip `docker compose pull` and load the bundled `deploy/octop-market_1.0.3b2_linux-amd64.tar.gz` instead (`docker load -i ...`; it carries the same GHCR tag). To build from source instead: `docker compose up -d --build` (the root `docker-compose.yml` tags the local build with the same GHCR name).


## 🧪 Tests

```bash
python test_market.py
```
