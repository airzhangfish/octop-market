"""后台管理接口，统一前缀 /admin/api。"""
import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

from flask import Blueprint, current_app, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from config import (CATEGORIES, DEFAULT_FOOTER_TEXT, DEFAULT_HERO_BRAND, DEFAULT_HERO_ICON,
                    DEFAULT_HERO_SUBTITLE, DEFAULT_HERO_TITLE, DEFAULT_SYSTEM_NAME,
                    MAX_CATEGORIES, MAX_CATEGORY_NAME_LENGTH, MAX_FOOTER_TEXT_LENGTH,
                    MAX_HERO_FIELD_LENGTH, MAX_OTHER_ZIP_BYTES, MAX_SKILL_ZIP_BYTES,
                    MAX_SYSTEM_NAME_LENGTH, RANKING_KINDS, SHOWCASE_KINDS, normalize_category)
from db import (category_usage, delete_category_records, get_categories, get_db,
                get_setting, rename_category_records, save_categories, set_setting)
from market_api import (expert_download_url, package_abs, plugin_download_url)
from seed import sync_skillset_experts
from utils import (inspect_zip_bytes, is_http_url, loc_parts, localized, now_iso,
                   parse_json, parse_simple_yaml, read_zip_text, to_bool, to_int,
                   to_list, validate_slug, zip_root_file)

admin_bp = Blueprint("admin", __name__, url_prefix="/admin/api")


# ---------------------------------------------------------------------------
# 基础辅助
# ---------------------------------------------------------------------------
def _body():
    return request.get_json(silent=True) or {}


def ok(data=None, **extra):
    payload = {"ok": True}
    if data is not None:
        payload["data"] = data
    payload.update(extra)
    return jsonify(payload)


def fail(message, code=400):
    return jsonify({"ok": False, "error": message}), code


def login_required(fn):
    def wrapper(*args, **kwargs):
        if not session.get("is_admin"):
            return fail("未登录或会话已过期", 401)
        return fn(*args, **kwargs)
    wrapper.__name__ = fn.__name__
    return wrapper


def _pkg_dir():
    return Path(current_app.config["PACKAGE_DIR"])


def _category(db, value):
    """按后台当前生效的分类列表归一分类值。"""
    return normalize_category(value, get_categories(db))


def _save_package(rel, data):
    path = _pkg_dir() / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return rel


def _delete_package(rel):
    if not rel:
        return
    base = _pkg_dir().resolve()
    path = (base / rel).resolve()
    if base not in path.parents:
        return
    try:
        if path.is_file():
            path.unlink()
        parent = path.parent
        while parent != base and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent
    except OSError:
        pass


def _relocate_package(old_rel, new_rel):
    """包路径随 slug/version 变化时移动文件，返回新的相对路径。"""
    if not old_rel:
        return ""
    if old_rel == new_rel:
        return old_rel
    base = _pkg_dir().resolve()
    old_path = (base / old_rel).resolve()
    new_path = (base / new_rel).resolve()
    if base not in old_path.parents or base not in new_path.parents:
        return old_rel
    if not old_path.is_file():
        return ""
    new_path.parent.mkdir(parents=True, exist_ok=True)
    if new_path.exists() and new_path != old_path:
        new_path.unlink()
    try:
        os.replace(old_path, new_path)
    except OSError:
        # Windows 下若旧文件正被其他进程读取，退化为复制 + 尽力删除
        import shutil
        shutil.copyfile(old_path, new_path)
        try:
            old_path.unlink()
        except OSError:
            pass
    parent = old_path.parent
    while parent != base and parent.is_dir() and not any(parent.iterdir()):
        parent.rmdir()
        parent = parent.parent
    return new_rel


def _package_state(rel):
    if not rel:
        return False, 0
    path = package_abs(rel)
    if path and path.is_file():
        return True, path.stat().st_size
    return False, 0


def _read_zip(max_bytes):
    f = request.files.get("file")
    if not f or not f.filename:
        return None, None, "请选择要上传的 ZIP 文件"
    data = f.read()
    if not data:
        return None, None, "上传文件为空"
    okz, err, names = inspect_zip_bytes(data, max_bytes)
    if not okz:
        return None, None, err
    return data, names, None


def _coerce_labels(value):
    """labels 必须是 JSON 对象；非法返回 None。"""
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return {}
        try:
            parsed = json.loads(text)
        except ValueError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def _coerce_prompts(value):
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            value = json.loads(text)
        except ValueError:
            return None
    if not isinstance(value, list):
        return None
    return [p for p in value if isinstance(p, dict)]


def _coerce_task_examples(value):
    if value is None:
        return {"zh": [], "en": []}
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return {"zh": [], "en": []}
        try:
            value = json.loads(text)
        except ValueError:
            return None
    if not isinstance(value, dict):
        return None
    return {"zh": to_list(value.get("zh", [])), "en": to_list(value.get("en", []))}


def _unify_prompts(prompts):
    """快捷提示里的 Localized 字段统一折叠为单语字符串（前后端只填一份）。"""
    out = []
    for p in prompts or []:
        if not isinstance(p, dict):
            continue
        item = dict(p)
        for key in ("title", "description", "prompt"):
            val = item.get(key)
            if isinstance(val, dict):
                item[key] = str(val.get("zh") or val.get("en") or "")
        out.append(item)
    return out


def _unify_examples(examples):
    """任务示例只填一份，后台同时写入 zh / en 两个列表。"""
    zh = to_list((examples or {}).get("zh", []))
    return {"zh": zh, "en": list(zh)}


# ---------------------------------------------------------------------------
# 登录 / 会话
# ---------------------------------------------------------------------------
@admin_bp.post("/login")
def login():
    data = _body()
    password = str(data.get("password") or "")
    db = get_db()
    stored = get_setting(db, "admin_password", "")
    if not stored or not check_password_hash(stored, password):
        return fail("密码不正确", 401)
    session["is_admin"] = True
    session.permanent = True
    return ok({"authenticated": True})


@admin_bp.post("/logout")
def logout():
    session.clear()
    return ok({"authenticated": False})


@admin_bp.get("/me")
def me():
    return ok({"authenticated": bool(session.get("is_admin"))})


# ---------------------------------------------------------------------------
# 概览
# ---------------------------------------------------------------------------
def _scalar(db, sql, params=()):
    row = db.execute(sql, params).fetchone()
    return row[0] if row else 0


