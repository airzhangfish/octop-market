# Octop Self-Hosted Market (Skills · Plugins · Experts)

> Concise overview with screenshots: [Project README](../README.md) · 中文: [README_CN.md](README_CN.md)

An intranet-ready, self-hosted Octop market service built with **Python + Flask + SQLite + vanilla HTML/CSS/JS**. It serves both the read-only APIs consumed directly by an Octop process and a full-featured Chinese admin dashboard.

- Strictly follows the Octop protocol: skill search, six showcase feeds, skill package downloads, paginated skillset index/detail/archive, Expert Hub `/api/experts/hub` cards and details, plugin catalog, expert catalog, and package downloads
- Admin dashboard: CRUD for skills, skillsets, plugins, and experts; unified categories; ZIP upload with validation; JSON catalog bulk import; system name and public origin settings; password change
- All data stays local: `data/market.db` (SQLite) + `data/packages/` (install packages)
- Demo data is generated on first boot (10 skills, 3 skillsets, 6 plugins, 5 experts plus 3 skillset-derived expert cards) with valid example ZIP packages — ready for immediate integration testing

---

## 1. Quick Start

Requires Python 3.9+ (verified on Python 3.13).

```bash
cd octop-market
python -m pip install -r requirements.txt
python app.py
```

After startup:

| URL | Description |
| --- | --- |
| `http://<server-ip>:9000/` | Public storefront (browse skills / plugins / experts) |
| `http://<server-ip>:9000/admin` | Admin dashboard (default password `admin123`; change it in **System Settings** right after login) |
| `http://<server-ip>:9000/healthz` | Health check |

Storefront tabs from left to right: **Experts, Skills, Skill Packages, Plugins**. Click the title of any item to open a detail modal with its full information (summary, description/workflow, tags, related skills, download).
On Windows you can double-click `run.bat`; on Linux/macOS run `bash run.sh`.

### Environment variables

| Variable | Default | Description |
| --- | --- | --- |
| `MARKET_HOST` | `0.0.0.0` | Listen address |
| `MARKET_PORT` | `9000` | Listen port |
| `MARKET_DATA_DIR` | `./data` | Data directory (SQLite database and packages) |
| `ADMIN_PASSWORD` | `admin123` | Admin password written **only on first database initialization** |
| `MARKET_SYSTEM_NAME` | `Octop 私有市场` | Initial system name (max 60 chars); can be changed anytime in **System Settings** and overrides this value |
| `SECRET_KEY` | Auto-generated | Session secret; when empty, generated and saved to `data/secret.key` |

---

## 2. Connect Octop

On the machine running `octop run`, add the following four variables to `~/.octop/env` (or `Environment=` in systemd), then restart Octop. Replace `market.internal:9000` with your actual `host:port`:

```bash
SKILL_MARKET_ORIGIN=http://market.internal:9000
SKILLSET_ORIGIN=http://market.internal:9000
OCTOP_PORTAL_ORIGIN=http://market.internal:9000
OCTOP_MARKET_REMOTE_ORIGIN=http://market.internal:9000
```

> Include only scheme, host, and port — no path. The **Overview / System Settings** page generates these four lines from the current access URL for one-click copying.
> If Octop reaches the market under a different hostname than your browser (for example `127.0.0.1` vs `market.internal`), set **System Settings → Public Origin** to `http://market.internal:9000` so `download_url` in catalog entries matches `OCTOP_MARKET_REMOTE_ORIGIN` exactly.

---

## 3. Public API Reference (no authentication required)

### 3.1 Skill Market (`SKILL_MARKET_ORIGIN`)

| Method | Path | Response |
| --- | --- | --- |
| GET | `/api/v1/search?q=&limit=` | `{"results":[Skill...]}`, `limit` clamped to 1–100 |
| GET | `/api/v1/showcase/{kind}` | `{"section","total","skills":[...]}`, `kind ∈ hot / featured / newest / recommended / trending / paid` |
| GET | `/api/v1/download?slug=` | ZIP package (`SKILL.md` at root or in the single top-level directory); 404 if missing |

