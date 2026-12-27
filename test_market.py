"""端到端自动化测试：模拟 Octop 服务端请求 + 后台管理操作。

运行：python test_market.py
"""
import io
import json
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

from urllib.parse import quote

from app import create_app
from config import CATEGORIES, RANKING_KINDS
from utils import build_zip_bytes, inspect_zip_bytes

SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
KINDS = ("hot", "featured", "newest", "recommended", "trending", "paid")


def make_zip(files):
    return build_zip_bytes(files)


def zip_names(data):
    return zipfile.ZipFile(io.BytesIO(data)).namelist()


class BaseCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="octop_market_test_")
        self.app = create_app({"DATA_DIR": self.tmp, "TESTING": True})
        self.client = self.app.test_client()

    # -- helpers --
    def login(self, password="admin123"):
        r = self.client.post("/admin/api/login", json={"password": password})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r

    def upload(self, url, data, filename="pkg.zip"):
        return self.client.post(url, data={"file": (io.BytesIO(data), filename)},
                                content_type="multipart/form-data")


class TestSkillMarket(BaseCase):
    def test_search_envelope_and_limit(self):
        r = self.client.get("/api/v1/search?q=天气")
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertIn("results", body)
        self.assertIsInstance(body["results"], list)
        self.assertGreaterEqual(len(body["results"]), 1)
        for item in body["results"]:
            self.assertIn("slug", item)
            self.assertTrue(item["slug"])
            self.assertTrue(item["iconUrl"].startswith("http"))

        r = self.client.get("/api/v1/search?q=weather&limit=1")
        self.assertEqual(len(r.get_json()["results"]), 1)
        # limit 越界自动收敛到 1..100
        r = self.client.get("/api/v1/search?q=&limit=999")
        self.assertLessEqual(len(r.get_json()["results"]), 100)
        r = self.client.get("/api/v1/search?q=a&limit=0")
        self.assertEqual(r.status_code, 200)

    def test_showcase_six_kinds(self):
        for kind in KINDS:
            r = self.client.get(f"/api/v1/showcase/{kind}")
            self.assertEqual(r.status_code, 200, kind)
            body = r.get_json()
            self.assertEqual(body["section"], kind)
            self.assertIsInstance(body["total"], int)
            self.assertIsInstance(body["skills"], list)
            self.assertEqual(body["total"], len(body["skills"]))
            for item in body["skills"]:
                self.assertIn("slug", item)
        self.assertEqual(self.client.get("/api/v1/showcase/unknown").status_code, 404)

    def test_download_skill_zip(self):
        r = self.client.get("/api/v1/download?slug=weather")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "application/zip")
        data = r.data
        self.assertLessEqual(len(data), 32 * 1024 * 1024)
        ok, err, names = inspect_zip_bytes(data)
        self.assertTrue(ok, err)
        self.assertIn("SKILL.md", names)
        self.assertLessEqual(len(names), 2000)

        self.assertEqual(self.client.get("/api/v1/download?slug=missing").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/download").status_code, 404)

    def test_unpublished_skill_hidden(self):
        self.login()
        skills = self.client.get("/admin/api/skills").get_json()["data"]
        target = next(s for s in skills if s["slug"] == "weather")
        r = self.client.put(f"/admin/api/skills/{target['id']}", json={"published": False})
        self.assertEqual(r.status_code, 200)
        res = self.client.get("/api/v1/search?q=天气").get_json()["results"]
        self.assertFalse(any(x["slug"] == "weather" for x in res))
        self.assertEqual(self.client.get("/api/v1/download?slug=weather").status_code, 404)
        for kind in KINDS:
            slugs = [x["slug"] for x in self.client.get(f"/api/v1/showcase/{kind}").get_json()["skills"]]
            self.assertNotIn("weather", slugs)

    def test_icon_route(self):
        r = self.client.get("/icons/skills/weather.svg")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "image/svg+xml")
        self.assertIn(b"<svg", r.data)