@admin_bp.get("/overview")
@login_required
def overview():
    db = get_db()
    ranking_counts = {}
    for kind in SHOWCASE_KINDS:
        ranking_counts[kind] = _scalar(
            db, "SELECT COUNT(*) FROM skill_rankings r JOIN skills s ON s.id=r.skill_id "
                "WHERE r.kind=? AND s.published=1", (kind,))
    pkg_dir = _pkg_dir()
    package_files = 0
    package_bytes = 0
    if pkg_dir.is_dir():
        for p in pkg_dir.rglob("*"):
            if p.is_file():
                package_files += 1
                package_bytes += p.stat().st_size
    db_path = Path(current_app.config["DB_PATH"])
    data = {
        "skills": {
            "total": _scalar(db, "SELECT COUNT(*) FROM skills"),
            "published": _scalar(db, "SELECT COUNT(*) FROM skills WHERE published=1"),
            "with_package": _scalar(db, "SELECT COUNT(*) FROM skills WHERE package_file<>''"),
        },
        "skillsets": {
            "total": _scalar(db, "SELECT COUNT(*) FROM skillsets"),
            "published": _scalar(db, "SELECT COUNT(*) FROM skillsets WHERE published=1"),
            "with_package": _scalar(db, "SELECT COUNT(*) FROM skillsets WHERE package_file<>''"),
        },
        "plugins": {
            "total": _scalar(db, "SELECT COUNT(*) FROM plugins"),
            "published": _scalar(db, "SELECT COUNT(*) FROM plugins WHERE published=1"),
            "with_package": _scalar(db, "SELECT COUNT(*) FROM plugins WHERE package_file<>''"),
        },
        "experts": {
            "total": _scalar(db, "SELECT COUNT(*) FROM experts"),
            "published": _scalar(db, "SELECT COUNT(*) FROM experts WHERE published=1"),
            "with_package": _scalar(db, "SELECT COUNT(*) FROM experts WHERE package_file<>''"),
        },
        "rankings": ranking_counts,
        "storage": {"package_files": package_files, "package_bytes": package_bytes,
                    "db_bytes": db_path.stat().st_size if db_path.is_file() else 0},
        "public_origin": get_setting(db, "public_origin", ""),
        "effective_origin": request.url_root.rstrip("/"),
    }
    return ok(data)


# ---------------------------------------------------------------------------
# 系统设置
# ---------------------------------------------------------------------------
def _settings_payload():
    db = get_db()
    origin = request.url_root.rstrip("/")
    stored = get_setting(db, "admin_password", "")
    flag = get_setting(db, "password_is_default", "")
    if flag == "":
        # 兼容旧库：仅首次计算一次并落盘
        flag = "1" if (stored and check_password_hash(stored, "admin123")) else "0"
        set_setting(db, "password_is_default", flag)
        db.commit()
    categories = get_categories(db)
    usage = category_usage(db)
    return {
        "system_name": get_setting(db, "system_name", DEFAULT_SYSTEM_NAME),
        "max_system_name_length": MAX_SYSTEM_NAME_LENGTH,
        "hero_icon": get_setting(db, "hero_icon", DEFAULT_HERO_ICON),
        "hero_brand": get_setting(db, "hero_brand", DEFAULT_HERO_BRAND),
        "hero_title": get_setting(db, "hero_title", DEFAULT_HERO_TITLE),
        "hero_subtitle": get_setting(db, "hero_subtitle", DEFAULT_HERO_SUBTITLE),
        "max_hero_field_length": MAX_HERO_FIELD_LENGTH,
        "footer_text": get_setting(db, "footer_text", ""),
        "default_footer_text": DEFAULT_FOOTER_TEXT,
        "max_footer_text_length": MAX_FOOTER_TEXT_LENGTH,
        "public_origin": get_setting(db, "public_origin", ""),
        "effective_origin": origin,
        "env": {
            "SKILL_MARKET_ORIGIN": origin,
            "SKILLSET_ORIGIN": origin,
            "OCTOP_PORTAL_ORIGIN": origin,
            "OCTOP_MARKET_REMOTE_ORIGIN": origin,
        },
        "categories": categories,
        "plugin_groups": categories,
        "expert_scenes": categories,
        "category_usage": usage,
        "max_categories": MAX_CATEGORIES,
        "max_category_name_length": MAX_CATEGORY_NAME_LENGTH,
        "showcase_kinds": list(RANKING_KINDS),
        "using_default_password": flag == "1",
        "data_dir": str(current_app.config["DATA_DIR"]),
    }


@admin_bp.get("/settings")
@login_required
def settings_get():
    return ok(_settings_payload())


@admin_bp.put("/settings")
@login_required
def settings_put():
    db = get_db()
    data = _body()
    messages = []

    if "system_name" in data:
        name = str(data.get("system_name") or "").strip()
        if len(name) > MAX_SYSTEM_NAME_LENGTH:
            return fail(f"系统名称不能超过 {MAX_SYSTEM_NAME_LENGTH} 个字符")
        set_setting(db, "system_name", name or DEFAULT_SYSTEM_NAME)
        messages.append("系统名称已保存")

    hero_fields = (
        ("hero_icon", DEFAULT_HERO_ICON),
        ("hero_brand", DEFAULT_HERO_BRAND),
        ("hero_title", DEFAULT_HERO_TITLE),
        ("hero_subtitle", DEFAULT_HERO_SUBTITLE),
    )
    for key, default in hero_fields:
        if key in data:
            value = str(data.get(key) or "").strip()
            if len(value) > MAX_HERO_FIELD_LENGTH:
                return fail(f"{key} 不能超过 {MAX_HERO_FIELD_LENGTH} 个字符")
            if key == "hero_icon" and value and not is_http_url(value):
                # 允许 emoji / 简短图标文字，也允许 http(s) 图片地址
                if len(value) > 32:
                    return fail("hero_icon 图标文字过长（最多 32 个字符，或使用 http(s) 图片地址）")
            set_setting(db, key, value or default)
            messages.append("门面定制已保存")

    if "footer_text" in data:
        footer = str(data.get("footer_text") or "").strip()
        if len(footer) > MAX_FOOTER_TEXT_LENGTH:
            return fail(f"页脚文案不能超过 {MAX_FOOTER_TEXT_LENGTH} 个字符")
        # 留空则回退默认模板（{system_name} 自动替换为系统名称）
        set_setting(db, "footer_text", footer)
        messages.append("页脚文案已保存")

    if "public_origin" in data:
        raw = str(data.get("public_origin") or "").strip().rstrip("/")
        if raw:
            parsed = urlparse(raw)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                return fail("对外源站地址须以 http:// 或 https:// 开头，并包含主机名（可带端口）")
            if parsed.path not in ("", "/") or parsed.query or parsed.fragment or parsed.username:
                return fail("只写协议、主机和端口，不要带路径、查询参数或账号信息")
            raw = f"{parsed.scheme}://{parsed.netloc}"
        set_setting(db, "public_origin", raw)
        messages.append("对外源站地址已保存")

    new_password = data.get("new_password")
    if new_password not in (None, ""):
        current = str(data.get("current_password") or "")
        stored = get_setting(db, "admin_password", "")
        if not stored or not check_password_hash(stored, current):
            return fail("当前密码不正确")
        new_password = str(new_password)
        if len(new_password) < 4:
            return fail("新密码长度至少 4 位")
        set_setting(db, "admin_password", generate_password_hash(new_password, method="pbkdf2:sha256:200000"))
        set_setting(db, "password_is_default", "0")
        messages.append("管理员密码已更新")

    db.commit()
    result = _settings_payload()
    result["messages"] = messages
    return ok(result)


