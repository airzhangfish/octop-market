"""Octop 自建市场：Flask 应用入口。

启动：
    python app.py
环境变量：
    MARKET_HOST / MARKET_PORT   监听地址与端口（默认 0.0.0.0:9000）
    MARKET_DATA_DIR             数据目录（默认 ./data）
    ADMIN_PASSWORD              首次初始化时的管理员密码（默认 admin123）
    SECRET_KEY                  会话密钥（留空自动生成并持久化）
"""
import secrets
from datetime import timedelta
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge
from werkzeug.security import generate_password_hash

import config
from admin_api import admin_bp
from db import (close_db, connect, get_db, get_setting, init_schema, migrate_schema,
                normalize_legacy_data, set_setting)
from market_api import market_bp
from seed import seed_demo, sync_skillset_experts
from utils import now_iso


def create_app(test_config=None):
    test_config = test_config or {}
    base_dir = Path(config.BASE_DIR)
    data_dir = Path(test_config.get("DATA_DIR", config.DATA_DIR))
    data_dir.mkdir(parents=True, exist_ok=True)
    package_dir = data_dir / "packages"
    package_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "market.db"

    app = Flask(
        __name__,
        template_folder=str(base_dir / "templates"),
        static_folder=str(base_dir / "static"),
    )
    app.config.update(
        DB_PATH=str(db_path),
        PACKAGE_DIR=str(package_dir),
        DATA_DIR=str(data_dir),
        MAX_CONTENT_LENGTH=config.MAX_REQUEST_BYTES,
    )
    app.json.ensure_ascii = False
    app.json.sort_keys = False

    # 会话密钥：优先环境变量，其次 data/secret.key，最后自动生成
    secret_key = config.SECRET_KEY
    if not secret_key:
        key_file = data_dir / "secret.key"
        if key_file.is_file() and key_file.read_text(encoding="utf-8").strip():
            secret_key = key_file.read_text(encoding="utf-8").strip()
        else:
            secret_key = secrets.token_hex(32)
            key_file.write_text(secret_key, encoding="utf-8")
    app.secret_key = secret_key
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(days=7),
    )

    # 初始化数据库、默认管理员密码、演示数据
    conn = connect(db_path)
    try:
        init_schema(conn)
        migrate_schema(conn)
        if not get_setting(conn, "admin_password", ""):
            set_setting(conn, "admin_password", generate_password_hash(
                config.DEFAULT_ADMIN_PASSWORD, method="pbkdf2:sha256:200000"))
            set_setting(conn, "password_is_default", "1")
            conn.commit()
        is_empty = (
            conn.execute("SELECT COUNT(*) FROM skills").fetchone()[0] == 0
            and conn.execute("SELECT COUNT(*) FROM plugins").fetchone()[0] == 0
            and conn.execute("SELECT COUNT(*) FROM experts").fetchone()[0] == 0
        )
        if is_empty and test_config.get("SEED", True):
            seed_demo(conn, package_dir)
        # 旧库回填：为已发布技能集补建同名专家卡片（幂等）
        sync_skillset_experts(conn, package_dir)
        # 数据归一化：统一分类、榜单写死、中英文列复用（不改表结构）
        normalize_legacy_data(conn)
    finally:
        conn.close()

    app.teardown_appcontext(close_db)
    app.register_blueprint(market_bp)
    app.register_blueprint(admin_bp)

    # ------------------------------------------------------------------
    # 页面
    # ------------------------------------------------------------------
    def _page_context():
        db = get_db()
        system_name = get_setting(db, "system_name", config.DEFAULT_SYSTEM_NAME)
        footer_template = get_setting(db, "footer_text", "") or config.DEFAULT_FOOTER_TEXT
        footer_text = footer_template.replace("{system_name}", system_name)
        return {
            "system_name": system_name,
            "footer_text": footer_text,
            "hero_icon": get_setting(db, "hero_icon", config.DEFAULT_HERO_ICON),
            "hero_brand": get_setting(db, "hero_brand", config.DEFAULT_HERO_BRAND),
            "hero_title": get_setting(db, "hero_title", "") or system_name,
            "hero_subtitle": get_setting(db, "hero_subtitle", config.DEFAULT_HERO_SUBTITLE),
        }

    @app.get("/")
    def storefront():
        return render_template("storefront.html", **_page_context())

    @app.get("/admin")
    @app.get("/admin/")
    def admin_page():
        return render_template("admin.html", **_page_context())

    @app.get("/healthz")
    def healthz():
        return jsonify({"status": "ok", "time": now_iso()})

    # ------------------------------------------------------------------
    # 错误处理
    # ------------------------------------------------------------------
    def _wants_json():
        return request.path.startswith("/api/") or request.path.startswith("/admin/api/")

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_err):
        return jsonify({"ok": False, "error": "请求体超过大小限制（最大 40 MiB）"}), 413

    @app.errorhandler(HTTPException)
    def http_error(err):
        if _wants_json():
            return jsonify({"ok": False, "error": err.description or err.name}), err.code
        return err

    @app.errorhandler(Exception)
    def server_error(err):
        if _wants_json():
            return jsonify({"ok": False, "error": f"服务器内部错误：{err}"}), 500
        raise err

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host=config.HOST, port=config.PORT, debug=False, threaded=True)
