"""Octop 只读市场接口。

技能市场：
  GET /api/v1/search?q=&limit=
  GET /api/v1/showcase/{kind}          kind ∈ hot/featured/newest/recommended/trending/paid
  GET /api/v1/download?slug=

技能集（专家中心 / 技能包导入）：
  GET /api/v1/skillsets?page=&pageSize= 全量分页列表（SKILLSET_ORIGIN）
  GET /api/v1/skillsets/{slug}
  GET /api/v1/skillsets/{slug}/download
  GET /api/experts/hub?q=&scene=&skillset=1   专家中心卡片（字段同 Octop /api/experts/hub）
  GET /api/experts/hub/{slug}                 专家卡片详情 + content / quick_prompts

插件与专家市场：
  GET /api/market/plugins
  GET /api/market/experts
  GET /octop/market/plugins/{id}/{version}/{file}
  GET /octop/market/experts/{slug}/{version}/{file}

辅助：
  GET /icons/{kind}/{slug}.svg
"""
import io
import json
import re
import zipfile
from pathlib import Path

from flask import Blueprint, Response, current_app, jsonify, request, send_file

from config import SHOWCASE_KINDS
from db import get_categories, get_db, get_setting
from utils import (avatar_svg, build_zip_bytes, localized, parse_json)
from utils import now_iso

market_bp = Blueprint("market", __name__)

CATALOG_MAX_BYTES = 1024 * 1024


# ---------------------------------------------------------------------------
# 公共辅助
# ---------------------------------------------------------------------------
def get_origin():
    """对外源站：优先系统设置 public_origin，否则使用当前请求的 Host。"""
    db = get_db()
    origin = get_setting(db, "public_origin", "").strip().rstrip("/")
    if origin:
        return origin
    return request.url_root.rstrip("/")


def abs_url(path_or_url, origin=None):
    value = (path_or_url or "").strip()
    if not value:
        return ""
    if re.match(r"^https?://", value, re.I):
        return value
    return f"{origin or get_origin()}/{value.lstrip('/')}"


def package_abs(rel):
    """将数据库中的相对包路径解析为绝对路径，并防止目录穿越。"""
    if not rel:
        return None
    base = Path(current_app.config["PACKAGE_DIR"]).resolve()
    path = (base / rel).resolve()
    if path != base and base not in path.parents:
        return None
    return path


def skill_to_dict(row):
    origin = get_origin()
    labels = parse_json(row["labels"], {})
    icon = (row["icon_url"] or "").strip()
    if not icon:
        icon = f"{origin}/icons/skills/{row['slug']}.svg"
    else:
        icon = abs_url(icon, origin)
    data = {"slug": row["slug"]}
    if row["display_name"]:
        data["displayName"] = row["display_name"]
    if row["name"]:
        data["name"] = row["name"]
    if row["summary"]:
        data["summary"] = row["summary"]
    if row["description"]:
        data["description"] = row["description"]
    if row["version"]:
        data["version"] = str(row["version"])
    if row["description_zh"]:
        data["description_zh"] = row["description_zh"]
    data["iconUrl"] = icon
    data["downloads"] = int(row["downloads"] or 0)
    data["installs"] = int(row["installs"] or 0)
    data["stars"] = int(row["stars"] or 0)
    if row["category"]:
        data["category"] = row["category"]
    data["labels"] = labels if isinstance(labels, dict) else {}
    return data


def plugin_download_url(row, origin=None):
    override = (row["download_url"] or "").strip()
    if override:
        return override
    origin = origin or get_origin()
    pid, ver = row["plugin_id"], row["version"]
    return f"{origin}/octop/market/plugins/{pid}/{ver}/{pid}-{ver}.zip"


def expert_download_url(row, origin=None):
    override = (row["download_url"] or "").strip()
    if override:
        return override
    origin = origin or get_origin()
    slug, ver = row["slug"], row["version"]
    return f"{origin}/octop/market/experts/{slug}/{ver}/{slug}-{ver}.zip"