# ---------------------------------------------------------------------------
# 分类管理（增删改分类，编辑时同步更新技能 / 技能包 / 插件 / 专家的分类）
# ---------------------------------------------------------------------------
def _clean_category_name(value):
    name = str(value or "").strip()
    if not name:
        return None, "分类名称不能为空"
    if len(name) > MAX_CATEGORY_NAME_LENGTH:
        return None, f"分类名称不能超过 {MAX_CATEGORY_NAME_LENGTH} 个字符"
    if any(ch in name for ch in "\r\n\t"):
        return None, "分类名称不能包含换行或制表符"
    return name, None


def _categories_payload(db):
    return {
        "categories": get_categories(db),
        "usage": category_usage(db),
        "default_categories": list(CATEGORIES),
        "max_categories": MAX_CATEGORIES,
        "max_category_name_length": MAX_CATEGORY_NAME_LENGTH,
    }


@admin_bp.get("/categories")
@login_required
def categories_get():
    return ok(_categories_payload(get_db()))


@admin_bp.post("/categories")
@login_required
def categories_create():
    db = get_db()
    name, err = _clean_category_name(_body().get("name"))
    if err:
        return fail(err)
    cats = get_categories(db)
    if len(cats) >= MAX_CATEGORIES:
        return fail(f"最多只能配置 {MAX_CATEGORIES} 个分类")
    if any(c.casefold() == name.casefold() for c in cats):
        return fail("分类名称已存在")
    cats.append(name)
    save_categories(db, cats)
    db.commit()
    payload = _categories_payload(db)
    payload["message"] = f"分类「{name}」已添加"
    return ok(payload)


@admin_bp.put("/categories")
@login_required
def categories_rename():
    db = get_db()
    data = _body()
    old_name, err = _clean_category_name(data.get("old_name"))
    if err:
        return fail(err)
    new_name, err = _clean_category_name(data.get("new_name"))
    if err:
        return fail(err)
    cats = get_categories(db)
    if old_name not in cats:
        return fail("分类不存在或已被修改，请刷新后重试", 404)
    if old_name == new_name:
        payload = _categories_payload(db)
        payload["synced"] = {"skills": 0, "skillsets": 0, "plugins": 0, "experts": 0, "total": 0}
        payload["message"] = "分类名称未变化"
        return ok(payload)
    if any(c.casefold() == new_name.casefold() for c in cats):
        return fail("分类名称已存在")
    counts = rename_category_records(db, old_name, new_name)
    db.commit()
    payload = _categories_payload(db)
    payload["synced"] = counts
    payload["message"] = f"分类「{old_name}」已改为「{new_name}」，同步更新 {counts['total']} 个条目"
    return ok(payload)


@admin_bp.delete("/categories")
@login_required
def categories_delete():
    db = get_db()
    data = _body()
    name, err = _clean_category_name(data.get("name"))
    if err:
        return fail(err)
    cats = get_categories(db)
    if name not in cats:
        return fail("分类不存在或已被修改，请刷新后重试", 404)
    if len(cats) <= 1:
        return fail("至少需要保留一个分类")
    move_to = str(data.get("move_to") or "").strip()
    usage = category_usage(db).get(name, {}) or {}
    total = int(usage.get("total") or 0)
    if total > 0 and not move_to:
        return fail(
            f"分类「{name}」下还有 {total} 个条目（技能 {usage.get('skills', 0)}、"
            f"技能包 {usage.get('skillsets', 0)}、插件 {usage.get('plugins', 0)}、"
            f"专家 {usage.get('experts', 0)}），请先指定要迁移到的分类"
        )
    if move_to:
        if move_to == name or move_to not in cats:
            return fail("迁移目标分类不存在")
    counts = delete_category_records(db, name, move_to if total > 0 else None)
    db.commit()
    payload = _categories_payload(db)
    payload["moved"] = counts
    suffix = f"，{counts['total']} 个条目已迁移到「{move_to}」" if counts["total"] else ""
    payload["message"] = f"分类「{name}」已删除{suffix}"
    return ok(payload)


# ---------------------------------------------------------------------------
# 技能
# ---------------------------------------------------------------------------
def _save_skill_rankings(db, skill_id):
    """后台写死所属榜单：热门、精选、最新、推荐（前端不提供填写）。"""
    db.execute("DELETE FROM skill_rankings WHERE skill_id = ?", (skill_id,))
    for order, kind in enumerate(RANKING_KINDS):
        db.execute(
            "INSERT INTO skill_rankings(skill_id, kind, sort) VALUES (?,?,?)",
            (skill_id, kind, order),
        )


def _skill_admin_dict(db, row):
    kinds = [r["kind"] for r in db.execute(
        "SELECT kind FROM skill_rankings WHERE skill_id = ? ORDER BY sort ASC, kind ASC",
        (row["id"],))]
    has_pkg, size = _package_state(row["package_file"])
    labels = parse_json(row["labels"], {})
    return {
        "id": row["id"], "slug": row["slug"], "display_name": row["display_name"],
        "name": row["name"], "summary": row["summary"], "description": row["description"],
        "description_zh": row["description_zh"], "version": row["version"],
        "icon_url": row["icon_url"], "downloads": row["downloads"],
        "installs": row["installs"], "stars": row["stars"], "category": row["category"],
        "labels": labels if isinstance(labels, dict) else {},
        "package_file": row["package_file"], "has_package": has_pkg, "package_size": size,
        "rankings": kinds, "published": bool(row["published"]),
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }


@admin_bp.get("/skills")
@login_required
def skills_list():
    db = get_db()
    rows = db.execute("SELECT * FROM skills ORDER BY updated_at DESC, id DESC").fetchall()
    return ok([_skill_admin_dict(db, r) for r in rows])


@admin_bp.post("/skills")
@login_required
def skills_create():
    data = _body()
    db = get_db()
    slug = str(data.get("slug") or "").strip()
    if not validate_slug(slug):
        return fail("slug 不合法：须以字母或数字开头，只能包含字母、数字、点、下划线、短横线，最长 81 个字符")
    if db.execute("SELECT 1 FROM skills WHERE slug = ?", (slug,)).fetchone():
        return fail("slug 已存在")
    labels = _coerce_labels(data.get("labels"))
    if labels is None:
        return fail("labels 必须是 JSON 对象，例如 {\"official\": true}")
    now = now_iso()
    display_name = str(data.get("display_name") or "").strip()
    description = str(data.get("description") or "").strip()
    cur = db.execute(
        """INSERT INTO skills
           (slug, display_name, name, summary, description, description_zh, version,
            icon_url, downloads, installs, stars, category, labels, package_file,
            published, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'',?,?,?)""",
        (
            slug, display_name, display_name,
            str(data.get("summary") or "").strip(), description, description,
            str(data.get("version") or "0.1.0").strip() or "0.1.0",
            str(data.get("icon_url") or "").strip(), max(0, to_int(data.get("downloads"))),
            max(0, to_int(data.get("installs"))), max(0, to_int(data.get("stars"))),
            _category(db, data.get("category")), json.dumps(labels, ensure_ascii=False),
            1 if to_bool(data.get("published"), True) else 0, now, now,
        ),
    )
    _save_skill_rankings(db, cur.lastrowid)
    db.commit()
    row = db.execute("SELECT * FROM skills WHERE id = ?", (cur.lastrowid,)).fetchone()
    return ok(_skill_admin_dict(db, row))


@admin_bp.put("/skills/<int:sid>")
@login_required
def skills_update(sid):
    data = _body()
    db = get_db()
    row = db.execute("SELECT * FROM skills WHERE id = ?", (sid,)).fetchone()
    if not row:
        return fail("技能不存在", 404)

    def text(key, col=None):
        col = col or key
        v = data.get(key, row[col])
        return "" if v is None else str(v).strip()

    slug = text("slug")
    if not validate_slug(slug):
        return fail("slug 不合法：须以字母或数字开头，只能包含字母、数字、点、下划线、短横线，最长 81 个字符")
    if db.execute("SELECT 1 FROM skills WHERE slug = ? AND id <> ?", (slug, sid)).fetchone():
        return fail("slug 已存在")
    version = text("version") or "0.1.0"
    if "labels" in data:
        labels = _coerce_labels(data.get("labels"))
        if labels is None:
            return fail("labels 必须是 JSON 对象")
        labels_text = json.dumps(labels, ensure_ascii=False)
    else:
        labels_text = row["labels"]

    old_rel = row["package_file"] or ""
    new_rel = f"skills/{slug}/{slug}-{version}.zip" if old_rel else ""
    rel = _relocate_package(old_rel, new_rel) if old_rel else ""

    display_name = text("display_name")
    description = text("description")
    db.execute(
        """UPDATE skills SET slug=?, display_name=?, name=?, summary=?, description=?,
           description_zh=?, version=?, icon_url=?, downloads=?, installs=?, stars=?,
           category=?, labels=?, package_file=?, published=?, updated_at=? WHERE id=?""",
        (
            slug, display_name, display_name, text("summary"), description,
            description, version, text("icon_url"),
            max(0, to_int(data.get("downloads", row["downloads"]))),
            max(0, to_int(data.get("installs", row["installs"]))),
            max(0, to_int(data.get("stars", row["stars"]))),
            _category(db, text("category")), labels_text, rel,
            1 if to_bool(data.get("published", bool(row["published"]))) else 0,
            now_iso(), sid,
        ),
    )
    _save_skill_rankings(db, sid)
    db.commit()
    row = db.execute("SELECT * FROM skills WHERE id = ?", (sid,)).fetchone()
    return ok(_skill_admin_dict(db, row))


@admin_bp.delete("/skills/<int:sid>")
@login_required
def skills_delete(sid):
    db = get_db()
    row = db.execute("SELECT * FROM skills WHERE id = ?", (sid,)).fetchone()
    if not row:
        return fail("技能不存在", 404)
    _delete_package(row["package_file"])
    db.execute("DELETE FROM skills WHERE id = ?", (sid,))
    db.commit()
    return ok({"id": sid})


@admin_bp.post("/skills/<int:sid>/package")
@login_required
def skills_upload_package(sid):
    db = get_db()
    row = db.execute("SELECT * FROM skills WHERE id = ?", (sid,)).fetchone()
    if not row:
        return fail("技能不存在", 404)
    data, names, err = _read_zip(MAX_SKILL_ZIP_BYTES)
    if err:
        return fail(err)
    if not zip_root_file(names, "SKILL.md"):
        return fail("技能包缺少 SKILL.md：它必须位于压缩包根目录，或唯一顶层目录下（Octop 会去掉这一层）")
    rel = f"skills/{row['slug']}/{row['slug']}-{row['version']}.zip"
    _save_package(rel, data)
    if row["package_file"] and row["package_file"] != rel:
        _delete_package(row["package_file"])
    db.execute("UPDATE skills SET package_file=?, updated_at=? WHERE id=?",
               (rel, now_iso(), sid))
    db.commit()
    row = db.execute("SELECT * FROM skills WHERE id = ?", (sid,)).fetchone()
    return ok(_skill_admin_dict(db, row))


# ---------------------------------------------------------------------------
# 技能集
# ---------------------------------------------------------------------------
def _skillset_admin_dict(db, row):
    slugs = parse_json(row["skill_slugs"], [])
    if not isinstance(slugs, list):
        slugs = []
    has_pkg, size = _package_state(row["package_file"])
    return {
        "id": row["id"], "slug": row["slug"], "display_name": row["display_name"],
        "display_name_en": row["display_name_en"], "name": row["name"],
        "summary": row["summary"], "summary_en": row["summary_en"],
        "description": row["description"], "icon_url": row["icon_url"],
        "scene": row["scene"], "sub_scene": row["sub_scene"],
        "content_zh": row["content_zh"], "content_en": row["content_en"],
        "skill_slugs": slugs,
        "workflow_md": row["workflow_md"], "package_file": row["package_file"],
        "has_package": has_pkg, "package_size": size, "published": bool(row["published"]),
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }


@admin_bp.get("/skillsets")
@login_required
def skillsets_list():
    db = get_db()
    rows = db.execute("SELECT * FROM skillsets ORDER BY updated_at DESC, id DESC").fetchall()
    return ok([_skillset_admin_dict(db, r) for r in rows])


@admin_bp.post("/skillsets")
@login_required
def skillsets_create():
    data = _body()
    db = get_db()
    slug = str(data.get("slug") or "").strip()
    if not validate_slug(slug):
        return fail("slug 不合法：须以字母或数字开头，只能包含字母、数字、点、下划线、短横线，最长 81 个字符")
    if db.execute("SELECT 1 FROM skillsets WHERE slug = ?", (slug,)).fetchone():
        return fail("slug 已存在")
    now = now_iso()
    display_name = str(data.get("display_name") or "").strip()
    summary = str(data.get("summary") or "").strip()
    content = str(data.get("content_zh") or "")
    cur = db.execute(
        """INSERT INTO skillsets
           (slug, display_name, display_name_en, name, summary, summary_en, description,
            icon_url, scene, sub_scene, content_zh, content_en, skill_slugs, workflow_md,
            package_file, published, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,'',?,?,?)""",
        (
            slug, display_name, display_name, display_name,
            summary, summary, str(data.get("description") or "").strip(),
            str(data.get("icon_url") or "").strip(), _category(db, data.get("scene")),
            str(data.get("sub_scene") or "").strip(), content, content,
            json.dumps(to_list(data.get("skill_slugs")), ensure_ascii=False),
            str(data.get("workflow_md") or ""), 1 if to_bool(data.get("published"), True) else 0,
            now, now,
        ),
    )
    db.commit()
    # 为新技能集同步一张同 slug 的专家卡片，确保 /api/experts/hub?skillset=1 可见
    sync_skillset_experts(db, current_app.config["PACKAGE_DIR"])
    row = db.execute("SELECT * FROM skillsets WHERE id = ?", (cur.lastrowid,)).fetchone()
    return ok(_skillset_admin_dict(db, row))


@admin_bp.put("/skillsets/<int:sid>")
@login_required
def skillsets_update(sid):
    data = _body()
    db = get_db()
    row = db.execute("SELECT * FROM skillsets WHERE id = ?", (sid,)).fetchone()
    if not row:
        return fail("技能集不存在", 404)

    def text(key, col=None):
        col = col or key
        v = data.get(key, row[col])
        return "" if v is None else str(v).strip()

    slug = text("slug")
    if not validate_slug(slug):
        return fail("slug 不合法：须以字母或数字开头，只能包含字母、数字、点、下划线、短横线，最长 81 个字符")
    if db.execute("SELECT 1 FROM skillsets WHERE slug = ? AND id <> ?", (slug, sid)).fetchone():
        return fail("slug 已存在")
    if "skill_slugs" in data:
        slugs_json = json.dumps(to_list(data.get("skill_slugs")), ensure_ascii=False)
    else:
        slugs_json = row["skill_slugs"]
    workflow = data.get("workflow_md", row["workflow_md"])
    workflow = "" if workflow is None else str(workflow)

    old_rel = row["package_file"] or ""
    new_rel = f"skillsets/{slug}/{slug}.zip" if old_rel else ""
    rel = _relocate_package(old_rel, new_rel) if old_rel else ""

    display_name = text("display_name")
    summary = text("summary")
    content = text("content_zh")
    db.execute(
        """UPDATE skillsets SET slug=?, display_name=?, display_name_en=?, name=?,
           summary=?, summary_en=?, description=?, icon_url=?, scene=?, sub_scene=?,
           content_zh=?, content_en=?, skill_slugs=?, workflow_md=?, package_file=?,
           published=?, updated_at=? WHERE id=?""",
        (
            slug, display_name, display_name, display_name,
            summary, summary, text("description"),
            text("icon_url"), _category(db, text("scene")), text("sub_scene"),
            content, content, slugs_json, workflow, rel,
            1 if to_bool(data.get("published", bool(row["published"]))) else 0,
            now_iso(), sid,
        ),
    )
    db.commit()
    sync_skillset_experts(db, current_app.config["PACKAGE_DIR"])
    row = db.execute("SELECT * FROM skillsets WHERE id = ?", (sid,)).fetchone()
    return ok(_skillset_admin_dict(db, row))


@admin_bp.delete("/skillsets/<int:sid>")
@login_required
def skillsets_delete(sid):
    db = get_db()
    row = db.execute("SELECT * FROM skillsets WHERE id = ?", (sid,)).fetchone()
    if not row:
        return fail("技能集不存在", 404)
    _delete_package(row["package_file"])
    db.execute("DELETE FROM skillsets WHERE id = ?", (sid,))
    db.commit()
    return ok({"id": sid})


@admin_bp.post("/skillsets/<int:sid>/package")
@login_required
def skillsets_upload_package(sid):
    db = get_db()
    row = db.execute("SELECT * FROM skillsets WHERE id = ?", (sid,)).fetchone()
    if not row:
        return fail("技能集不存在", 404)
    data, names, err = _read_zip(MAX_OTHER_ZIP_BYTES)
    if err:
        return fail(err)
    if not zip_root_file(names, "manifest.json"):
        return fail("技能集压缩包缺少 manifest.json：需要用 skillSlugs 或 skillSets[].skillSlugs 列出技能")
    has_md = (
        any(n.lower().startswith("skillsets/") and n.lower().endswith(".md") for n in names)
        or zip_root_file(names, "identify.md")
    )
    if not has_md:
        return fail("技能集压缩包缺少工作流说明：需要 skillsets/*.md 或 identify.md")
    rel = f"skillsets/{row['slug']}/{row['slug']}.zip"
    _save_package(rel, data)
    if row["package_file"] and row["package_file"] != rel:
        _delete_package(row["package_file"])
    db.execute("UPDATE skillsets SET package_file=?, updated_at=? WHERE id=?",
               (rel, now_iso(), sid))
    db.commit()
    row = db.execute("SELECT * FROM skillsets WHERE id = ?", (sid,)).fetchone()
    return ok(_skillset_admin_dict(db, row))


# ---------------------------------------------------------------------------
# 插件
# ---------------------------------------------------------------------------
def _plugin_admin_dict(row, origin=None):
    has_pkg, size = _package_state(row["package_file"])
    return {
        "id": row["id"], "plugin_id": row["plugin_id"], "version": row["version"],
        "name_zh": row["name_zh"], "name_en": row["name_en"],
        "description_zh": row["description_zh"], "description_en": row["description_en"],
        "kind": row["kind"], "icon": row["icon"], "group_name": row["group_name"],
        "requires": parse_json(row["requires"], []), "package_file": row["package_file"],
        "has_package": has_pkg, "package_size": size, "download_url": row["download_url"],
        "effective_download_url": plugin_download_url(row, origin),
        "published": bool(row["published"]), "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


@admin_bp.get("/plugins")
@login_required
def plugins_list():
    db = get_db()
    rows = db.execute("SELECT * FROM plugins ORDER BY updated_at DESC, id DESC").fetchall()
    return ok([_plugin_admin_dict(r) for r in rows])


@admin_bp.post("/plugins")
@login_required
def plugins_create():
    data = _body()
    db = get_db()
    pid = str(data.get("plugin_id") or "").strip()
    if not validate_slug(pid):
        return fail("插件 id 不合法：须以字母或数字开头，只能包含字母、数字、点、下划线、短横线，最长 81 个字符")
    if db.execute("SELECT 1 FROM plugins WHERE plugin_id = ?", (pid,)).fetchone():
        return fail("插件 id 已存在")
    version = str(data.get("version") or "0.1.0").strip() or "0.1.0"
    now = now_iso()
    name = str(data.get("name_zh") or "").strip()
    desc = str(data.get("description_zh") or "").strip()
    cur = db.execute(
        """INSERT INTO plugins
           (plugin_id, version, name_zh, name_en, description_zh, description_en,
            kind, icon, group_name, requires, package_file, download_url, published,
            created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,'',?,?,?,?)""",
        (
            pid, version, name, name, desc, desc,
            str(data.get("kind") or "tool").strip() or "tool", str(data.get("icon") or "").strip(),
            _category(db, data.get("group_name")),
            json.dumps(to_list(data.get("requires")), ensure_ascii=False),
            str(data.get("download_url") or "").strip(),
            1 if to_bool(data.get("published"), True) else 0, now, now,
        ),
    )
    db.commit()
    row = db.execute("SELECT * FROM plugins WHERE id = ?", (cur.lastrowid,)).fetchone()
    return ok(_plugin_admin_dict(row))


@admin_bp.put("/plugins/<int:pid>")
@login_required
def plugins_update(pid):
    data = _body()
    db = get_db()
    row = db.execute("SELECT * FROM plugins WHERE id = ?", (pid,)).fetchone()
    if not row:
        return fail("插件不存在", 404)

    def text(key, col=None):
        col = col or key
        v = data.get(key, row[col])
        return "" if v is None else str(v).strip()

    plugin_id = text("plugin_id")
    if not validate_slug(plugin_id):
        return fail("插件 id 不合法：须以字母或数字开头，只能包含字母、数字、点、下划线、短横线，最长 81 个字符")
    if db.execute("SELECT 1 FROM plugins WHERE plugin_id = ? AND id <> ?", (plugin_id, pid)).fetchone():
        return fail("插件 id 已存在")
    version = text("version") or "0.1.0"
    requires = data.get("requires")
    requires_json = (json.dumps(to_list(requires), ensure_ascii=False)
                     if "requires" in data else row["requires"])

    old_rel = row["package_file"] or ""
    new_rel = f"plugins/{plugin_id}/{version}/{plugin_id}-{version}.zip" if old_rel else ""
    rel = _relocate_package(old_rel, new_rel) if old_rel else ""

    name = text("name_zh")
    desc = text("description_zh")
    db.execute(
        """UPDATE plugins SET plugin_id=?, version=?, name_zh=?, name_en=?, description_zh=?,
           description_en=?, kind=?, icon=?, group_name=?, requires=?, package_file=?,
           download_url=?, published=?, updated_at=? WHERE id=?""",
        (
            plugin_id, version, name, name, desc,
            desc, text("kind") or "tool", text("icon"), _category(db, text("group_name")),
            requires_json, rel, text("download_url"),
            1 if to_bool(data.get("published", bool(row["published"]))) else 0,
            now_iso(), pid,
        ),
    )
    db.commit()
    row = db.execute("SELECT * FROM plugins WHERE id = ?", (pid,)).fetchone()
    return ok(_plugin_admin_dict(row))


@admin_bp.delete("/plugins/<int:pid>")
@login_required
def plugins_delete(pid):
    db = get_db()
    row = db.execute("SELECT * FROM plugins WHERE id = ?", (pid,)).fetchone()
    if not row:
        return fail("插件不存在", 404)
    _delete_package(row["package_file"])
    db.execute("DELETE FROM plugins WHERE id = ?", (pid,))
    db.commit()
    return ok({"id": pid})


@admin_bp.post("/plugins/<int:pid>/package")
@login_required
def plugins_upload_package(pid):
    db = get_db()
    row = db.execute("SELECT * FROM plugins WHERE id = ?", (pid,)).fetchone()
    if not row:
        return fail("插件不存在", 404)
    data, names, err = _read_zip(MAX_OTHER_ZIP_BYTES)
    if err:
        return fail(err)
    if not zip_root_file(names, "plugin.yaml"):
        return fail("插件包缺少 plugin.yaml：它必须位于压缩包根目录或唯一顶层目录下")
    yaml_text = read_zip_text(data, "plugin.yaml")
    meta = parse_simple_yaml(yaml_text)
    yid = str(meta.get("id") or "").strip()
    yver = str(meta.get("version") or "").strip()
    if yid != row["plugin_id"]:
        return fail(f"plugin.yaml 中的 id「{yid or '(缺失)'}」与目录登记 id「{row['plugin_id']}」不一致，Octop 会拒绝安装")
    if yver != row["version"]:
        return fail(f"plugin.yaml 中的 version「{yver or '(缺失)'}」与目录登记 version「{row['version']}」不一致，请先修改版本号或替换包内 version")
    rel = f"plugins/{row['plugin_id']}/{row['version']}/{row['plugin_id']}-{row['version']}.zip"
    _save_package(rel, data)
    if row["package_file"] and row["package_file"] != rel:
        _delete_package(row["package_file"])
    db.execute("UPDATE plugins SET package_file=?, updated_at=? WHERE id=?",
               (rel, now_iso(), pid))
    db.commit()
    row = db.execute("SELECT * FROM plugins WHERE id = ?", (pid,)).fetchone()
    return ok(_plugin_admin_dict(row))


# ---------------------------------------------------------------------------
# 专家
# ---------------------------------------------------------------------------
def _expert_admin_dict(row, origin=None):
    slugs = parse_json(row["skill_slugs"], [])
    if not isinstance(slugs, list):
        slugs = []
    prompts = parse_json(row["quick_prompts"], [])
    if not isinstance(prompts, list):
        prompts = []
    examples = parse_json(row["task_examples"], {"zh": [], "en": []})
    if not isinstance(examples, dict):
        examples = {"zh": [], "en": []}
    has_pkg, size = _package_state(row["package_file"])
    return {
        "id": row["id"], "slug": row["slug"], "expert_id": row["expert_id"],
        "version": row["version"], "label_zh": row["label_zh"], "label_en": row["label_en"],
        "description_zh": row["description_zh"], "description_en": row["description_en"],
        "welcome_message_zh": row["welcome_message_zh"], "welcome_message_en": row["welcome_message_en"],
        "scene": row["scene"], "sub_scene": row["sub_scene"], "icon_url": row["icon_url"],
        "icon_name": row["icon_name"], "color": row["color"], "skill_slugs": slugs,
        "skill_count": int(row["skill_count"] or len(slugs)), "content_zh": row["content_zh"],
        "content_en": row["content_en"], "quick_prompts": prompts, "task_examples": examples,
        "package_file": row["package_file"], "has_package": has_pkg, "package_size": size,
        "download_url": row["download_url"], "effective_download_url": expert_download_url(row, origin),
        "featured": bool(row["featured"]),
        "published": bool(row["published"]), "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


@admin_bp.get("/experts")
@login_required
def experts_list():
    db = get_db()
    rows = db.execute("SELECT * FROM experts ORDER BY updated_at DESC, id DESC").fetchall()
    return ok([_expert_admin_dict(r) for r in rows])


@admin_bp.post("/experts")
@login_required
def experts_create():
    data = _body()
    db = get_db()
    slug = str(data.get("slug") or "").strip()
    if not validate_slug(slug):
        return fail("slug 不合法：须以字母或数字开头，只能包含字母、数字、点、下划线、短横线，最长 81 个字符")
    if db.execute("SELECT 1 FROM experts WHERE slug = ?", (slug,)).fetchone():
        return fail("slug 已存在")
    prompts = _coerce_prompts(data.get("quick_prompts"))
    if prompts is None:
        return fail("quick_prompts 必须是 JSON 数组")
    examples = _coerce_task_examples(data.get("task_examples"))
    if examples is None:
        return fail("task_examples 必须是 {\"zh\": [...], \"en\": [...]} 形式的对象")
    slugs = to_list(data.get("skill_slugs"))
    version = str(data.get("version") or "1.0.0").strip() or "1.0.0"
    now = now_iso()
    label = str(data.get("label_zh") or "").strip()
    desc = str(data.get("description_zh") or "").strip()
    welcome = str(data.get("welcome_message_zh") or "").strip()
    content = str(data.get("content_zh") or "")
    cur = db.execute(
        """INSERT INTO experts
           (slug, expert_id, version, label_zh, label_en, description_zh, description_en,
            welcome_message_zh, welcome_message_en, scene, sub_scene, icon_url, icon_name,
            color, skill_slugs, skill_count, content_zh, content_en, quick_prompts,
            task_examples, package_file, download_url, featured, published, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'',?,?,?,?,?)""",
        (
            slug, str(data.get("expert_id") or slug).strip() or slug, version,
            label, label, desc, desc, welcome, welcome,
            _category(db, data.get("scene")), str(data.get("sub_scene") or "").strip(),
            str(data.get("icon_url") or "").strip(), str(data.get("icon_name") or "").strip(),
            str(data.get("color") or "").strip(), json.dumps(slugs, ensure_ascii=False),
            len(slugs), content, content,
            json.dumps(_unify_prompts(prompts), ensure_ascii=False),
            json.dumps(_unify_examples(examples), ensure_ascii=False),
            str(data.get("download_url") or "").strip(),
            1 if to_bool(data.get("featured"), False) else 0,
            1 if to_bool(data.get("published"), True) else 0, now, now,
        ),
    )
    db.commit()
    row = db.execute("SELECT * FROM experts WHERE id = ?", (cur.lastrowid,)).fetchone()
    return ok(_expert_admin_dict(row))


@admin_bp.put("/experts/<int:eid>")
@login_required
def experts_update(eid):
    data = _body()
    db = get_db()
    row = db.execute("SELECT * FROM experts WHERE id = ?", (eid,)).fetchone()
    if not row:
        return fail("专家不存在", 404)

    def text(key, col=None):
        col = col or key
        v = data.get(key, row[col])
        return "" if v is None else str(v).strip()

    slug = text("slug")
    if not validate_slug(slug):
        return fail("slug 不合法：须以字母或数字开头，只能包含字母、数字、点、下划线、短横线，最长 81 个字符")
    if db.execute("SELECT 1 FROM experts WHERE slug = ? AND id <> ?", (slug, eid)).fetchone():
        return fail("slug 已存在")
    version = text("version") or "1.0.0"

    if "quick_prompts" in data:
        prompts = _coerce_prompts(data.get("quick_prompts"))
        if prompts is None:
            return fail("quick_prompts 必须是 JSON 数组")
        prompts_json = json.dumps(_unify_prompts(prompts), ensure_ascii=False)
    else:
        prompts_json = row["quick_prompts"]

    if "task_examples" in data:
        examples = _coerce_task_examples(data.get("task_examples"))
        if examples is None:
            return fail("task_examples 必须是 {\"zh\": [...], \"en\": [...]} 形式的对象")
        examples_json = json.dumps(_unify_examples(examples), ensure_ascii=False)
    else:
        examples_json = row["task_examples"]

    if "skill_slugs" in data:
        slugs = to_list(data.get("skill_slugs"))
        slugs_json = json.dumps(slugs, ensure_ascii=False)
    else:
        slugs = parse_json(row["skill_slugs"], [])
        slugs_json = row["skill_slugs"]
    skill_count = len(slugs) if slugs else 0

    old_rel = row["package_file"] or ""
    new_rel = f"experts/{slug}/{version}/{slug}-{version}.zip" if old_rel else ""
    rel = _relocate_package(old_rel, new_rel) if old_rel else ""

    label = text("label_zh")
    desc = text("description_zh")
    welcome = text("welcome_message_zh")
    content = text("content_zh")
    db.execute(
        """UPDATE experts SET slug=?, expert_id=?, version=?, label_zh=?, label_en=?,
           description_zh=?, description_en=?, welcome_message_zh=?, welcome_message_en=?,
           scene=?, sub_scene=?, icon_url=?, icon_name=?, color=?, skill_slugs=?, skill_count=?,
           content_zh=?, content_en=?, quick_prompts=?, task_examples=?, package_file=?,
           download_url=?, featured=?, published=?, updated_at=? WHERE id=?""",
        (
            slug, text("expert_id") or slug, version, label, label,
            desc, desc, welcome, welcome,
            _category(db, text("scene")), text("sub_scene"), text("icon_url"),
            text("icon_name"), text("color"), slugs_json, skill_count,
            content, content, prompts_json, examples_json, rel,
            text("download_url"),
            1 if to_bool(data.get("featured", bool(row["featured"]))) else 0,
            1 if to_bool(data.get("published", bool(row["published"]))) else 0,
            now_iso(), eid,
        ),
    )
    db.commit()
    row = db.execute("SELECT * FROM experts WHERE id = ?", (eid,)).fetchone()
    return ok(_expert_admin_dict(row))


@admin_bp.delete("/experts/<int:eid>")
@login_required
def experts_delete(eid):
    db = get_db()
    row = db.execute("SELECT * FROM experts WHERE id = ?", (eid,)).fetchone()
    if not row:
        return fail("专家不存在", 404)
    _delete_package(row["package_file"])
    db.execute("DELETE FROM experts WHERE id = ?", (eid,))
    db.commit()
    return ok({"id": eid})


@admin_bp.post("/experts/<int:eid>/package")
@login_required
def experts_upload_package(eid):
    db = get_db()
    row = db.execute("SELECT * FROM experts WHERE id = ?", (eid,)).fetchone()
    if not row:
        return fail("专家不存在", 404)
    data, names, err = _read_zip(MAX_OTHER_ZIP_BYTES)
    if err:
        return fail(err)
    if not zip_root_file(names, "manifest.json"):
        return fail("专家包缺少 manifest.json：它必须位于压缩包根目录或唯一顶层目录下")
    try:
        manifest = json.loads(read_zip_text(data, "manifest.json"))
    except ValueError:
        return fail("专家包内 manifest.json 不是合法的 JSON")
    mid = str(manifest.get("id") or "").strip()
    if mid != row["slug"]:
        return fail(f"manifest.json 中的 id「{mid or '(缺失)'}」与专家 slug「{row['slug']}」不一致，Octop 会拒绝安装")
    rel = f"experts/{row['slug']}/{row['version']}/{row['slug']}-{row['version']}.zip"
    _save_package(rel, data)
    if row["package_file"] and row["package_file"] != rel:
        _delete_package(row["package_file"])
    db.execute("UPDATE experts SET package_file=?, updated_at=? WHERE id=?",
               (rel, now_iso(), eid))
    db.commit()
    row = db.execute("SELECT * FROM experts WHERE id = ?", (eid,)).fetchone()
    return ok(_expert_admin_dict(row))


# ---------------------------------------------------------------------------
# 目录 JSON 导入（兼容 plugins.json / experts.json 的完整信封格式）
# ---------------------------------------------------------------------------
def _extract_items(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            return data["items"]
        if isinstance(payload.get("items"), list):
            return payload["items"]
    return None


@admin_bp.post("/import/catalog")
@login_required
def import_catalog():
    if "multipart/form-data" in (request.content_type or ""):
        typ = str(request.form.get("type") or "").strip()
        f = request.files.get("file")
        if not f:
            return fail("请选择要导入的 JSON 文件")
        try:
            payload = json.loads(f.read().decode("utf-8-sig"))
        except Exception:
            return fail("JSON 文件解析失败，请确认文件编码为 UTF-8")
    else:
        body = _body()
        typ = str(body.get("type") or "").strip()
        payload = body.get("payload")
    if typ not in ("plugins", "experts"):
        return fail("导入类型必须是 plugins 或 experts")
    items = _extract_items(payload)
    if items is None:
        return fail("无法识别 JSON 结构：需要 {data:{items:[...]}} 或条目数组")

    db = get_db()
    now = now_iso()
    created = updated = skipped = 0

    def single_loc(value):
        """导入目录时也统一只保留一份内容，后台同时写入 zh/en 两列。"""
        zh, en = loc_parts(value)
        text = zh or en
        return text, text

    for item in items:
        if not isinstance(item, dict):
            skipped += 1
            continue
        if typ == "plugins":
            pid = str(item.get("id") or "").strip()
            if not validate_slug(pid):
                skipped += 1
                continue
            nz, ne = single_loc(item.get("name"))
            dz, de = single_loc(item.get("description"))
            icon = item.get("icon") if isinstance(item.get("icon"), str) else ""
            if is_http_url(icon):
                icon = "🧩"  # 避免图标指向公网
            requires = to_list(item.get("requires"))
            version = str(item.get("version") or "0.1.0").strip() or "0.1.0"
            kind = str(item.get("kind") or "tool").strip() or "tool"
            group = _category(db, item.get("group"))
            stamp = str(item.get("updated_at") or now)
            existing = db.execute("SELECT id FROM plugins WHERE plugin_id = ?", (pid,)).fetchone()
            if existing:
                db.execute(
                    """UPDATE plugins SET version=?, name_zh=?, name_en=?, description_zh=?,
                       description_en=?, kind=?, icon=?, group_name=?, requires=?, updated_at=?
                       WHERE id=?""",
                    (version, nz, ne, dz, de, kind, icon, group, json.dumps(requires), stamp, existing["id"]),
                )
                updated += 1
            else:
                db.execute(
                    """INSERT INTO plugins
                       (plugin_id, version, name_zh, name_en, description_zh, description_en,
                        kind, icon, group_name, requires, package_file, download_url, published,
                        created_at, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,'','',1,?,?)""",
                    (pid, version, nz, ne, dz, de, kind, icon, group, json.dumps(requires), now, stamp),
                )
                created += 1
        else:
            slug = str(item.get("slug") or item.get("id") or "").strip()
            if not validate_slug(slug):
                skipped += 1
                continue
            lz, le = single_loc(item.get("label"))
            dz, de = single_loc(item.get("description"))
            wz, we = single_loc(item.get("welcome_message"))
            cz, ce = single_loc(item.get("content"))
            scene = _category(db, item.get("scene"))
            sub_scene = str(item.get("sub_scene") or "").strip()
            icon_name = str(item.get("icon_name") or "").strip()
            color = str(item.get("color") or "").strip()
            icon_url = item.get("icon_url") if isinstance(item.get("icon_url"), str) else ""
            if is_http_url(icon_url):
                icon_url = ""  # 公网图标内网不可用，改用 icon_name
            slugs = to_list(item.get("skill_slugs"))
            prompts = item.get("quick_prompts")
            prompts = _unify_prompts(prompts if isinstance(prompts, list) else [])
            examples = item.get("task_examples")
            examples = _unify_examples(examples if isinstance(examples, dict) else {})
            version = str(item.get("version") or "1.0.0").strip() or "1.0.0"
            stamp = str(item.get("updated_at") or now)
            skill_count = len(slugs) or to_int(item.get("skill_count"))
            existing = db.execute("SELECT id FROM experts WHERE slug = ?", (slug,)).fetchone()
            values = (slug, str(item.get("id") or slug).strip() or slug, version, lz, le, dz, de,
                      wz, we, scene, sub_scene, icon_url, icon_name, color,
                      json.dumps(slugs, ensure_ascii=False), skill_count,
                      cz, ce, json.dumps(prompts, ensure_ascii=False),
                      json.dumps(examples, ensure_ascii=False), stamp)
            if existing:
                db.execute(
                    """UPDATE experts SET slug=?, expert_id=?, version=?, label_zh=?, label_en=?,
                       description_zh=?, description_en=?, welcome_message_zh=?, welcome_message_en=?,
                       scene=?, sub_scene=?, icon_url=?, icon_name=?, color=?, skill_slugs=?,
                       skill_count=?, content_zh=?, content_en=?, quick_prompts=?, task_examples=?,
                       updated_at=? WHERE id=?""",
                    values + (existing["id"],),
                )
                updated += 1
            else:
                db.execute(
                    """INSERT INTO experts
                       (slug, expert_id, version, label_zh, label_en, description_zh, description_en,
                        welcome_message_zh, welcome_message_en, scene, sub_scene, icon_url,
                        icon_name, color, skill_slugs, skill_count, content_zh, content_en,
                        quick_prompts, task_examples, updated_at, package_file, download_url,
                        published, created_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'','',1,?)""",
                    values + (now,),
                )
                created += 1
    db.commit()
    return ok({"type": typ, "total": len(items), "created": created,
               "updated": updated, "skipped": skipped})