**Skill fields**: `slug` (required), `displayName`, `name`, `summary`, `description`, `version`, `description_zh`, `iconUrl` (falls back to a local letter avatar at `/icons/skills/{slug}.svg`), `downloads`, `installs`, `stars`, `category`, `labels`.

**Showcase rules**: the admin hardcodes four showcases — Hot (`hot`), Featured (`featured`), Newest (`newest`), Recommended (`recommended`) — written for every skill. Octop's extra `trending` (by installs) and `paid` (by downloads) requests are served automatically as fallbacks.

### 3.2 Skillsets & Expert Hub (`SKILLSET_ORIGIN`)

| Method | Path | Response |
| --- | --- | --- |
| GET | `/api/v1/skillsets?page=&pageSize=` | Full paginated list `{"skillSets":[Skillset...],"total","page","pageSize","scenes"}`; Octop fetches 100/page and uses it to filter expert hub cards |
| GET | `/api/v1/skillsets/{slug}` | Skillset detail JSON; includes `skillSlugs` when set, otherwise omits it (Octop falls back to downloading the archive) |
| GET | `/api/v1/skillsets/{slug}/download` | Skillset ZIP containing `manifest.json` (`skillSlugs` / `skillSets[].skillSlugs`) and workflow notes `skillsets/{slug}.md` |
| GET | `/api/experts/hub?q=&scene=&skillset=1` | Expert Hub cards `{"items":[ExpertHubCard...],"scenes":[...]}`, matching Octop's `GET /api/experts/hub` contract |
| GET | `/api/experts/hub/{slug}` | Card detail: card fields + `content` (`{zh,en}`) + `quick_prompts` |
| POST | `/api/experts/hub/{slug}/install` | Returns 501: installing (creating an agent) is handled by the Octop runtime; the market only provides catalogs and packages |

**`Skillset`**: `slug`, `displayName`, `name`, `displayNameEn`, `summary`, `summaryEn`, `description`, `iconUrl` (defaults to local `/icons/skillsets/{slug}.svg`), `scene`, `subScene`, `content`, `contentEn`, `skillSlugs`, `skillCount`. The list endpoint always returns `skillSlugs`; the detail endpoint omits it when empty to trigger Octop's archive fallback.

**`ExpertHubCard`**: `id`, `slug`, `label{zh,en}`, `description{zh,en}`, `scene`, `sub_scene`, `icon_url`, `icon_name`, `color`, `skill_slugs`, `skill_count`, `source` (always `portal`), `featured`, `task_examples{zh,en}`; detail additionally includes `content{zh,en}|null` and `quick_prompts[{title,description,prompt,color,icon_name}]`.

- Parameter semantics match Octop exactly: `q` matches `slug / label / description / scene / sub_scene` (both languages), `scene` filters exactly, `scenes` always returns all scenes before `scene` filtering (after `skillset` filtering); `skillset=1` keeps only cards whose slug also exists in the skillset catalog (used by the skill marketplace to pull "importable skillsets").
- Cards come from the experts table; every published skillset automatically gets a same-slug expert card (idempotently backfilled on startup and synced immediately when a skillset is created/edited in admin). Its package lives at `/octop/market/experts/{slug}/{version}/{slug}-{version}.zip`, so `?skillset=1` always aligns with `/api/v1/skillsets`.

### 3.3 Plugin & Expert Market (`OCTOP_PORTAL_ORIGIN` / `OCTOP_MARKET_REMOTE_ORIGIN`)

| Method | Path | Response |
| --- | --- | --- |
| GET | `/api/market/plugins` | `{"success":true,"data":{"items":[Plugin...]}}`, sorted by `updated_at` desc |
| GET | `/api/market/experts` | `{"success":true,"data":{"items":[Expert...]}}`, sorted by `updated_at` desc |
| GET | `/octop/market/plugins/{id}/{version}/{id}-{version}.zip` | Plugin package (matching `download_url`) |
| GET | `/octop/market/experts/{slug}/{version}/{slug}-{version}.zip` | Expert package (matching `download_url`) |