def plugin_to_dict(row, origin=None):
    origin = origin or get_origin()
    return {
        "id": row["plugin_id"],
        "version": row["version"],
        "name": localized(row["name_zh"], row["name_en"]),
        "description": localized(row["description_zh"], row["description_en"]),
        "kind": row["kind"] or "tool",
        "icon": row["icon"] or "🧩",
        "group": row["group_name"] or "",
        "requires": parse_json(row["requires"], []),
        "download_url": plugin_download_url(row, origin),
        "updated_at": row["updated_at"],
    }


def expert_to_dict(row, origin=None):
    origin = origin or get_origin()
    skill_slugs = parse_json(row["skill_slugs"], [])
    if not isinstance(skill_slugs, list):
        skill_slugs = []
    quick_prompts = parse_json(row["quick_prompts"], [])
    if not isinstance(quick_prompts, list):
        quick_prompts = []
    task_examples = parse_json(row["task_examples"], {"zh": [], "en": []})
    if not isinstance(task_examples, dict):
        task_examples = {"zh": [], "en": []}
    icon_url = (row["icon_url"] or "").strip()
    if icon_url:
        icon_url = abs_url(icon_url, origin)
    item = {
        "id": row["expert_id"] or row["slug"],
        "slug": row["slug"],
        "label": localized(row["label_zh"], row["label_en"]),
        "description": localized(row["description_zh"], row["description_en"]),
        "scene": row["scene"] or "",
        "sub_scene": row["sub_scene"] or "",
        "icon_url": icon_url,
        "icon_name": row["icon_name"] or "",
        "color": row["color"] or "",
        "skill_slugs": skill_slugs,
        "skill_count": int(row["skill_count"] or len(skill_slugs)),
        "content": localized(row["content_zh"], row["content_en"]),
        "quick_prompts": quick_prompts,
        "task_examples": task_examples,
        "download_url": expert_download_url(row, origin),
        "updated_at": row["updated_at"],
    }
    welcome = localized(row["welcome_message_zh"], row["welcome_message_en"])
    if welcome:
        item["welcome_message"] = welcome
    return item


# ---------------------------------------------------------------------------
# 技能市场
# ---------------------------------------------------------------------------
@market_bp.get("/api/v1/search")
def search_skills():
    q = (request.args.get("q") or "").strip()
    try:
        limit = int(request.args.get("limit", 20))
    except (TypeError, ValueError):
        limit = 20
    limit = max(1, min(100, limit))
    db = get_db()
    if q:
        like = f"%{q}%"
        rows = db.execute(
            """SELECT * FROM skills WHERE published = 1 AND (
                   slug LIKE ? OR display_name LIKE ? OR name LIKE ? OR summary LIKE ?
                   OR description LIKE ? OR description_zh LIKE ? OR category LIKE ?
                   OR labels LIKE ?)
               ORDER BY downloads DESC, stars DESC, updated_at DESC, id ASC LIMIT ?""",
            (like, like, like, like, like, like, like, like, limit),
        ).fetchall()
    else:
        rows = db.execute(
            """SELECT * FROM skills WHERE published = 1
               ORDER BY downloads DESC, stars DESC, updated_at DESC, id ASC LIMIT ?""",
            (limit,),
        ).fetchall()
    return jsonify({"results": [skill_to_dict(r) for r in rows]})


@market_bp.get("/api/v1/showcase/<kind>")
def showcase_skills(kind):
    if kind not in SHOWCASE_KINDS:
        return jsonify({"error": "unknown showcase kind"}), 404
    db = get_db()
    configured = db.execute(
        "SELECT COUNT(*) AS c FROM skill_rankings WHERE kind = ?", (kind,)
    ).fetchone()["c"]
    if configured:
        rows = db.execute(
            """SELECT s.* FROM skill_rankings r JOIN skills s ON s.id = r.skill_id
               WHERE r.kind = ? AND s.published = 1
               ORDER BY r.sort ASC, s.downloads DESC, s.id ASC LIMIT 100""",
            (kind,),
        ).fetchall()
    else:
        # 未显式配置榜单时自动兜底
        if kind == "newest":
            order = "created_at DESC, id DESC"
        elif kind == "featured":
            order = "stars DESC, downloads DESC"
        elif kind == "trending":
            order = "installs DESC, downloads DESC"
        else:
            order = "downloads DESC, installs DESC, id ASC"
        rows = db.execute(
            f"SELECT * FROM skills WHERE published = 1 ORDER BY {order} LIMIT 100"
        ).fetchall()
    skills = [skill_to_dict(r) for r in rows]
    return jsonify({"section": kind, "total": len(skills), "skills": skills})