class TestSkillsets(BaseCase):
    def test_detail_and_download(self):
        r = self.client.get("/api/v1/skillsets/office-boost")
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertEqual(body["slug"], "office-boost")
        self.assertTrue(body.get("displayName"))
        self.assertTrue(body.get("summary"))
        self.assertIsInstance(body.get("skillSlugs"), list)
        self.assertGreater(len(body["skillSlugs"]), 0)

    def test_fallback_download_when_no_skill_slugs(self):
        body = self.client.get("/api/v1/skillsets/research-starter").get_json()
        self.assertEqual(body["slug"], "research-starter")
        self.assertNotIn("skillSlugs", body)
        r = self.client.get("/api/v1/skillsets/research-starter/download")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "application/zip")
        names = zip_names(r.data)
        self.assertIn("manifest.json", names)
        self.assertTrue(any(n.startswith("skillsets/") and n.endswith(".md") for n in names))
        manifest = json.loads(zipfile.ZipFile(io.BytesIO(r.data)).read("manifest.json"))
        self.assertTrue(manifest.get("skillSlugs") or manifest.get("skillSets"))
        self.assertEqual(self.client.get("/api/v1/skillsets/missing").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/skillsets/missing/download").status_code, 404)

    def test_skillsets_index_pagination_and_fields(self):
        r = self.client.get("/api/v1/skillsets?page=1&pageSize=2")
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertEqual(body["total"], 3)
        self.assertEqual(body["page"], 1)
        self.assertEqual(body["pageSize"], 2)
        self.assertEqual(len(body["skillSets"]), 2)
        self.assertTrue(set(body["scenes"]).issubset(set(CATEGORIES)))
        self.assertIn("行政综合", body["scenes"])
        for it in body["skillSets"]:
            self.assertTrue(it["slug"])
            self.assertTrue(it["displayName"])
            self.assertTrue(it["iconUrl"].startswith("http"))
            self.assertIsInstance(it["skillSlugs"], list)
            self.assertIsInstance(it["skillCount"], int)
            self.assertIn("scene", it)
            self.assertIn("subScene", it)
            self.assertTrue(it.get("workflowMd"))
        page2 = self.client.get("/api/v1/skillsets?page=2&pageSize=2").get_json()
        self.assertEqual(len(page2["skillSets"]), 1)
        slugs = [x["slug"] for x in body["skillSets"] + page2["skillSets"]]
        self.assertEqual(len(set(slugs)), 3)
        self.assertEqual(self.client.get("/api/v1/skillsets?page=9&pageSize=100").get_json()["skillSets"], [])

    def test_experts_hub_matches_octop_contract(self):
        r = self.client.get("/api/experts/hub")
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertEqual(set(body.keys()), {"items", "scenes"})
        items = body["items"]
        self.assertEqual(len(items), 8)
        expected_keys = {
            "id", "slug", "label", "description", "scene", "sub_scene", "icon_url",
            "icon_name", "color", "skill_slugs", "skill_count", "source", "featured",
            "task_examples",
        }
        for it in items:
            self.assertEqual(set(it.keys()), expected_keys, it["slug"])
            self.assertEqual(set(it["label"].keys()), {"zh", "en"})
            self.assertEqual(set(it["description"].keys()), {"zh", "en"})
            self.assertIsInstance(it["skill_slugs"], list)
            self.assertIsInstance(it["skill_count"], int)
            self.assertIsInstance(it["featured"], bool)
            self.assertEqual(it["source"], "portal")
            self.assertTrue(it["icon_url"].startswith("http"))
            self.assertNotIn("download_url", it)
            self.assertNotIn("content", it)        # 列表不返回正文
            self.assertNotIn("quick_prompts", it)  # 也不返回快捷提示
        self.assertEqual(set(body["scenes"]), {it["scene"] for it in items if it["scene"]})

        # skillset=1：只保留技能集目录里也有的 slug，与 /api/v1/skillsets 完全对齐
        hub_ss = self.client.get("/api/experts/hub?skillset=1").get_json()
        hub_slugs = {it["slug"] for it in hub_ss["items"]}
        self.assertEqual(hub_slugs, {"office-boost", "job-hunt-kit", "research-starter"})
        listed_slugs = {
            x["slug"] for x in self.client.get("/api/v1/skillsets?pageSize=100").get_json()["skillSets"]
        }
        self.assertEqual(hub_slugs, listed_slugs)
        # 技能集派生的卡片带出技能列表（research-starter 的技能来自其压缩包 manifest）
        research = next(it for it in hub_ss["items"] if it["slug"] == "research-starter")
        self.assertEqual(len(research["skill_slugs"]), 3)

        # q：中英文名称、简介、场景都能命中
        q_zh = [it["slug"] for it in self.client.get("/api/experts/hub?q=求职").get_json()["items"]]
        self.assertEqual(q_zh, ["job-hunt-kit", "career-coach"])
        q_en = [it["slug"] for it in self.client.get("/api/experts/hub?q=devops").get_json()["items"]]
        self.assertEqual(q_en, ["ops-engineer"])
        # scene 过滤后 scenes 仍返回全集
        dev = self.client.get("/api/experts/hub?scene=" + quote("研发设计")).get_json()
        self.assertEqual({it["slug"] for it in dev["items"]},
                         {"ops-engineer", "data-analyst", "research-starter"})
        self.assertEqual(dev["scenes"], body["scenes"])
        empty = self.client.get("/api/experts/hub?q=zzz-not-exist").get_json()
        self.assertEqual(empty["items"], [])
        self.assertEqual(empty["scenes"], body["scenes"])
        # featured 标记
        ops = next(it for it in items if it["slug"] == "ops-engineer")
        self.assertTrue(ops["featured"])

    def test_experts_hub_detail_and_install(self):
        r = self.client.get("/api/experts/hub/office-boost")
        self.assertEqual(r.status_code, 200)
        it = r.get_json()
        self.assertEqual(it["slug"], "office-boost")
        self.assertEqual(it["label"], {"zh": "办公效率增强包", "en": "办公效率增强包"})
        self.assertEqual(set(it["content"].keys()), {"zh", "en"})
        self.assertTrue(it["content"]["zh"])
        self.assertEqual(it["content"]["zh"], it["content"]["en"])
        self.assertIsInstance(it["quick_prompts"], list)
        self.assertGreaterEqual(len(it["quick_prompts"]), 1)
        for p in it["quick_prompts"]:
            self.assertEqual(set(p["title"].keys()), {"zh", "en"})
            self.assertEqual(set(p["description"].keys()), {"zh", "en"})
            self.assertEqual(set(p["prompt"].keys()), {"zh", "en"})
            self.assertTrue(p["color"].startswith("#"))
            self.assertIn("icon_name", p)
        self.assertNotIn("download_url", it)
        # 与 /api/market/experts 的同 slug 条目保持一致
        market = next(x for x in self.client.get("/api/market/experts").get_json()["data"]["items"]
                      if x["slug"] == "office-boost")
        self.assertEqual(it["skill_slugs"], market["skill_slugs"])
        market_desc = market["description"]
        self.assertEqual(it["description"]["zh"], market_desc["zh"] if isinstance(market_desc, dict) else market_desc)
        self.assertEqual(self.client.get("/api/experts/hub/nope").status_code, 404)
        # 安装由 Octop 运行时完成，市场返回 501 提示
        self.assertEqual(self.client.post("/api/experts/hub/office-boost/install").status_code, 501)


class TestPluginExpertMarket(BaseCase):
    def test_plugins_catalog_contract(self):
        r = self.client.get("/api/market/plugins")
        self.assertEqual(r.status_code, 200)
        self.assertLessEqual(len(r.data), 1024 * 1024)
        body = r.get_json()
        self.assertIs(body["success"], True)
        items = body["data"]["items"]
        self.assertIsInstance(items, list)
        self.assertGreater(len(items), 0)
        for it in items:
            self.assertIn("id", it)
            self.assertIn("version", it)
            self.assertIn("download_url", it)
            self.assertRegex(it["id"], SLUG_RE)
            self.assertTrue(it["download_url"].startswith("http://localhost/"))
            self.assertIn(f"/octop/market/plugins/{it['id']}/{it['version']}/", it["download_url"])
            self.assertIsInstance(it["requires"], list)

    def test_plugin_zip_matches_catalog(self):
        items = self.client.get("/api/market/plugins").get_json()["data"]["items"]
        it = next(x for x in items if x["id"] == "weather")
        r = self.client.get(it["download_url"].replace("http://localhost", ""))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "application/zip")
        zf = zipfile.ZipFile(io.BytesIO(r.data))
        self.assertIn("plugin.yaml", zf.namelist())
        yaml_text = zf.read("plugin.yaml").decode("utf-8")
        self.assertIn(f"id: {it['id']}", yaml_text)
        self.assertIn(f"version: {it['version']}", yaml_text)
        # 版本 / 文件名不符返回 404
        bad = f"/octop/market/plugins/weather/9.9.9/weather-9.9.9.zip"
        self.assertEqual(self.client.get(bad).status_code, 404)

    def test_experts_catalog_contract(self):
        r = self.client.get("/api/market/experts")
        self.assertEqual(r.status_code, 200)
        self.assertLessEqual(len(r.data), 1024 * 1024)
        body = r.get_json()
        self.assertIs(body["success"], True)
        items = body["data"]["items"]
        self.assertGreater(len(items), 0)
        for it in items:
            self.assertIn("slug", it)
            self.assertIn("download_url", it)
            self.assertRegex(it["slug"], SLUG_RE)
            self.assertTrue(it["download_url"].startswith("http://localhost/"))
            self.assertTrue(it.get("content"), "专家必须携带 content 供本地搜索与详情")
            self.assertIsInstance(it.get("quick_prompts"), list)
            self.assertGreater(len(it["quick_prompts"]), 0)
            self.assertIsInstance(it.get("skill_slugs"), list)
            self.assertIsInstance(it.get("task_examples"), dict)
            icon_url = it.get("icon_url") or ""
            self.assertTrue(icon_url == "" or icon_url.startswith("http"))

    def test_expert_zip_manifest_id_matches_slug(self):
        items = self.client.get("/api/market/experts").get_json()["data"]["items"]
        it = next(x for x in items if x["slug"] == "ops-engineer")
        r = self.client.get(it["download_url"].replace("http://localhost", ""))
        self.assertEqual(r.status_code, 200)
        zf = zipfile.ZipFile(io.BytesIO(r.data))
        self.assertIn("manifest.json", zf.namelist())
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        self.assertEqual(manifest["id"], it["slug"])

    def test_catalog_not_published_hidden(self):
        self.login()
        plugins = self.client.get("/admin/api/plugins").get_json()["data"]
        p = plugins[0]
        self.client.put(f"/admin/api/plugins/{p['id']}", json={"published": False})
        ids = [x["id"] for x in self.client.get("/api/market/plugins").get_json()["data"]["items"]]
        self.assertNotIn(p["plugin_id"], ids)
        self.assertEqual(self.client.get(p["effective_download_url"].replace("http://localhost", "")).status_code, 404)


class TestAdminAuthAndSettings(BaseCase):
    def test_auth_required(self):
        for method, url in [("get", "/admin/api/overview"), ("get", "/admin/api/skills"),
                            ("post", "/admin/api/skills"), ("put", "/admin/api/settings")]:
            r = getattr(self.client, method)(url, json={} if method != "get" else None)
            self.assertEqual(r.status_code, 401, url)
        self.assertEqual(self.client.post("/admin/api/login", json={"password": "wrong"}).status_code, 401)
        self.login()
        self.assertTrue(self.client.get("/admin/api/overview").get_json()["data"]["skills"]["total"] >= 1)

    def test_public_origin_validation_and_effect(self):
        self.login()
        r = self.client.put("/admin/api/settings", json={"public_origin": "http://market.internal:9000/path"})
        self.assertEqual(r.status_code, 400)
        r = self.client.put("/admin/api/settings", json={"public_origin": "ftp://market.internal"})
        self.assertEqual(r.status_code, 400)
        r = self.client.put("/admin/api/settings", json={"public_origin": "http://market.internal:9000/"})
        self.assertEqual(r.status_code, 200)
        items = self.client.get("/api/market/plugins").get_json()["data"]["items"]
        for it in items:
            self.assertTrue(it["download_url"].startswith("http://market.internal:9000/octop/market/plugins/"))
        # 恢复自动
        self.client.put("/admin/api/settings", json={"public_origin": ""})
        items = self.client.get("/api/market/plugins").get_json()["data"]["items"]
        self.assertTrue(items[0]["download_url"].startswith("http://localhost/"))

    def test_system_name_configurable(self):
        # 默认系统名称出现在后台登录页与门面页
        self.assertIn("Octop 私有市场", self.client.get("/admin").get_data(as_text=True))
        self.assertIn("Octop 私有市场", self.client.get("/").get_data(as_text=True))
        self.login()
        st = self.client.get("/admin/api/settings").get_json()["data"]
        self.assertEqual(st["system_name"], "Octop 私有市场")
        self.assertEqual(st["max_system_name_length"], 60)

        # 超长名称被拒绝
        r = self.client.put("/admin/api/settings", json={"system_name": "名" * 61})
        self.assertEqual(r.status_code, 400)

        # 修改后后台与门面页标题同步生效，并做 HTML 转义
        name = "星海 <研发> 私有市场"
        r = self.client.put("/admin/api/settings", json={"system_name": name})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["data"]["system_name"], name)
        admin_html = self.client.get("/admin").get_data(as_text=True)
        store_html = self.client.get("/").get_data(as_text=True)
        self.assertIn("星海 &lt;研发&gt; 私有市场", admin_html)
        self.assertIn("星海 &lt;研发&gt; 私有市场", store_html)

        # 留空恢复默认
        r = self.client.put("/admin/api/settings", json={"system_name": "   "})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["data"]["system_name"], "Octop 私有市场")

    def test_unified_categories_rankings_and_single_language(self):
        self.login()
        st = self.client.get("/admin/api/settings").get_json()["data"]
        self.assertEqual(tuple(st["categories"]), CATEGORIES)
        self.assertEqual(tuple(st["plugin_groups"]), CATEGORIES)
        self.assertEqual(tuple(st["expert_scenes"]), CATEGORIES)
        self.assertEqual(tuple(st["showcase_kinds"]), RANKING_KINDS)

        # 所有技能：统一分类、榜单写死四项、英文名称=显示名称、中文描述=描述
        for s in self.client.get("/admin/api/skills").get_json()["data"]:
            self.assertIn(s["category"], CATEGORIES, s["slug"])
            self.assertEqual(s["rankings"], list(RANKING_KINDS), s["slug"])
            self.assertEqual(s["name"], s["display_name"], s["slug"])
            self.assertEqual(s["description_zh"], s["description"], s["slug"])
        # 所有技能集 / 插件 / 专家：分类统一、中英文列复用同一份内容
        for s in self.client.get("/admin/api/skillsets").get_json()["data"]:
            self.assertIn(s["scene"], CATEGORIES, s["slug"])
            self.assertEqual(s["display_name_en"], s["display_name"], s["slug"])
            self.assertEqual(s["name"], s["display_name"], s["slug"])
            self.assertEqual(s["summary_en"], s["summary"], s["slug"])
            self.assertEqual(s["content_en"], s["content_zh"], s["slug"])
        for p in self.client.get("/admin/api/plugins").get_json()["data"]:
            self.assertIn(p["group_name"], CATEGORIES, p["plugin_id"])
            self.assertEqual(p["name_en"], p["name_zh"], p["plugin_id"])
            self.assertEqual(p["description_en"], p["description_zh"], p["plugin_id"])
        for e in self.client.get("/admin/api/experts").get_json()["data"]:
            self.assertIn(e["scene"], CATEGORIES, e["slug"])
            self.assertEqual(e["label_en"], e["label_zh"], e["slug"])
            self.assertEqual(e["description_en"], e["description_zh"], e["slug"])
            self.assertEqual(e["welcome_message_en"], e["welcome_message_zh"], e["slug"])
            self.assertEqual(e["content_en"], e["content_zh"], e["slug"])
            self.assertEqual(e["task_examples"]["en"], e["task_examples"]["zh"], e["slug"])

        # 对外目录的 Localized 字段为单一字符串（不再重复中英文）
        for it in self.client.get("/api/market/plugins").get_json()["data"]["items"]:
            self.assertIsInstance(it["name"], str)
            self.assertIsInstance(it["description"], str)
            self.assertIn(it["group"], CATEGORIES)
        for it in self.client.get("/api/market/experts").get_json()["data"]["items"]:
            self.assertIsInstance(it["label"], str)
            self.assertIsInstance(it["content"], str)
            self.assertIn(it["scene"], CATEGORIES)

        # 前端表单不再出现中英文双份输入与榜单勾选，技能列表也不再显示榜单列
        js = (Path(__file__).resolve().parent / "static" / "admin.js").read_text(encoding="utf-8")
        for forbidden in ("label: '英文名称", "label: '中文名称", "label: '中文描述'",
                          "label: '英文简介", "label: '中文设定", "label: '英文设定",
                          '所属榜单 rankings', 'name="rankings"', 'task_examples_en',
                          '<th>榜单</th>', '${ranks}'):
            self.assertNotIn(forbidden, js, forbidden)

    def test_change_password(self):
        self.login()
        r = self.client.put("/admin/api/settings", json={"current_password": "bad", "new_password": "newpass99"})
        self.assertEqual(r.status_code, 400)
        r = self.client.put("/admin/api/settings", json={"current_password": "admin123", "new_password": "newpass99"})
        self.assertEqual(r.status_code, 200)
        self.client.post("/admin/api/logout")
        self.assertEqual(self.client.post("/admin/api/login", json={"password": "admin123"}).status_code, 401)
        self.assertEqual(self.client.post("/admin/api/login", json={"password": "newpass99"}).status_code, 200)


class TestAdminCrudAndUploads(BaseCase):
    def test_skill_lifecycle_with_package(self):
        self.login()
        r = self.client.post("/admin/api/skills", json={
            "slug": "demo-skill", "display_name": "演示技能", "version": "0.1.0",
            "summary": "演示", "category": "工具", "labels": '{"demo": true}',
            "name": "Demo Skill", "description": "统一描述", "description_zh": "旧中文描述",
            "rankings": ["hot", "newest"],
        })
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        sid = r.get_json()["data"]["id"]
        self.assertEqual(r.get_json()["data"]["rankings"], list(RANKING_KINDS))
        self.assertEqual(r.get_json()["data"]["name"], "演示技能")
        self.assertEqual(r.get_json()["data"]["description_zh"], "统一描述")
        self.assertEqual(r.get_json()["data"]["category"], "工具")

        # 重名 / 非法 slug
        self.assertEqual(self.client.post("/admin/api/skills", json={"slug": "demo-skill"}).status_code, 400)
        self.assertEqual(self.client.post("/admin/api/skills", json={"slug": "-bad"}).status_code, 400)

        # 非法压缩包：缺 SKILL.md
        bad = make_zip({"readme.txt": "no skill"})
        self.assertEqual(self.upload(f"/admin/api/skills/{sid}/package", bad).status_code, 400)
        # 路径穿越包
        evil = make_zip({"../evil.txt": "x", "SKILL.md": "ok"})
        self.assertEqual(self.upload(f"/admin/api/skills/{sid}/package", evil).status_code, 400)

        # 合法包（单一顶层目录包裹）
        good = make_zip({"demo-skill/SKILL.md": "---\nname: demo-skill\n---\n# Demo\n",
                         "demo-skill/scripts/run.py": "print('hi')"})
        r = self.upload(f"/admin/api/skills/{sid}/package", good)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertTrue(r.get_json()["data"]["has_package"])

        # 可下载
        r = self.client.get("/api/v1/download?slug=demo-skill")
        self.assertEqual(r.status_code, 200)
        self.assertIn("demo-skill/SKILL.md", zip_names(r.data))
        # 榜单生效
        hot = [x["slug"] for x in self.client.get("/api/v1/showcase/hot").get_json()["skills"]]
        self.assertIn("demo-skill", hot)

        # 修改 slug/version -> 包自动迁移
        r = self.client.put(f"/admin/api/skills/{sid}", json={"slug": "demo-skill-2", "version": "0.2.0", "rankings": ["featured"]})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["data"]["rankings"], list(RANKING_KINDS))
        self.assertEqual(r.get_json()["data"]["package_file"], "skills/demo-skill-2/demo-skill-2-0.2.0.zip")
        self.assertEqual(self.client.get("/api/v1/download?slug=demo-skill").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/download?slug=demo-skill-2").status_code, 200)

        # 删除后包文件也被清理
        pkg_path = Path(self.tmp) / "packages" / "skills" / "demo-skill-2" / "demo-skill-2-0.2.0.zip"
        self.assertTrue(pkg_path.is_file())
        r = self.client.delete(f"/admin/api/skills/{sid}")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(pkg_path.exists())

    def test_plugin_lifecycle_and_yaml_validation(self):
        self.login()
        r = self.client.post("/admin/api/plugins", json={
            "plugin_id": "demo-plugin", "version": "1.0.0", "name_zh": "演示插件",
            "name_en": "Demo Plugin", "description_zh": "统一简介", "description_en": "English",
            "group_name": "tools", "icon": "🧪",
            "requires": "httpx>=0.27, requests",
        })
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        pid = r.get_json()["data"]["id"]
        self.assertEqual(r.get_json()["data"]["requires"], ["httpx>=0.27", "requests"])

        # id 不一致
        wrong_id = make_zip({"plugin.yaml": "id: other\nversion: 1.0.0\n", "main.py": "pass"})
        self.assertEqual(self.upload(f"/admin/api/plugins/{pid}/package", wrong_id).status_code, 400)
        # version 不一致
        wrong_ver = make_zip({"plugin.yaml": "id: demo-plugin\nversion: 9.9.9\n", "main.py": "pass"})
        self.assertEqual(self.upload(f"/admin/api/plugins/{pid}/package", wrong_ver).status_code, 400)
        # 缺少 plugin.yaml
        self.assertEqual(self.upload(f"/admin/api/plugins/{pid}/package", make_zip({"a.txt": "x"})).status_code, 400)

        good = make_zip({"plugin.yaml": "id: demo-plugin\nversion: 1.0.0\nname:\n  zh: 演示\n", "main.py": "pass"})
        r = self.upload(f"/admin/api/plugins/{pid}/package", good)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

        # 目录出现且可下载、yaml 匹配
        items = self.client.get("/api/market/plugins").get_json()["data"]["items"]
        it = next(x for x in items if x["id"] == "demo-plugin")
        self.assertEqual(it["name"], "演示插件")
        self.assertEqual(it["description"], "统一简介")
        self.assertEqual(it["group"], "工具")
        r = self.client.get(it["download_url"].replace("http://localhost", ""))
        self.assertEqual(r.status_code, 200)
        self.assertIn("plugin.yaml", zip_names(r.data))

        # 改版本并上传新包
        self.client.put(f"/admin/api/plugins/{pid}", json={"version": "1.1.0"})
        new_zip = make_zip({"plugin.yaml": "id: demo-plugin\nversion: 1.1.0\n", "main.py": "pass"})
        r = self.upload(f"/admin/api/plugins/{pid}/package", new_zip)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = self.client.get("/api/market/plugins").get_json()["data"]["items"]
        it = next(x for x in items if x["id"] == "demo-plugin")
        self.assertIn("/1.1.0/demo-plugin-1.1.0.zip", it["download_url"])
        self.assertEqual(self.client.get(it["download_url"].replace("http://localhost", "")).status_code, 200)

    def test_expert_lifecycle_and_manifest_validation(self):
        self.login()
        prompts = [{"title": {"zh": "示范", "en": "Demo"}, "description": "d", "prompt": "p",
                    "color": "#fff", "icon_name": "star"}]
        r = self.client.post("/admin/api/experts", json={
            "slug": "demo-expert", "label_zh": "演示专家", "label_en": "Demo Expert",
            "scene": "tech", "sub_scene": "demo", "color": "#4f46e5", "icon_name": "star",
            "skill_slugs": "weather, translate-pro", "skill_count": 0,
            "content_zh": "# 演示\n\n你是演示专家。", "content_en": "# Demo",
            "quick_prompts": json.dumps(prompts, ensure_ascii=False),
            "task_examples": {"zh": ["每天早上帮我做演示"], "en": ["Run the demo every morning"]},
        })
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        e = r.get_json()["data"]
        eid = e["id"]
        self.assertEqual(e["skill_count"], 2)
        self.assertEqual(len(e["quick_prompts"]), 1)
        self.assertEqual(e["quick_prompts"][0]["title"], "示范")
        self.assertEqual(e["task_examples"]["zh"], ["每天早上帮我做演示"])
        self.assertEqual(e["task_examples"]["en"], ["每天早上帮我做演示"])
        self.assertEqual(e["label_en"], "演示专家")
        self.assertEqual(e["content_en"], "# 演示\n\n你是演示专家。")
        self.assertEqual(e["scene"], "研发设计")

        # manifest id 不匹配
        bad = make_zip({"manifest.json": json.dumps({"id": "someone-else"}), "README.md": "x"})
        self.assertEqual(self.upload(f"/admin/api/experts/{eid}/package", bad).status_code, 400)
        # 缺 manifest.json
        self.assertEqual(self.upload(f"/admin/api/experts/{eid}/package", make_zip({"README.md": "x"})).status_code, 400)

        good = make_zip({"manifest.json": json.dumps({"id": "demo-expert", "version": "1.0.0"}),
                         "README.md": "demo", "expert.md": "# Demo"})
        r = self.upload(f"/admin/api/experts/{eid}/package", good)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

        items = self.client.get("/api/market/experts").get_json()["data"]["items"]
        it = next(x for x in items if x["slug"] == "demo-expert")
        self.assertEqual(it["label"], "演示专家")
        self.assertEqual(it["scene"], "研发设计")
        self.assertEqual(it["skill_slugs"], ["weather", "translate-pro"])
        self.assertEqual(it["content"], "# 演示\n\n你是演示专家。")
        self.assertEqual(it["download_url"].split("/octop/")[0], "http://localhost")
        r = self.client.get(it["download_url"].replace("http://localhost", ""))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(json.loads(zipfile.ZipFile(io.BytesIO(r.data)).read("manifest.json"))["id"], "demo-expert")

        # 非法的 quick_prompts JSON 应报错
        r = self.client.put(f"/admin/api/experts/{eid}", json={"quick_prompts": "{bad json"})
        self.assertEqual(r.status_code, 400)

    def test_skillset_upload_validation(self):
        self.login()
        r = self.client.post("/admin/api/skillsets", json={
            "slug": "demo-pack", "display_name": "演示技能包", "scene": "研发设计",
            "skill_slugs": "weather", "workflow_md": "# Demo\n",
        })
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        sid = r.get_json()["data"]["id"]
        # 缺 manifest
        self.assertEqual(self.upload(f"/admin/api/skillsets/{sid}/package", make_zip({"a.md": "x"})).status_code, 400)
        # 有 manifest 但缺工作流说明
        self.assertEqual(self.upload(f"/admin/api/skillsets/{sid}/package", make_zip({"manifest.json": '{"skillSlugs":[]}'})).status_code, 400)
        good = make_zip({"manifest.json": '{"skillSlugs":["weather"]}', "skillsets/demo-pack.md": "# Demo"})
        r = self.upload(f"/admin/api/skillsets/{sid}/package", good)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def test_skillset_admin_fields_and_expert_sync(self):
        self.login()
        r = self.client.post("/admin/api/skillsets", json={
            "slug": "demo-hub-kit", "display_name": "演示技能集", "display_name_en": "Demo Hub Kit",
            "name": "Demo Hub Kit", "summary": "中文简介", "summary_en": "English summary",
            "description": "描述", "scene": "academic", "sub_scene": "demo",
            "content_zh": "# 演示技能集", "content_en": "# Demo kit",
            "skill_slugs": "weather, translate-pro",
            "workflow_md": "# Demo\n\n1. 收集资料\n2. 生成结论\n",
        })
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()["data"]
        self.assertEqual(data["display_name_en"], "演示技能集")
        self.assertEqual(data["name"], "演示技能集")
        self.assertEqual(data["summary_en"], "中文简介")
        self.assertEqual(data["sub_scene"], "demo")
        self.assertEqual(data["content_zh"], "# 演示技能集")
        self.assertEqual(data["content_en"], "# 演示技能集")
        self.assertEqual(data["scene"], "研发设计")

        # 技能集列表（SKILLSET_ORIGIN）返回新字段
        listed = next(x for x in self.client.get("/api/v1/skillsets?pageSize=100").get_json()["skillSets"]
                      if x["slug"] == "demo-hub-kit")
        self.assertEqual(listed["displayNameEn"], "演示技能集")
        self.assertEqual(listed["subScene"], "demo")
        self.assertEqual(listed["scene"], "研发设计")
        self.assertEqual(listed["skillCount"], 2)

        # 新技能集自动同步同 slug 专家卡片，可在 /api/experts/hub?skillset=1 看到
        hub = self.client.get("/api/experts/hub?skillset=1").get_json()
        card = next(it for it in hub["items"] if it["slug"] == "demo-hub-kit")
        self.assertEqual(card["skill_slugs"], ["weather", "translate-pro"])
        self.assertEqual(card["skill_count"], 2)
        self.assertEqual(card["label"], {"zh": "演示技能集", "en": "演示技能集"})
        detail = self.client.get("/api/experts/hub/demo-hub-kit").get_json()
        self.assertEqual(detail["content"], {"zh": "# 演示技能集", "en": "# 演示技能集"})
        self.assertEqual(len(detail["quick_prompts"]), 2)
        self.assertEqual(detail["quick_prompts"][0]["description"], {"zh": "收集资料", "en": "收集资料"})
        # 派生出的专家安装包可下载
        pkg = self.client.get("/octop/market/experts/demo-hub-kit/1.0.0/demo-hub-kit-1.0.0.zip")
        self.assertEqual(pkg.status_code, 200)
        manifest = json.loads(zipfile.ZipFile(io.BytesIO(pkg.data)).read("manifest.json"))
        self.assertEqual(manifest["id"], "demo-hub-kit")

        # 更新技能集字段
        r = self.client.put(f"/admin/api/skillsets/{data['id']}", json={
            "summary": "更新简介", "sub_scene": "demo-2",
        })
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["data"]["summary_en"], "更新简介")
        self.assertEqual(r.get_json()["data"]["sub_scene"], "demo-2")

    def test_import_real_catalog_files(self):
        self.login()
        root = Path(__file__).resolve().parent.parent
        plugins_file = root / "plugins.json"
        experts_file = root / "experts.json"
        if not plugins_file.is_file() or not experts_file.is_file():
            self.skipTest("工作目录未找到 plugins.json / experts.json")

        payload = json.loads(plugins_file.read_text(encoding="utf-8"))
        existing_pids = {x["id"] for x in self.client.get("/api/market/plugins").get_json()["data"]["items"]}
        real_pids = {x["id"] for x in payload["data"]["items"]}
        overlap_p = len(existing_pids & real_pids)
        r = self.client.post("/admin/api/import/catalog", json={"type": "plugins", "payload": payload})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        res = r.get_json()["data"]
        self.assertEqual(res["total"], 27)
        self.assertEqual(res["created"], 27 - overlap_p)
        self.assertEqual(res["updated"], overlap_p)
        self.assertEqual(res["skipped"], 0)

        payload = json.loads(experts_file.read_text(encoding="utf-8"))
        existing_slugs = {x["slug"] for x in self.client.get("/api/market/experts").get_json()["data"]["items"]}
        real_slugs = {x["slug"] for x in payload["data"]["items"]}
        overlap_e = len(existing_slugs & real_slugs)
        r = self.client.post("/admin/api/import/catalog", json={"type": "experts", "payload": payload})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        res = r.get_json()["data"]
        self.assertEqual(res["total"], 79)
        self.assertEqual(res["created"], 79 - overlap_e)
        self.assertEqual(res["updated"], overlap_e)
        # 重复导入应全部更新
        r = self.client.post("/admin/api/import/catalog", json={"type": "plugins", "payload": payload if False else json.loads(plugins_file.read_text(encoding="utf-8"))})
        self.assertEqual(r.get_json()["data"]["updated"], 27)
        self.assertEqual(r.get_json()["data"]["created"], 0)

        # 导入后的目录仍需满足 Octop 约束：<=1MiB、success=true、无公网图标、字段齐全
        r = self.client.get("/api/market/experts")
        self.assertEqual(r.status_code, 200)
        self.assertLessEqual(len(r.data), 1024 * 1024)
        items = r.get_json()["data"]["items"]
        self.assertEqual(len(items), 8 + 79 - overlap_e)
        for it in items:
            self.assertTrue(it["download_url"].startswith("http://localhost/"))
            self.assertFalse((it.get("icon_url") or "").startswith("http://download.octop.cloud"))
            self.assertTrue(it.get("content"), it["slug"])
            self.assertIsInstance(it.get("quick_prompts"), list)
        r = self.client.get("/api/market/plugins")
        self.assertLessEqual(len(r.data), 1024 * 1024)
        for it in r.get_json()["data"]["items"]:
            self.assertFalse(str(it.get("icon") or "").startswith("http://"))


class TestStorefrontCustomization(BaseCase):
    def test_hero_settings_and_pages(self):
        self.login()
        st = self.client.get("/admin/api/settings").get_json()["data"]
        self.assertEqual(st["hero_icon"], "🐙")
        self.assertEqual(st["hero_brand"], "Octop AI Market")
        self.assertEqual(st["hero_title"], "")
        self.assertIn("内网AI技能专家市场服务", st["hero_subtitle"])
        self.assertEqual(st["footer_text"], "")
        self.assertIn("{system_name}", st["default_footer_text"])
        default_foot = ('<div class="foot">Octop 私有市场 · Flask + SQLite · 仅供内网部署使用 · '
                        '点击任意条目标题查看详情</div>')
        self.assertIn(default_foot, self.client.get("/").get_data(as_text=True))

        payload = {
            "hero_icon": "🚀",
            "hero_brand": "My Market Brand",
            "hero_title": "我的私有市场",
            "hero_subtitle": "内网技能与专家一站式入口",
        }
        r = self.client.put("/admin/api/settings", json=payload)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        st = r.get_json()["data"]
        for k, v in payload.items():
            self.assertEqual(st[k], v)

        page = self.client.get("/").get_data(as_text=True)
        for v in payload.values():
            self.assertIn(v, page)
        self.assertIn("点击任意条目标题查看详情", page)
        self.assertNotIn("/storedetail", page)
        self.assertEqual(self.client.get("/storedetail").status_code, 404)

        # 主标题留空时跟随系统名称
        r = self.client.put("/admin/api/settings", json={"hero_title": ""})
        self.assertEqual(r.status_code, 200)
        self.assertIn("<h1>Octop 私有市场</h1>", self.client.get("/").get_data(as_text=True))

        # 图标支持 http(s) 图片地址，拒绝过长非地址文本
        self.assertEqual(self.client.put("/admin/api/settings", json={"hero_icon": "x" * 40}).status_code, 400)
        r = self.client.put("/admin/api/settings", json={"hero_icon": "https://example.com/logo.png"})
        self.assertEqual(r.status_code, 200)
        self.assertIn('<img src="https://example.com/logo.png"', self.client.get("/").get_data(as_text=True))

        # 页脚文案可配置，支持 {system_name} 占位符，留空恢复默认，输出经 HTML 转义
        r = self.client.put("/admin/api/settings", json={"footer_text": "© {system_name} · 内网私有部署"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["data"]["footer_text"], "© {system_name} · 内网私有部署")
        self.assertIn('<div class="foot">© Octop 私有市场 · 内网私有部署</div>',
                      self.client.get("/").get_data(as_text=True))
        self.assertEqual(
            self.client.put("/admin/api/settings", json={"footer_text": "x" * 301}).status_code, 400)
        r = self.client.put("/admin/api/settings", json={"footer_text": "<b>raw</b>"})
        self.assertEqual(r.status_code, 200)
        escaped_page = self.client.get("/").get_data(as_text=True)
        self.assertIn('<div class="foot">&lt;b&gt;raw&lt;/b&gt;</div>', escaped_page)
        self.assertNotIn("<b>raw</b>", escaped_page)
        r = self.client.put("/admin/api/settings", json={"footer_text": ""})
        self.assertEqual(r.status_code, 200)
        self.assertIn('<div class="foot">Octop 私有市场 · Flask + SQLite · 仅供内网部署使用 · 点击任意条目标题查看详情</div>',
                      self.client.get("/").get_data(as_text=True))

    def test_storefront_tabs_order_and_skillset_tab(self):
        page = self.client.get("/").get_data(as_text=True)
        tabs = re.findall(r'data-tab="([a-z]+)"', page)
        self.assertEqual(tabs, ["experts", "skills", "skillsets", "plugins"])
        for label in ("专家市场", "技能市场", "技能包市场", "插件市场"):
            self.assertIn(label, page)
        # 四类市场的标题均可点击弹出详情
        for kind in ("experts", "skills", "skillsets", "plugins"):
            self.assertIn(f'class="card-main" data-detail-kind="{kind}"', page)
        # 点击区覆盖「头像 + 标题 + 简介」，标签与下载按钮在热区之外
        self.assertEqual(page.count('class="card-main"'), 4)
        self.assertEqual(page.count('<div class="desc">${esc(desc)}</div>'), 4)
        self.assertIn('<span class="title-link">', page)
        for fn in ("openDetail", "closeDetail", "expertDetail", "skillDetail", "skillsetDetail", "pluginDetail"):
            self.assertIn(fn, page)
        self.assertIn('id="detailMask"', page)
        for field in ("e.content", "e.quick_prompts", "e.task_examples", "e.welcome_message",
                      "s.description || s.description_zh", "s.skillSlugs", "s.workflowMd", "p.requires"):
            self.assertIn(field, page)
        for label in ("'简介'", "'描述'", "'包含技能'", "'工作流说明'"):
            self.assertIn(label, page)
        # 技能包市场对应后台技能包管理（/api/v1/skillsets）
        self.assertIn("/api/v1/skillsets?page=1&pageSize=100", page)
        self.assertGreaterEqual(len(self.client.get("/api/v1/skillsets").get_json()["skillSets"]), 1)

    def test_admin_menu_order_and_skill_package_labels(self):
        self.login()
        page = self.client.get("/admin").get_data(as_text=True)
        labels = re.findall(r'class="nav-label">([^<]+)<', page)
        self.assertEqual(
            labels,
            ["概览", "专家管理", "技能管理", "技能包管理", "插件管理", "导入目录", "系统设置"],
        )
        self.assertNotIn("技能集管理", page)
        js = (Path(__file__).resolve().parent / "static" / "admin.js").read_text(encoding="utf-8")
        self.assertIn("技能包管理", js)
        self.assertNotIn("技能集", js)
        self.assertIn("门面定制", js)
        self.assertIn("footer_text", js)
        self.assertIn("页脚文案", js)
        self.assertIn("saveStorefrontSettings", js)


class TestCategoryManagement(BaseCase):
    def test_category_add_rename_sync_and_delete(self):
        self.login()
        # 默认分类与使用统计
        r = self.client.get("/admin/api/categories")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()["data"]
        self.assertEqual(tuple(data["categories"]), CATEGORIES)
        self.assertEqual(tuple(data["default_categories"]), CATEGORIES)
        self.assertEqual(data["max_categories"], 30)
        self.assertEqual(data["max_category_name_length"], 20)
        self.assertEqual(set(data["usage"]), set(CATEGORIES))

        # 校验：空、超长、重复
        self.assertEqual(self.client.post("/admin/api/categories", json={"name": "  "}).status_code, 400)
        self.assertEqual(self.client.post("/admin/api/categories", json={"name": "分" * 21}).status_code, 400)
        self.assertEqual(self.client.post("/admin/api/categories", json={"name": "工具"}).status_code, 400)
        r = self.client.post("/admin/api/categories", json={"name": "测试分类"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["data"]["categories"][-1], "测试分类")
        self.assertEqual(self.client.post("/admin/api/categories", json={"name": "测试分类"}).status_code, 400)

        # 在四类条目上使用新分类
        r = self.client.post("/admin/api/skills", json={
            "slug": "cat-skill", "display_name": "分类技能", "version": "0.1.0",
            "summary": "演示", "category": "测试分类", "labels": {},
        })
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["data"]["category"], "测试分类")
        r = self.client.post("/admin/api/skillsets", json={
            "slug": "cat-kit", "display_name": "分类技能包", "scene": "测试分类",
            "skill_slugs": "weather", "workflow_md": "# Demo\n\n1. 步骤一\n2. 步骤二\n",
        })
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["data"]["scene"], "测试分类")
        r = self.client.post("/admin/api/plugins", json={
            "plugin_id": "cat-plugin", "version": "1.0.0", "name_zh": "分类插件",
            "description_zh": "演示", "group_name": "测试分类", "icon": "🧪",
        })
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["data"]["group_name"], "测试分类")
        r = self.client.post("/admin/api/experts", json={
            "slug": "cat-expert", "label_zh": "分类专家", "scene": "测试分类",
            "description_zh": "演示", "skill_slugs": "weather", "content_zh": "# 分类专家",
        })
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["data"]["scene"], "测试分类")

        usage = self.client.get("/admin/api/categories").get_json()["data"]["usage"]["测试分类"]
        # 技能 1、技能包 1、插件 1、专家 2（手动专家 + 技能包自动同步的同 slug 专家）
        self.assertEqual(usage, {"skills": 1, "skillsets": 1, "plugins": 1, "experts": 2, "total": 5})

        # 改名：同步四张表；重名 / 不存在 / 超长被拒
        self.assertEqual(self.client.put("/admin/api/categories", json={
            "old_name": "测试分类", "new_name": "工具"}).status_code, 400)
        self.assertEqual(self.client.put("/admin/api/categories", json={
            "old_name": "不存在", "new_name": "新名"}).status_code, 404)
        self.assertEqual(self.client.put("/admin/api/categories", json={
            "old_name": "测试分类", "new_name": "名" * 21}).status_code, 400)
        r = self.client.put("/admin/api/categories", json={
            "old_name": "测试分类", "new_name": "测试分类B"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        body = r.get_json()["data"]
        self.assertEqual(body["synced"], usage)
        self.assertIn("测试分类B", body["categories"])
        self.assertNotIn("测试分类", body["categories"])
        # 仅名称相同：零变更且不报错
        r = self.client.put("/admin/api/categories", json={
            "old_name": "测试分类B", "new_name": "测试分类B"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["data"]["synced"]["total"], 0)

        # 后台与对外接口均已同步
        skills = self.client.get("/admin/api/skills").get_json()["data"]
        self.assertEqual(next(x for x in skills if x["slug"] == "cat-skill")["category"], "测试分类B")
        skillsets = self.client.get("/admin/api/skillsets").get_json()["data"]
        self.assertEqual(next(x for x in skillsets if x["slug"] == "cat-kit")["scene"], "测试分类B")
        plugins = self.client.get("/admin/api/plugins").get_json()["data"]
        self.assertEqual(next(x for x in plugins if x["plugin_id"] == "cat-plugin")["group_name"], "测试分类B")
        experts = {x["slug"]: x for x in self.client.get("/admin/api/experts").get_json()["data"]}
        self.assertEqual(experts["cat-expert"]["scene"], "测试分类B")
        self.assertEqual(experts["cat-kit"]["scene"], "测试分类B")

        public_skills = self.client.get("/api/v1/search?limit=100").get_json()["results"]
        self.assertEqual(next(x for x in public_skills if x["slug"] == "cat-skill")["category"], "测试分类B")
        public_sets = self.client.get("/api/v1/skillsets?pageSize=100").get_json()["skillSets"]
        self.assertEqual(next(x for x in public_sets if x["slug"] == "cat-kit")["scene"], "测试分类B")
        public_plugins = self.client.get("/api/market/plugins").get_json()["data"]["items"]
        self.assertEqual(next(x for x in public_plugins if x["id"] == "cat-plugin")["group"], "测试分类B")
        public_experts = self.client.get("/api/market/experts").get_json()["data"]["items"]
        self.assertEqual(next(x for x in public_experts if x["slug"] == "cat-expert")["scene"], "测试分类B")

        # 重启（同数据目录）后自定义分类不被启动归一化还原
        app2 = create_app({"DATA_DIR": self.tmp, "TESTING": True})
        client2 = app2.test_client()
        self.assertEqual(client2.post("/admin/api/login", json={"password": "admin123"}).status_code, 200)
        st2 = client2.get("/admin/api/settings").get_json()["data"]
        self.assertIn("测试分类B", st2["categories"])
        self.assertEqual(st2["categories"], list(CATEGORIES) + ["测试分类B"])
        skills2 = client2.get("/admin/api/skills").get_json()["data"]
        self.assertEqual(next(x for x in skills2 if x["slug"] == "cat-skill")["category"], "测试分类B")

        # 删除：有数据且未指定迁移 -> 400；非法迁移 -> 400；迁移到「工具」-> 200
        self.assertEqual(self.client.delete("/admin/api/categories", json={"name": "测试分类B"}).status_code, 400)
        self.assertEqual(self.client.delete("/admin/api/categories", json={
            "name": "测试分类B", "move_to": "不存在"}).status_code, 400)
        self.assertEqual(self.client.delete("/admin/api/categories", json={"name": "不存在"}).status_code, 404)
        r = self.client.delete("/admin/api/categories", json={"name": "测试分类B", "move_to": "工具"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()["data"]
        self.assertEqual(data["moved"], usage)
        self.assertNotIn("测试分类B", data["categories"])
        self.assertEqual(data["usage"]["测试分类B"] if "测试分类B" in data["usage"] else None, None)
        # 迁移后四类条目分类全部变成「工具」
        skills = self.client.get("/admin/api/skills").get_json()["data"]
        self.assertEqual(next(x for x in skills if x["slug"] == "cat-skill")["category"], "工具")
        skillsets = self.client.get("/admin/api/skillsets").get_json()["data"]
        self.assertEqual(next(x for x in skillsets if x["slug"] == "cat-kit")["scene"], "工具")
        plugins = self.client.get("/admin/api/plugins").get_json()["data"]
        self.assertEqual(next(x for x in plugins if x["plugin_id"] == "cat-plugin")["group_name"], "工具")
        experts = {x["slug"]: x for x in self.client.get("/admin/api/experts").get_json()["data"]}
        self.assertEqual(experts["cat-expert"]["scene"], "工具")
        self.assertEqual(experts["cat-kit"]["scene"], "工具")

        # 前端：后台设置页有分类管理面板且分类选项动态读取，不再写死 const CATEGORIES
        js = (Path(__file__).resolve().parent / "static" / "admin.js").read_text(encoding="utf-8")
        for needle in ("分类管理", "addCategory", "renameCategory", "deleteCategory",
                       "openCategoryDeleteModal", "getCategories", "/categories"):
            self.assertIn(needle, js)
        self.assertNotIn("const CATEGORIES =", js)

    def test_rename_default_category_persists_across_restart(self):
        self.login()
        r = self.client.put("/admin/api/categories", json={"old_name": "工具", "new_name": "通用工具"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["data"]["synced"]["total"], self.client.get(
            "/admin/api/categories").get_json()["data"]["usage"]["通用工具"]["total"])
        st = self.client.get("/admin/api/settings").get_json()["data"]
        self.assertIn("通用工具", st["categories"])
        self.assertNotIn("工具", st["categories"])
        # 旧数据里分类为「工具」的条目全部改名
        skills = self.client.get("/admin/api/skills").get_json()["data"]
        self.assertTrue(any(x["category"] == "通用工具" for x in skills))
        self.assertFalse(any(x["category"] == "工具" for x in skills))
        # 后台新增条目时下拉/接口只接受当前分类
        public_plugins = self.client.get("/api/market/plugins").get_json()["data"]["items"]
        self.assertFalse(any(x["group"] == "工具" for x in public_plugins))

        app2 = create_app({"DATA_DIR": self.tmp, "TESTING": True})
        client2 = app2.test_client()
        client2.post("/admin/api/login", json={"password": "admin123"})
        st2 = client2.get("/admin/api/settings").get_json()["data"]
        self.assertIn("通用工具", st2["categories"])
        self.assertNotIn("工具", st2["categories"])
        skills2 = client2.get("/admin/api/skills").get_json()["data"]
        self.assertFalse(any(x["category"] == "工具" for x in skills2))


if __name__ == "__main__":
    unittest.main(verbosity=2)