- `Plugin`: `id`, `version`, `name` (Localized), `description` (Localized), `kind`, `icon`, `group`, `requires`, `download_url`, `updated_at`.
- `Expert`: `id`, `slug`, `label` (Localized), `description` (Localized), `scene`, `sub_scene`, `icon_url`, `icon_name`, `color`, `skill_slugs`, `skill_count`, `content` (Localized, included in full for local search and detail), `quick_prompts`, `task_examples`, `welcome_message`, `download_url`, `updated_at`.
- `Localized` returns `{"zh": "...", "en": "..."}` only when both languages have values **and differ**; since the admin fills a single field, normal catalog entries return a plain string. Expert Hub `/api/experts/hub` still follows the Octop contract and returns `{"zh": ..., "en": ...}` (both identical).
- When `download_url` is empty it is generated from the current request `Host` or **System Settings → Public Origin**, ensuring scheme/host/port match `OCTOP_MARKET_REMOTE_ORIGIN`.

### 3.4 Other endpoints

- `GET /icons/{skills|plugins|experts|skillsets}/{slug}.svg`: local letter avatar (no public internet icon needed).
- `GET /healthz`: `{"status":"ok","time":"..."}`.

---

## 4. Admin Dashboard

After login, the left sidebar has seven pages:

| Page | Capabilities |
| --- | --- |
| **Overview** | Counts for all four entity types, one-click copy of Octop env vars, showcase distribution chart, endpoint list, storage usage, default-password reminder |
| **Skills** | Search; create / edit / delete; set download / install / star counts; upload or replace a `SKILL.md` package (showcases are hardcoded by the backend) |
| **Skill Packages** | Maintain display name, summary, category, sub-scene, workflow Markdown, Expert Hub `content`; empty `skillSlugs` falls back to archive delivery; upload skill package ZIP; auto-syncs same-slug expert card on save |
| **Plugins** | Maintain display name, summary, category, dependencies, icon; upload plugin ZIP |
| **Experts** | Maintain display name, summary, welcome message, `content`, quick prompts, task examples, and `featured` flag; upload expert ZIP |
| **Import Catalog** | Upload `plugins.json` / `experts.json` for bulk import (rewrites download URLs to this host and replaces public icons) |
| **System Settings** | Configure system name, category management (add / rename / delete categories and sync all skills, packages, plugins, and experts in that category), storefront customization (Hero icon, brand text, main title, short intro, and footer text with `{system_name}` placeholder), public origin, change admin password, inspect data directory and enum values |

### Unified form rules

All forms follow these rules (**database schema unchanged**); the backend reuses one value across the corresponding columns:

1. **Unified categories**: skill `category`, plugin `group`, and expert/skillset `scene` share one configurable set, defaulting to `研发设计`, `制造生产`, `经营分析`, `行政综合`, `工具` (R&D & Design, Manufacturing, Business Analysis, General Administration, Tools). Manage them in **System Settings → Category Management** (add, rename, or delete; up to 30 categories, 20 characters each). Renaming a category synchronously updates every skill, skill package, plugin, and expert under it; deleting a category in use requires choosing a target category for migration.
2. **Hidden showcase field**: the backend always writes `hot / featured / newest / recommended`.
3. **No English name field**: automatically identical to the display name (`name = display_name`, `display_name_en = display_name`, `name_en = name_zh`, `label_en = label_zh`).
4. **Description merged with Chinese description**: entering "Description" writes both `description` and `description_zh`.
5. **Summary merged with English summary**: one field populates both language columns.
6. **Expert Hub content merged**: `content.zh` and `content.en` share one "Content" input; welcome message, task examples, and quick prompts are single-field as well.
7. **Automatic normalization of existing data**: runs idempotently on startup (legacy English categories mapped into the currently configured categories, language columns deduplicated, showcases rewritten) while preserving customized/renamed categories — no manual migration or schema change needed. Category configuration is stored as JSON under the `categories` key in the `settings` table.