@market_bp.get("/api/v1/download")
def download_skill():
    slug = (request.args.get("slug") or "").strip()
    if not slug:
        return jsonify({"error": "slug is required"}), 404
    db = get_db()
    row = db.execute(
        "SELECT * FROM skills WHERE slug = ? AND published = 1", (slug,)
    ).fetchone()
    path = package_abs(row["package_file"]) if row and row["package_file"] else None
    if not path or not path.is_file():
        return jsonify({"error": "skill package not found"}), 404
    return send_file(
        str(path), mimetype="application/zip", as_attachment=True,
        download_name=f"{row['slug']}-{row['version']}.zip", max_age=0,
    )


# ---------------------------------------------------------------------------
# 技能集（技能包导入 / 专家中心）
# ---------------------------------------------------------------------------
def skillset_skill_slugs(row):
    slugs = parse_json(row["skill_slugs"], [])
    if not isinstance(slugs, list):
        return []
    return [str(s).strip() for s in slugs if str(s).strip()]


def skillset_icon_url(row, origin=None):
    origin = origin or get_origin()
    icon = (row["icon_url"] or "").strip()
    if icon:
        return abs_url(icon, origin)
    return f"{origin}/icons/skillsets/{row['slug']}.svg"


def skillset_to_dict(row, origin=None, *, always_slugs=False):
    """技能集对外字段（详情与列表共用）。

    always_slugs=True 时即使 skillSlugs 为空也返回空数组（列表场景需要）；
    详情场景保持省略，让 Octop 改为下载 /download 压缩包读取 manifest。
    """
    origin = origin or get_origin()
    slugs = skillset_skill_slugs(row)
    name_zh = row["display_name"] or row["name"] or row["slug"]
    name_en = row["display_name_en"] or row["name"] or ""
    summary = row["summary"] or row["description"] or ""
    summary_en = row["summary_en"] or ""
    data = {
        "slug": row["slug"],
        "displayName": name_zh,
        "name": row["name"] or name_zh,
        "displayNameEn": name_en,
        "summary": summary,
        "iconUrl": skillset_icon_url(row, origin),
        "scene": row["scene"] or "",
        "subScene": row["sub_scene"] or "",
        "skillCount": len(slugs),
    }
    if row["description"] or summary:
        data["description"] = row["description"] or summary
    if summary_en:
        data["summaryEn"] = summary_en
    if row["content_zh"]:
        data["content"] = row["content_zh"]
    if row["content_en"]:
        data["contentEn"] = row["content_en"]
    if row["workflow_md"]:
        data["workflowMd"] = row["workflow_md"]
    if slugs or always_slugs:
        data["skillSlugs"] = slugs
    return data


def _ordered_scenes(present, categories):
    """按后台分类顺序输出场景列表；不在配置中的历史值排在后面。"""
    known = [s for s in categories if s in present]
    rest = sorted(s for s in present if s and s not in categories)
    return known + rest


