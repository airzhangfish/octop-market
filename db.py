"""SQLite 数据层：连接管理、表结构、设置读写、已有数据归一化。"""
import json
import sqlite3

from flask import current_app, g

from config import CATEGORIES, RANKING_KINDS, normalize_category

# 分类字段分布：技能 category / 技能包 scene / 插件 group_name / 专家 scene
CATEGORY_COLUMNS = (
    ("skills", "category"),
    ("skillsets", "scene"),
    ("plugins", "group_name"),
    ("experts", "scene"),
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS skills (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    slug           TEXT NOT NULL UNIQUE,
    display_name   TEXT NOT NULL DEFAULT '',
    name           TEXT NOT NULL DEFAULT '',
    summary        TEXT NOT NULL DEFAULT '',
    description    TEXT NOT NULL DEFAULT '',
    description_zh TEXT NOT NULL DEFAULT '',
    version        TEXT NOT NULL DEFAULT '0.1.0',
    icon_url       TEXT NOT NULL DEFAULT '',
    downloads      INTEGER NOT NULL DEFAULT 0,
    installs       INTEGER NOT NULL DEFAULT 0,
    stars          INTEGER NOT NULL DEFAULT 0,
    category       TEXT NOT NULL DEFAULT '',
    labels         TEXT NOT NULL DEFAULT '{}',
    package_file   TEXT NOT NULL DEFAULT '',
    published      INTEGER NOT NULL DEFAULT 1,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS skill_rankings (
    skill_id INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    kind     TEXT NOT NULL,
    sort     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (skill_id, kind)
);
CREATE INDEX IF NOT EXISTS idx_skill_rankings_kind ON skill_rankings(kind, sort);

CREATE TABLE IF NOT EXISTS skillsets (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    slug            TEXT NOT NULL UNIQUE,
    display_name    TEXT NOT NULL DEFAULT '',
    display_name_en TEXT NOT NULL DEFAULT '',
    name            TEXT NOT NULL DEFAULT '',
    summary         TEXT NOT NULL DEFAULT '',
    summary_en      TEXT NOT NULL DEFAULT '',
    description     TEXT NOT NULL DEFAULT '',
    icon_url        TEXT NOT NULL DEFAULT '',
    scene           TEXT NOT NULL DEFAULT '',
    sub_scene       TEXT NOT NULL DEFAULT '',
    content_zh      TEXT NOT NULL DEFAULT '',
    content_en      TEXT NOT NULL DEFAULT '',
    skill_slugs     TEXT NOT NULL DEFAULT '[]',
    workflow_md     TEXT NOT NULL DEFAULT '',
    package_file    TEXT NOT NULL DEFAULT '',
    published       INTEGER NOT NULL DEFAULT 1,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plugins (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    plugin_id      TEXT NOT NULL UNIQUE,
    version        TEXT NOT NULL DEFAULT '0.1.0',
    name_zh        TEXT NOT NULL DEFAULT '',
    name_en        TEXT NOT NULL DEFAULT '',
    description_zh TEXT NOT NULL DEFAULT '',
    description_en TEXT NOT NULL DEFAULT '',
    kind           TEXT NOT NULL DEFAULT 'tool',
    icon           TEXT NOT NULL DEFAULT '',
    group_name     TEXT NOT NULL DEFAULT '',
    requires       TEXT NOT NULL DEFAULT '[]',
    package_file   TEXT NOT NULL DEFAULT '',
    download_url   TEXT NOT NULL DEFAULT '',
    published      INTEGER NOT NULL DEFAULT 1,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS experts (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    slug               TEXT NOT NULL UNIQUE,
    expert_id          TEXT NOT NULL DEFAULT '',
    version            TEXT NOT NULL DEFAULT '1.0.0',
    label_zh           TEXT NOT NULL DEFAULT '',
    label_en           TEXT NOT NULL DEFAULT '',
    description_zh     TEXT NOT NULL DEFAULT '',
    description_en     TEXT NOT NULL DEFAULT '',
    welcome_message_zh TEXT NOT NULL DEFAULT '',
    welcome_message_en TEXT NOT NULL DEFAULT '',
    scene              TEXT NOT NULL DEFAULT '',
    sub_scene          TEXT NOT NULL DEFAULT '',
    icon_url           TEXT NOT NULL DEFAULT '',
    icon_name          TEXT NOT NULL DEFAULT '',
    color              TEXT NOT NULL DEFAULT '',
    skill_slugs        TEXT NOT NULL DEFAULT '[]',
    skill_count        INTEGER NOT NULL DEFAULT 0,
    content_zh         TEXT NOT NULL DEFAULT '',
    content_en         TEXT NOT NULL DEFAULT '',
    quick_prompts      TEXT NOT NULL DEFAULT '[]',
    task_examples      TEXT NOT NULL DEFAULT '{"zh": [], "en": []}',
    package_file       TEXT NOT NULL DEFAULT '',
    download_url       TEXT NOT NULL DEFAULT '',
    featured           INTEGER NOT NULL DEFAULT 0,
    published          INTEGER NOT NULL DEFAULT 1,
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL
);
"""


def connect(db_path):
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["DB_PATH"])
    return g.db


def close_db(exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_schema(conn):
    conn.executescript(SCHEMA)
    conn.commit()


# 旧版本数据库升级：后加的列
SKILLSET_EXTRA_COLUMNS = (
    ("display_name_en", "TEXT NOT NULL DEFAULT ''"),
    ("summary_en", "TEXT NOT NULL DEFAULT ''"),
    ("sub_scene", "TEXT NOT NULL DEFAULT ''"),
    ("content_zh", "TEXT NOT NULL DEFAULT ''"),
    ("content_en", "TEXT NOT NULL DEFAULT ''"),
)
EXPERT_EXTRA_COLUMNS = (
    ("featured", "INTEGER NOT NULL DEFAULT 0"),
)


def _ensure_columns(conn, table, columns):
    existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    changed = False
    for name, ddl in columns:
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
            changed = True
    return changed


def migrate_schema(conn):
    """为已有数据库补齐新增列（幂等）。"""
    changed = _ensure_columns(conn, "skillsets", SKILLSET_EXTRA_COLUMNS)
    changed = _ensure_columns(conn, "experts", EXPERT_EXTRA_COLUMNS) or changed
    if changed:
        conn.commit()


def get_setting(conn, key, default=""):
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    if row and row["value"] not in (None, ""):
        return row["value"]
    return default


def set_setting(conn, key, value):
    conn.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, "" if value is None else str(value)),
    )


def get_categories(conn):
    """读取后台配置的分类列表；未配置或数据损坏时回退默认五类。"""
    raw = get_setting(conn, "categories", "")
    if raw:
        try:
            values = json.loads(raw)
        except (TypeError, ValueError):
            values = None
        if isinstance(values, list):
            cats, seen = [], set()
            for item in values:
                name = str(item or "").strip()
                if not name or name in seen:
                    continue
                seen.add(name)
                cats.append(name)
            if cats:
                return cats
    return list(CATEGORIES)


def save_categories(conn, categories):
    set_setting(conn, "categories", json.dumps(list(categories), ensure_ascii=False))


def category_usage(conn):
    """统计每个分类在技能、技能包、插件、专家表中的条目数。"""
    usage = {c: {"skills": 0, "skillsets": 0, "plugins": 0, "experts": 0, "total": 0}
             for c in get_categories(conn)}
    for table, column in CATEGORY_COLUMNS:
        for row in conn.execute(
            f"SELECT {column} AS name, COUNT(*) AS count FROM {table} GROUP BY {column}"
        ):
            bucket = usage.get(row["name"] or "")
            if bucket is None:
                continue
            count = int(row["count"] or 0)
            bucket[table] = count
            bucket["total"] += count
    return usage


def rename_category_records(conn, old_name, new_name):
    """重命名分类并同步四张表里的分类字段（不提交事务）。"""
    counts = {}
    for table, column in CATEGORY_COLUMNS:
        cur = conn.execute(f"UPDATE {table} SET {column} = ? WHERE {column} = ?", (new_name, old_name))
        counts[table] = max(cur.rowcount, 0)
    cats = [new_name if c == old_name else c for c in get_categories(conn)]
    save_categories(conn, cats)
    counts["total"] = sum(counts[t] for t, _ in CATEGORY_COLUMNS)
    return counts


def delete_category_records(conn, name, move_to=None):
    """删除分类；move_to 存在时把该分类下的条目迁移到目标分类（不提交事务）。"""
    counts = {t: 0 for t, _ in CATEGORY_COLUMNS}
    if move_to:
        for table, column in CATEGORY_COLUMNS:
            cur = conn.execute(
                f"UPDATE {table} SET {column} = ? WHERE {column} = ?", (move_to, name)
            )
            counts[table] = max(cur.rowcount, 0)
    save_categories(conn, [c for c in get_categories(conn) if c != name])
    counts["total"] = sum(counts.values())
    return counts


def _collapse_loc(value):
    """把 Localized 对象折叠为单语字符串。"""
    if isinstance(value, dict):
        return str(value.get("zh") or value.get("en") or "")
    return "" if value is None else str(value)


def _normalize_prompts_json(raw):
    """把 quick_prompts 中的 Localized 字段折叠为单语字符串；返回 None 表示无需改动。"""
    try:
        prompts = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return None
    if not isinstance(prompts, list):
        return None
    changed = False
    for p in prompts:
        if not isinstance(p, dict):
            continue
        for key in ("title", "description", "prompt"):
            if isinstance(p.get(key), dict):
                p[key] = _collapse_loc(p[key])
                changed = True
    return json.dumps(prompts, ensure_ascii=False) if changed else None


def normalize_legacy_data(conn):
    """已有数据归一化（仅改数据，不改表结构，幂等）。

    统一分类、固定技能所属榜单，并让所有中英文列复用同一份填写内容。
    """
    changed = False
    categories = get_categories(conn)

    # 技能：name = display_name，description_zh = description，category 归一
    for r in conn.execute("SELECT * FROM skills").fetchall():
        name = r["display_name"] or r["name"] or ""
        desc = r["description"] or r["description_zh"] or ""
        cat = normalize_category(r["category"], categories)
        if (r["name"], r["description_zh"], r["category"]) != (name, desc, cat):
            conn.execute(
                "UPDATE skills SET name=?, description_zh=?, category=? WHERE id=?",
                (name, desc, cat, r["id"]),
            )
            changed = True

    # 技能所属榜单写死为 RANKING_KINDS
    expected = [(i, k) for i, k in enumerate(RANKING_KINDS)]
    actual = {}
    for r in conn.execute("SELECT skill_id, kind, sort FROM skill_rankings ORDER BY skill_id, sort").fetchall():
        actual.setdefault(r["skill_id"], []).append((r["sort"], r["kind"]))
    skill_ids = {r[0] for r in conn.execute("SELECT id FROM skills").fetchall()}
    for sid in skill_ids:
        if actual.get(sid, []) != expected:
            conn.execute("DELETE FROM skill_rankings WHERE skill_id=?", (sid,))
            for order, kind in expected:
                conn.execute("INSERT INTO skill_rankings(skill_id, kind, sort) VALUES(?,?,?)", (sid, kind, order))
            changed = True
    for sid in set(actual) - skill_ids:
        conn.execute("DELETE FROM skill_rankings WHERE skill_id=?", (sid,))
        changed = True

    # 技能集
    for r in conn.execute("SELECT * FROM skillsets").fetchall():
        name = r["display_name"] or r["name"] or ""
        summary = r["summary"] or r["description"] or ""
        content = r["content_zh"] or r["content_en"] or ""
        scene = normalize_category(r["scene"], categories)
        cols = {
            "display_name": name, "display_name_en": name, "name": name,
            "summary": summary, "summary_en": summary,
            "content_zh": content, "content_en": content, "scene": scene,
        }
        updates = {k: v for k, v in cols.items() if r[k] != v}
        if updates:
            set_clause = ", ".join(f"{k}=?" for k in updates)
            conn.execute(f"UPDATE skillsets SET {set_clause} WHERE id=?",
                         tuple(updates.values()) + (r["id"],))
            changed = True

    # 插件
    for r in conn.execute("SELECT * FROM plugins").fetchall():
        name = r["name_zh"] or r["name_en"] or ""
        desc = r["description_zh"] or r["description_en"] or ""
        group = normalize_category(r["group_name"], categories)
        if (r["name_zh"], r["name_en"], r["description_zh"], r["description_en"], r["group_name"]) != (
                name, name, desc, desc, group):
            conn.execute(
                """UPDATE plugins SET name_zh=?, name_en=?, description_zh=?,
                   description_en=?, group_name=? WHERE id=?""",
                (name, name, desc, desc, group, r["id"]),
            )
            changed = True

    # 专家
    for r in conn.execute("SELECT * FROM experts").fetchall():
        label = r["label_zh"] or r["label_en"] or ""
        desc = r["description_zh"] or r["description_en"] or ""
        welcome = r["welcome_message_zh"] or r["welcome_message_en"] or ""
        content = r["content_zh"] or r["content_en"] or ""
        scene = normalize_category(r["scene"], categories)
        prompts_json = _normalize_prompts_json(r["quick_prompts"])
        if prompts_json is None:
            prompts_json = r["quick_prompts"]
        else:
            changed = True
        try:
            examples = json.loads(r["task_examples"] or "{}")
        except (TypeError, ValueError):
            examples = {}
        if isinstance(examples, dict):
            zh_list = examples.get("zh") or examples.get("en") or []
            examples_json = json.dumps({"zh": zh_list, "en": zh_list}, ensure_ascii=False)
        else:
            examples_json = r["task_examples"]
        if (r["label_zh"], r["label_en"], r["description_zh"], r["description_en"],
            r["welcome_message_zh"], r["welcome_message_en"], r["content_zh"],
            r["content_en"], r["scene"], r["task_examples"]) != (
                label, label, desc, desc, welcome, welcome, content, content, scene, examples_json):
            conn.execute(
                """UPDATE experts SET label_zh=?, label_en=?, description_zh=?, description_en=?,
                   welcome_message_zh=?, welcome_message_en=?, content_zh=?, content_en=?,
                   scene=?, task_examples=? WHERE id=?""",
                (label, label, desc, desc, welcome, welcome, content, content, scene, examples_json, r["id"]),
            )
            changed = True

    if changed:
        conn.commit()
    return changed