### Package validation rules (checked on upload; invalid archives are rejected with a reason)

| Type | Required inside ZIP | Cross-check |
| --- | --- | --- |
| Skill | `SKILL.md` at root or in the single top-level directory | Upload ≤ 32 MiB |
| Skillset | `manifest.json` + `skillsets/*.md` or `identify.md` | — |
| Plugin | `plugin.yaml` | `id` and `version` in `plugin.yaml` must match the registered values exactly |
| Expert | `manifest.json` | `id` in `manifest.json` must equal the expert `slug` |

Common security checks: ≤ 2000 ZIP entries, ≤ 64 MiB uncompressed, encrypted entries / symlinks / absolute paths / `..` rejected.
When an entry's slug, id, or version is changed, its uploaded package is automatically migrated to the new path and the old URL becomes invalid.

### Import real catalog JSON

The **Import Catalog** page accepts `plugins.json` (27 entries) and `experts.json` (79 entries) from the working directory — both the full envelope `{"success":true,"data":{"items":[...]}}` and a plain item array are supported. Import only writes catalog metadata: `download_url` is rewritten to this host and public icons are replaced with emoji / `icon_name`; you can upload ZIPs for selected entries later.
Import does not overwrite existing packages and is idempotent (upsert by id / slug).

---

## 5. Project Layout

```text
octop-market/
├── app.py              # Flask entry point: app factory, init, error handling, page routes
├── config.py           # Paths, ports, size limits, and other constants
├── db.py               # SQLite connection, schema (skills/skill_rankings/skillsets/plugins/experts/settings)
├── utils.py            # Localized, ZIP safety validation, plugin.yaml parsing, letter-avatar SVG, etc.
├── seed.py             # Demo data + valid example ZIP generation
├── market_api.py       # Octop read-only APIs (skills / skillsets & hub / plugins & experts / packages / icons)
├── admin_api.py        # Admin APIs (/admin/api/*)
├── templates/
│   ├── admin.html      # Admin SPA
│   └── storefront.html # Public storefront
├── static/
│   ├── admin.css
│   └── admin.js
├── test_market.py      # 31 end-to-end automated tests
├── requirements.txt
├── run.bat / run.sh
├── Dockerfile          # Image build (python:3.13-slim + gunicorn, non-root, health check)
├── docker-compose.yml  # One-command build & run from source
├── .dockerignore
├── README.md           # Concise GitHub landing page (with screenshots)
├── docs/               # Full guides and screenshots (README_CN.md / README_EN.md / demopage1~3.png)
├── deploy/             # Server offline deployment bundle (see ../deploy/README.md)
│   ├── octop-market_1.0.3b2_linux-amd64.tar.gz   # Prebuilt linux/amd64 image
│   ├── docker-compose.yml                      # ../data:/data (relative to project data/)
│   └── README.md
└── data/               # Runtime data: market.db, secret.key, packages/
```

## 6. Testing & Reset

```bash
python test_market.py     # Uses a temporary data directory; does not touch real data in data/
```

To reset data: stop the service, delete `data/`, and start again to reinitialize the admin password and demo data.

## 7. Deployment

### 7.1 Docker (recommended for Linux servers)

Based on `python:3.13-slim` + gunicorn (1 worker, 8 threads to avoid SQLite multi-process write contention), runs as non-root user `market` (uid 1000), maps container `/data` to **`octop-market/data`** in the project directory (`deploy/docker-compose.yml` uses `../data:/data`), and includes a `GET /healthz` health check. The image is published to GitHub Container Registry as **`ghcr.io/airzhangfish/octop-market:1.0.3b2`**.

**Option A: pull from GHCR (recommended when the server can reach ghcr.io)** — unpack the entire `octop-market` folder on the server, then inside `deploy/`:

```bash
sudo chown -R 1000:1000 /opt/octop-market/data
cd /opt/octop-market/deploy
docker compose pull               # pulls ghcr.io/airzhangfish/octop-market:1.0.3b2
ADMIN_PASSWORD='your-strong-password' docker compose up -d
curl http://127.0.0.1:9000/healthz
```

Data lives directly in the project's `data/` directory (pre-populated with the current database, packages, and session secret); if `data/` is empty it is initialized automatically. See **`../deploy/README.md`** for directory permissions, backup/restore, custom ports, and ARM64 rebuilds.

**Option A2: air-gapped offline deployment** — skip `docker compose pull` and load the bundled archive instead (it carries the same GHCR tag):

```bash
docker load -i octop-market_1.0.3b2_linux-amd64.tar.gz
ADMIN_PASSWORD='your-strong-password' docker compose up -d
```

**Option B: build from source** (internet-connected machine, Docker 20.10+ with compose plugin):

```bash
cd octop-market
docker compose up -d --build      # local build tagged with the same GHCR name
```

**Equivalent manual `docker run`** (from the project root):

```bash
docker pull ghcr.io/airzhangfish/octop-market:1.0.3b2
docker run -d --name octop-market --restart unless-stopped \
  -p 9000:9000 -v "$(pwd)/data:/data" -e ADMIN_PASSWORD='your-strong-password' \
  ghcr.io/airzhangfish/octop-market:1.0.3b2
```

> Ensure `data/` is writable by uid 1000 (`sudo chown -R 1000:1000 data` on Linux).
> `ADMIN_PASSWORD` applies only when initializing an empty database; `MARKET_DATA_DIR` is fixed to `/data` in the image.

### 7.2 Bare metal / systemd

- By protocol the market is an **unauthenticated read-only service on a trusted intranet** — do not expose it directly to the public internet; if you must, put Nginx in front and restrict source IPs.
- For production, serve WSGI (`app:app`) with `waitress` or `gunicorn`, e.g.:

  ```bash
  pip install waitress
  waitress-serve --host 0.0.0.0 --port 9000 app:app
  ```
  (On Linux: `gunicorn -w 2 -b 0.0.0.0:9000 app:app`. SQLite is shared across processes; writes are concentrated in admin operations, so moderate concurrency works fine.)
- Nginx reverse-proxy example:
  ```nginx
  server {
      listen 9000;
      server_name market.internal;
      client_max_body_size 40m;
      location / { proxy_pass http://127.0.0.1:9001; proxy_set_header Host $host:$server_port; }
  }
  ```
  Preserve the `Host` header (including port) so generated `download_url` values are correct.
- Backup: periodically back up the whole `data/` directory (SQLite + packages + session secret); with Docker, back up the mapped `/data` directory.

## 8. Troubleshooting

| Symptom | Check |
| --- | --- |
| Octop plugin/expert market reports temporarily unavailable | On the Octop host run `curl http://market.internal:9000/api/market/plugins` and confirm `"success": true` within 8 seconds; check that `OCTOP_PORTAL_ORIGIN` has no path |
| Card visible but install says no package | No ZIP uploaded for the entry; or `download_url` host/port differs from `OCTOP_MARKET_REMOTE_ORIGIN` (fix **System Settings → Public Origin**) |
| Version mismatch after install | Plugin `plugin.yaml` `id/version` or expert `manifest.json` `id` differs from registration — upload validates this; re-upload the matching ZIP after changing the version |
| Skill market still shows public content | `SKILL_MARKET_ORIGIN` is not in the `octop run` environment, or Octop was not restarted |
| Edits to an entry do not show up | Octop caches catalogs for ~30 seconds; wait briefly or restart Octop |
| Forgot admin password | Stop the service and delete the `admin_password` record in the `settings` table of `data/market.db` (or delete the whole `data/` to reset); next start restores `admin123` / `ADMIN_PASSWORD` |