@market_bp.get("/api/v1/skillsets")
def skillsets_index():
    """技能集全量分页列表：Octop 拉取后用来过滤「从技能市场导入」的专家卡片。"""
    try:
        page = int(request.args.get("page", 1))
    except (TypeError, ValueError):
        page = 1
    page = max(1, page)
    raw_size = request.args.get("pageSize", request.args.get("page_size", 20))
    try:
        page_size = int(raw_size)
    except (TypeError, ValueError):
        page_size = 20
    page_size = max(1, min(200, page_size))

    db = get_db()
    origin = get_origin()
    total = db.execute(
        "SELECT COUNT(*) AS c FROM skillsets WHERE published = 1"
    ).fetchone()["c"]
    rows = db.execute(
        """SELECT * FROM skillsets WHERE published = 1
           ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?""",
        (page_size, (page - 1) * page_size),
    ).fetchall()
    items = [skillset_to_dict(r, origin, always_slugs=True) for r in rows]
    scene_rows = db.execute(
        "SELECT DISTINCT scene FROM skillsets WHERE published = 1 AND scene <> ''"
    ).fetchall()
    scenes = _ordered_scenes({r["scene"] for r in scene_rows}, get_categories(db))
    return jsonify({
        "skillSets": items,
        "total": total,
        "page": page,
        "pageSize": page_size,
        "scenes": scenes,
    })


def _hub_localized(zh, en):
    return {"zh": zh or "", "en": en or ""}


def _hub_quick_prompts(raw):
    """把库里的 quick_prompts 规范成 Octop QuickPromptResponse 结构。"""
    prompts = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue

        def pair(key):
            value = item.get(key)
            if isinstance(value, dict):
                return {"zh": str(value.get("zh") or ""), "en": str(value.get("en") or "")}
            text = "" if value is None else str(value)
            return {"zh": text, "en": text}

        color = item.get("color")
        icon_name = item.get("icon_name")
        prompts.append({
            "title": pair("title"),
            "description": pair("description"),
            "prompt": pair("prompt"),
            "color": color if isinstance(color, str) and color else "#e8f4ff",
            "icon_name": icon_name if isinstance(icon_name, str) and icon_name else None,
        })
    return prompts


def _hub_task_examples(raw):
    """只保留有内容的 zh / en 列表；都没有时返回 None。"""
    if not isinstance(raw, dict):
        return None
    out = {}
    for key in ("zh", "en"):
        values = raw.get(key)
        if not isinstance(values, list):
            continue
        texts = [str(v) for v in values if isinstance(v, str) and v]
        if texts:
            out[key] = texts
    return out or None


def expert_hub_item(row, origin=None, *, include_content=False):
    """Octop ExpertHubItemResponse 结构（/api/experts/hub 与 /api/experts/hub/{slug}）。"""
    origin = origin or get_origin()
    slugs = parse_json(row["skill_slugs"], [])
    slugs = [str(s) for s in slugs if isinstance(s, str)] if isinstance(slugs, list) else []
    icon_url = (row["icon_url"] or "").strip()
    if icon_url:
        icon_url = abs_url(icon_url, origin)
    else:
        icon_url = f"{origin}/icons/experts/{row['slug']}.svg"
    item = {
        "id": row["expert_id"] or row["slug"],
        "slug": row["slug"],
        "label": _hub_localized(row["label_zh"], row["label_en"]),
        "description": _hub_localized(row["description_zh"], row["description_en"]),
        "scene": row["scene"] or "",
        "sub_scene": row["sub_scene"] or "",
        "icon_url": icon_url,
        "icon_name": row["icon_name"] or None,
        "color": row["color"] or None,
        "skill_slugs": slugs,
        "skill_count": int(row["skill_count"] or len(slugs)),
        "source": "portal",
        "featured": bool(row["featured"]),
        "task_examples": _hub_task_examples(parse_json(row["task_examples"], {})),
    }
    if include_content:
        has_content = bool((row["content_zh"] or "").strip() or (row["content_en"] or "").strip())
        item["content"] = (
            _hub_localized(row["content_zh"], row["content_en"]) if has_content else None
        )
        item["quick_prompts"] = _hub_quick_prompts(parse_json(row["quick_prompts"], []))
    return item


def _hub_haystack(item):
    """与 Octop list_market_experts 的搜索字段保持一致。"""
    return " ".join([
        item["slug"],
        item["label"]["zh"], item["label"]["en"],
        item["description"]["zh"], item["description"]["en"],
        item["scene"], item["sub_scene"],
    ]).lower()


@market_bp.get("/api/experts/hub")
def experts_hub():
    """专家中心卡片列表：?q=&scene=&skillset=1。

    - q：关键字，匹配 slug / 名称 / 简介 / 场景（中英文）
    - scene：场景精确过滤
    - skillset=true|1：只保留在技能集目录里也有同名 slug 的卡片（技能包市场用）
    返回 {"items": [...], "scenes": [...]}，字段与 Octop /api/experts/hub 一致。
    """
    q = (request.args.get("q") or "").strip().lower()
    scene = (request.args.get("scene") or "").strip().lower()
    skillset_only = (request.args.get("skillset") or "").strip().lower() in ("1", "true", "yes", "on")
    db = get_db()
    origin = get_origin()
    rows = db.execute(
        "SELECT * FROM experts WHERE published = 1 ORDER BY updated_at DESC, id DESC"
    ).fetchall()
    if skillset_only:
        skillset_slugs = {
            r["slug"] for r in db.execute("SELECT slug FROM skillsets WHERE published = 1").fetchall()
        }
        rows = [r for r in rows if r["slug"] in skillset_slugs]
    scenes = _ordered_scenes(
        {(r["scene"] or "").strip() for r in rows if (r["scene"] or "").strip()},
        get_categories(db),
    )
    items = [expert_hub_item(r, origin) for r in rows]
    if scene:
        items = [it for it in items if it["scene"].lower() == scene]
    if q:
        items = [it for it in items if q in _hub_haystack(it)]
    return jsonify({"items": items, "scenes": scenes})


@market_bp.get("/api/experts/hub/<slug>")
def experts_hub_detail(slug):
    """专家中心卡片详情：在卡片字段基础上追加 content 与 quick_prompts。"""
    db = get_db()
    row = db.execute(
        "SELECT * FROM experts WHERE slug = ? AND published = 1", (slug,)
    ).fetchone()
    if not row:
        return jsonify({"error": "expert not found"}), 404
    return jsonify(expert_hub_item(row, include_content=True))


@market_bp.post("/api/experts/hub/<slug>/install")
def experts_hub_install(slug):
    """安装（创建智能体）由 Octop 运行时完成，市场只提供目录与安装包。"""
    return jsonify({
        "error": "install_not_supported",
        "message": (
            "安装接口由 Octop 提供：请将本站配置为 OCTOP_PORTAL_ORIGIN / SKILLSET_ORIGIN，"
            "由 Octop 的 POST /api/experts/hub/{slug}/install 创建智能体。"
        ),
    }), 501


@market_bp.get("/api/v1/skillsets/<slug>")
def skillset_detail(slug):
    db = get_db()
    row = db.execute(
        "SELECT * FROM skillsets WHERE slug = ? AND published = 1", (slug,)
    ).fetchone()
    if not row:
        return jsonify({"error": "skillset not found"}), 404
    return jsonify(skillset_to_dict(row))


@market_bp.get("/api/v1/skillsets/<slug>/download")
def skillset_download(slug):
    db = get_db()
    row = db.execute(
        "SELECT * FROM skillsets WHERE slug = ? AND published = 1", (slug,)
    ).fetchone()
    if not row:
        return jsonify({"error": "skillset not found"}), 404
    rel = (row["package_file"] or "").strip()
    if rel:
        path = package_abs(rel)
        if path and path.is_file():
            return send_file(
                str(path), mimetype="application/zip", as_attachment=True,
                download_name=f"{slug}.zip", max_age=0,
            )
    # 没有上传包时动态生成：manifest.json + skillsets/{slug}.md
    skill_slugs = skillset_skill_slugs(row)
    manifest = {
        "slug": slug,
        "name": row["name"] or row["display_name"] or slug,
        "displayName": row["display_name"] or row["name"] or slug,
        "skillSlugs": skill_slugs,
        "skillSets": [{"slug": slug, "name": row["name"] or slug, "skillSlugs": skill_slugs}],
    }
    workflow = (row["workflow_md"] or "").strip()
    if not workflow:
        workflow = f"# {row['display_name'] or slug}\n\n{row['summary'] or row['description'] or ''}\n"
    files = {
        "manifest.json": json.dumps(manifest, ensure_ascii=False, indent=2),
        f"skillsets/{slug}.md": workflow,
        "identify.md": f"# {row['display_name'] or slug}\n\n{row['summary'] or ''}\n",
    }
    buf = io.BytesIO(build_zip_bytes(files))
    return send_file(
        buf, mimetype="application/zip", as_attachment=True,
        download_name=f"{slug}.zip", max_age=0,
    )


# ---------------------------------------------------------------------------
# 插件与专家市场
# ---------------------------------------------------------------------------
@market_bp.get("/api/market/plugins")
def market_plugins():
    db = get_db()
    origin = get_origin()
    rows = db.execute(
        "SELECT * FROM plugins WHERE published = 1 ORDER BY updated_at DESC, id DESC"
    ).fetchall()
    items = [plugin_to_dict(r, origin) for r in rows]
    return jsonify({"success": True, "data": {"items": items}})


@market_bp.get("/api/market/experts")
def market_experts():
    db = get_db()
    origin = get_origin()
    rows = db.execute(
        "SELECT * FROM experts WHERE published = 1 ORDER BY updated_at DESC, id DESC"
    ).fetchall()
    items = [expert_to_dict(r, origin) for r in rows]
    return jsonify({"success": True, "data": {"items": items}})


@market_bp.get("/octop/market/plugins/<pid>/<version>/<filename>")
def serve_plugin_package(pid, version, filename):
    db = get_db()
    row = db.execute(
        "SELECT * FROM plugins WHERE plugin_id = ? AND published = 1", (pid,)
    ).fetchone()
    if not row or not row["package_file"]:
        return jsonify({"error": "package not found"}), 404
    expected = f"{row['plugin_id']}-{row['version']}.zip"
    if version != row["version"] or filename != expected:
        return jsonify({"error": "package not found"}), 404
    path = package_abs(row["package_file"])
    if not path or not path.is_file():
        return jsonify({"error": "package not found"}), 404
    return send_file(str(path), mimetype="application/zip", as_attachment=True,
                     download_name=expected, max_age=0)


@market_bp.get("/octop/market/experts/<slug>/<version>/<filename>")
def serve_expert_package(slug, version, filename):
    db = get_db()
    row = db.execute(
        "SELECT * FROM experts WHERE slug = ? AND published = 1", (slug,)
    ).fetchone()
    if not row or not row["package_file"]:
        return jsonify({"error": "package not found"}), 404
    expected = f"{row['slug']}-{row['version']}.zip"
    if version != row["version"] or filename != expected:
        return jsonify({"error": "package not found"}), 404
    path = package_abs(row["package_file"])
    if not path or not path.is_file():
        return jsonify({"error": "package not found"}), 404
    return send_file(str(path), mimetype="application/zip", as_attachment=True,
                     download_name=expected, max_age=0)


# ---------------------------------------------------------------------------
# 本地头像图标（浏览器可直接加载，不依赖公网）
# ---------------------------------------------------------------------------
@market_bp.get("/icons/<kind>/<slug>.svg")
def icon_svg(kind, slug):
    if kind not in ("skills", "plugins", "experts", "skillsets"):
        return jsonify({"error": "not found"}), 404
    db = get_db()
    label = slug
    if kind == "skills":
        row = db.execute("SELECT display_name, name FROM skills WHERE slug = ?", (slug,)).fetchone()
        if row:
            label = row["display_name"] or row["name"] or slug
    elif kind == "plugins":
        row = db.execute("SELECT name_zh, name_en FROM plugins WHERE plugin_id = ?", (slug,)).fetchone()
        if row:
            label = row["name_zh"] or row["name_en"] or slug
    elif kind == "skillsets":
        row = db.execute("SELECT display_name, name FROM skillsets WHERE slug = ?", (slug,)).fetchone()
        if row:
            label = row["display_name"] or row["name"] or slug
    else:
        row = db.execute("SELECT label_zh, label_en FROM experts WHERE slug = ?", (slug,)).fetchone()
        if row:
            label = row["label_zh"] or row["label_en"] or slug
    svg = avatar_svg(label)
    resp = Response(svg, mimetype="image/svg+xml")
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp
