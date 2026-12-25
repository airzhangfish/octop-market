"""示例数据与安装包生成。

首次初始化数据库时调用 seed_demo()，填充演示用技能/技能集/插件/专家，
并在 data/packages 下生成符合 Octop 校验规则的 ZIP 包：

- 技能包：根目录或唯一顶层目录含 SKILL.md
- 插件包：含 plugin.yaml，其中 id/version 与目录一致
- 专家包：含 manifest.json，其中 id 与目录 slug 一致
- 技能集包：含 manifest.json（skillSlugs / skillSets[].skillSlugs）与 skillsets/{slug}.md
"""
import json
import re
import sqlite3
import zipfile
from pathlib import Path

from config import SCENE_COLORS, SCENE_ICONS
from utils import build_zip_bytes, now_iso, parse_json


def _write_zip(package_dir: Path, rel: str, files: dict):
    path = package_dir / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(build_zip_bytes(files))
    return rel


# ---------------------------------------------------------------------------
# 技能
# ---------------------------------------------------------------------------
SKILLS = [
    {
        "slug": "weather", "display_name": "天气查询", "name": "Weather",
        "summary": "查询城市实时天气与未来一周预报",
        "description": "输入城市名称即可获取实时天气、温度、湿度、风力以及未来七天预报，适合出行与生活安排。",
        "description_zh": "输入城市名称即可获取实时天气、温度、湿度、风力以及未来七天预报，适合出行与生活安排。",
        "version": "0.1.0", "category": "lifestyle",
        "labels": {"official": True, "tags": ["天气", "生活"]},
        "downloads": 1280, "installs": 640, "stars": 96,
        "kinds": ["hot", "featured", "recommended", "trending"],
        "updated_at": "2026-12-20T09:00:00Z",
    },
    {
        "slug": "stock-analysis", "display_name": "股票行情分析", "name": "Stock Analysis",
        "summary": "A股、港股、美股行情与基本面快照",
        "description": "查询个股实时行情、估值指标与近期趋势，输出结构化分析摘要，辅助投资研究。",
        "description_zh": "查询个股实时行情、估值指标与近期趋势，输出结构化分析摘要，辅助投资研究。",
        "version": "0.2.1", "category": "finance",
        "labels": {"premium": True, "tags": ["股票", "金融"]},
        "downloads": 980, "installs": 430, "stars": 88,
        "kinds": ["hot", "trending", "paid"],
        "updated_at": "2026-12-19T10:30:00Z",
    },
    {
        "slug": "meeting-notes", "display_name": "会议纪要整理", "name": "Meeting Notes",
        "summary": "把会议记录整理成结论、待办与责任人清单",
        "description": "将零散的会议记录或录音转写文本整理为结构化纪要，自动提炼结论、待办事项、负责人与截止时间。",
        "description_zh": "将零散的会议记录或录音转写文本整理为结构化纪要，自动提炼结论、待办事项、负责人与截止时间。",
        "version": "0.1.0", "category": "productivity",
        "labels": {"official": True, "tags": ["办公", "效率"]},
        "downloads": 760, "installs": 310, "stars": 71,
        "kinds": ["hot", "featured", "newest", "recommended"],
        "updated_at": "2026-12-21T08:00:00Z",
    },
    {
        "slug": "translate-pro", "display_name": "多语言翻译", "name": "Translate Pro",
        "summary": "中英日韩等多语言互译，保留专业术语与格式",
        "description": "支持段落级多语言互译，保留 Markdown 结构与专业术语，可指定语气与目标读者。",
        "description_zh": "支持段落级多语言互译，保留 Markdown 结构与专业术语，可指定语气与目标读者。",
        "version": "0.3.0", "category": "tools",
        "labels": {"official": True, "tags": ["翻译", "语言"]},
        "downloads": 1120, "installs": 520, "stars": 83,
        "kinds": ["hot", "featured", "trending"],
        "updated_at": "2026-12-18T15:00:00Z",
    },
    {
        "slug": "resume-optimizer", "display_name": "简历优化助手", "name": "Resume Optimizer",
        "summary": "针对目标岗位重写简历亮点与关键词",
        "description": "对照职位描述诊断简历匹配度，量化工作成果、重组经历表达，并给出投递建议。",
        "description_zh": "对照职位描述诊断简历匹配度，量化工作成果、重组经历表达，并给出投递建议。",
        "version": "0.1.2", "category": "career",
        "labels": {"tags": ["求职", "简历"]},
        "downloads": 640, "installs": 280, "stars": 62,
        "kinds": ["newest", "recommended"],
        "updated_at": "2026-12-21T11:20:00Z",
    },
    {
        "slug": "paper-reader", "display_name": "论文精读助手", "name": "Paper Reader",
        "summary": "拆解论文方法、实验与贡献，生成阅读笔记",
        "description": "上传或粘贴论文内容，提炼研究问题、方法框架、实验结果与局限性，并生成可复习的阅读笔记。",
        "description_zh": "上传或粘贴论文内容，提炼研究问题、方法框架、实验结果与局限性，并生成可复习的阅读笔记。",
        "version": "0.1.0", "category": "academic",
        "labels": {"tags": ["学术", "论文"]},
        "downloads": 520, "installs": 260, "stars": 58,
        "kinds": ["newest", "featured"],
        "updated_at": "2026-12-22T07:30:00Z",
    },
    {
        "slug": "excel-wizard", "display_name": "表格数据助手", "name": "Excel Wizard",
        "summary": "用自然语言完成表格清洗、统计与图表建议",
        "description": "描述你的目标，自动给出公式、透视方案或 SQL，并解释每一步数据处理逻辑。",
        "description_zh": "描述你的目标，自动给出公式、透视方案或 SQL，并解释每一步数据处理逻辑。",
        "version": "0.2.0", "category": "productivity",
        "labels": {"tags": ["表格", "数据分析"]},
        "downloads": 890, "installs": 400, "stars": 77,
        "kinds": ["hot", "recommended"],
        "updated_at": "2026-12-17T12:00:00Z",
    },
    {
        "slug": "travel-planner", "display_name": "智能行程规划", "name": "Travel Planner",
        "summary": "按天生成含交通、餐饮与预算的旅行计划",
        "description": "根据目的地、天数、预算与偏好生成逐日行程，包含交通方式、景点顺序、餐饮推荐与费用估算。",
        "description_zh": "根据目的地、天数、预算与偏好生成逐日行程，包含交通方式、景点顺序、餐饮推荐与费用估算。",
        "version": "0.1.0", "category": "lifestyle",
        "labels": {"tags": ["旅行", "规划"]},
        "downloads": 430, "installs": 210, "stars": 45,
        "kinds": ["newest", "trending"],
        "updated_at": "2026-12-21T16:40:00Z",
    },
    {
        "slug": "code-review", "display_name": "代码审查助手", "name": "Code Review",
        "summary": "按安全、性能、可维护性维度审查代码变更",
        "description": "对提交的代码片段或 diff 进行审查，按严重程度列出问题、风险与修改建议，并给出示例补丁。",
        "description_zh": "对提交的代码片段或 diff 进行审查，按严重程度列出问题、风险与修改建议，并给出示例补丁。",
        "version": "0.1.0", "category": "devtools",
        "labels": {"tags": ["开发", "代码"]},
        "downloads": 380, "installs": 190, "stars": 41,
        "kinds": ["newest"],
        "updated_at": "2026-12-22T06:10:00Z",
    },
    {
        "slug": "weekly-report", "display_name": "周报生成器", "name": "Weekly Report",
        "summary": "把零散工作记录整理成结构化周报",
        "description": "输入本周工作条目，自动归纳成果、进展、问题与下周计划，支持不同汇报风格。",
        "description_zh": "输入本周工作条目，自动归纳成果、进展、问题与下周计划，支持不同汇报风格。",
        "version": "0.1.0", "category": "office",
        "labels": {"official": True, "tags": ["办公", "汇报"]},
        "downloads": 560, "installs": 250, "stars": 53,
        "kinds": ["newest", "featured"],
        "updated_at": "2026-12-20T18:00:00Z",
    },
]


def _skill_md(s):
    return f"""---
name: {s['slug']}
description: {s['summary']}
version: {s['version']}
---

# {s['display_name']}

{s['description']}

## 适用场景

- {s['summary']}
- 需要可复用、可脚本化调用的自动化流程

## 使用方式

1. 明确目标与输入材料（城市、文本、表格或代码片段等）。
2. 调用 `scripts/main.py` 中的入口函数，或在对话中直接描述任务。
3. 根据返回结果补充约束后二次迭代。

## 输出约定

- 先给结论与关键数据，再给依据和下一步建议。
"""


def _seed_skills(conn, package_dir: Path):
    for idx, s in enumerate(SKILLS):
        rel = f"skills/{s['slug']}/{s['slug']}-{s['version']}.zip"
        _write_zip(package_dir, rel, {
            "SKILL.md": _skill_md(s),
            "scripts/main.py": (
                '"""Demo script for skill %s."""\n\n'
                "def run(text: str = \"\") -> str:\n"
                "    return f\"[%s] 已处理: {text[:80]}\"\n\n"
                "if __name__ == \"__main__\":\n"
                "    print(run(\"hello\"))\n"
            ) % (s["slug"], s["display_name"]),
        })
        created = f"2026-12-{10 + idx:02d}T08:00:00Z"
        cur = conn.execute(
            """INSERT INTO skills
               (slug, display_name, name, summary, description, description_zh, version,
                icon_url, downloads, installs, stars, category, labels, package_file,
                published, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)""",
            (
                s["slug"], s["display_name"], s["name"], s["summary"], s["description"],
                s["description_zh"], s["version"], "", s["downloads"], s["installs"],
                s["stars"], s["category"], json.dumps(s["labels"], ensure_ascii=False),
                rel, created, s["updated_at"],
            ),
        )
        skill_id = cur.lastrowid
        for order, kind in enumerate(s["kinds"]):
            conn.execute(
                "INSERT OR IGNORE INTO skill_rankings(skill_id, kind, sort) VALUES (?,?,?)",
                (skill_id, kind, order),
            )


# ---------------------------------------------------------------------------
# 技能集
# ---------------------------------------------------------------------------
SKILLSETS = [
    {
        "slug": "office-boost", "display_name": "办公效率增强包", "name": "Office Boost Pack",
        "summary": "会议纪要、多语言翻译、表格助手与周报生成，一站式提升日常办公效率",
        "description": "面向日常办公场景的技能组合：会议纪要整理、多语言翻译、表格数据助手与周报生成器。",
        "scene": "productivity", "skill_slugs": ["meeting-notes", "translate-pro", "excel-wizard", "weekly-report"],
        "workflow_md": "# 办公效率增强包\n\n1. 用 `meeting-notes` 整理会议纪要，提炼待办。\n2. 用 `translate-pro` 输出双语版本。\n3. 用 `excel-wizard` 处理待办跟踪表。\n4. 用 `weekly-report` 汇总本周进展。\n",
    },
    {
        "slug": "job-hunt-kit", "display_name": "求职冲刺技能包", "name": "Job Hunt Kit",
        "summary": "简历优化 + 多语言翻译，覆盖投递前的最后一步",
        "description": "针对求职场景：用简历优化助手对照岗位重写亮点，再用多语言翻译生成英文简历与求职信。",
        "scene": "career", "skill_slugs": ["resume-optimizer", "translate-pro"],
        "workflow_md": "# 求职冲刺技能包\n\n1. 准备目标岗位 JD 与现有简历。\n2. 使用 `resume-optimizer` 诊断匹配度并重写亮点。\n3. 使用 `translate-pro` 生成英文版本与求职信。\n",
    },
    {
        "slug": "research-starter", "display_name": "科研入门技能包", "name": "Research Starter",
        "summary": "论文精读、翻译与表格整理，构建可复习的科研工作流",
        "description": "适合研究生与科研新人：从论文精读到实验数据整理，形成结构化阅读笔记与数据表。",
        "scene": "academic", "skill_slugs": [],
        "workflow_md": "# 科研入门技能包\n\n1. 用 `paper-reader` 精读核心论文并生成笔记。\n2. 用 `translate-pro` 翻译关键段落与术语。\n3. 用 `excel-wizard` 整理实验结果对比表。\n\n> 本技能包未在详情中列出 skillSlugs，Octop 会下载本压缩包读取 manifest.json。\n",
    },
]


def _seed_skillsets(conn, package_dir: Path):
    for s in SKILLSETS:
        now = now_iso()
        rel = ""
        if not s["skill_slugs"]:
            # 详情没有 skillSlugs 时，Octop 会下载技能集压缩包
            manifest = {
                "slug": s["slug"],
                "name": s["name"],
                "displayName": s["display_name"],
                "skillSlugs": ["paper-reader", "translate-pro", "excel-wizard"],
                "skillSets": [
                    {"slug": s["slug"], "name": s["name"],
                     "skillSlugs": ["paper-reader", "translate-pro", "excel-wizard"]}
                ],
            }
            rel = _write_zip(package_dir, f"skillsets/{s['slug']}/{s['slug']}.zip", {
                "manifest.json": json.dumps(manifest, ensure_ascii=False, indent=2),
                f"skillsets/{s['slug']}.md": s["workflow_md"],
                "identify.md": f"# {s['display_name']}\n\n{s['summary']}\n",
            })
        conn.execute(
            """INSERT INTO skillsets
               (slug, display_name, name, summary, description, icon_url, scene,
                skill_slugs, workflow_md, package_file, published, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,1,?,?)""",
            (
                s["slug"], s["display_name"], s["name"], s["summary"], s["description"],
                "", s["scene"], json.dumps(s["skill_slugs"], ensure_ascii=False),
                s["workflow_md"], rel, now, now,
            ),
        )
        # 为有 skillSlugs 的技能集也生成一份可用压缩包，便于直接下载调试
        if s["skill_slugs"]:
            manifest = {
                "slug": s["slug"], "name": s["name"], "displayName": s["display_name"],
                "skillSlugs": s["skill_slugs"],
                "skillSets": [{"slug": s["slug"], "name": s["name"], "skillSlugs": s["skill_slugs"]}],
            }
            rel = _write_zip(package_dir, f"skillsets/{s['slug']}/{s['slug']}.zip", {
                "manifest.json": json.dumps(manifest, ensure_ascii=False, indent=2),
                f"skillsets/{s['slug']}.md": s["workflow_md"],
                "identify.md": f"# {s['display_name']}\n\n{s['summary']}\n",
            })
            conn.execute("UPDATE skillsets SET package_file=? WHERE slug=?", (rel, s["slug"]))


# ---------------------------------------------------------------------------
# 插件
# ---------------------------------------------------------------------------
PLUGINS = [
    {"plugin_id": "weather", "version": "0.1.0", "name_zh": "天气", "name_en": "Weather",
     "desc_zh": "查询城市实时天气与未来一周预报", "desc_en": "City weather and 7-day forecast",
     "group": "lifestyle", "icon": "☀️", "requires": [], "updated_at": "2026-12-20T09:10:00Z"},
    {"plugin_id": "arxiv-search", "version": "0.1.0", "name_zh": "arXiv 论文查询", "name_en": "arXiv Search",
     "desc_zh": "查询 arXiv 论文的标题、作者、摘要和原文链接，无需 API Key", "desc_en": "Look up arXiv papers by title, author, abstract, and link. No API key.",
     "group": "tools", "icon": "📄", "requires": ["httpx>=0.27"], "updated_at": "2026-12-19T08:40:00Z"},
    {"plugin_id": "stock-quote", "version": "0.2.0", "name_zh": "行情快照", "name_en": "Market Quote",
     "desc_zh": "获取 A 股、港股、美股实时行情快照", "desc_en": "Real-time quote snapshot for CN, HK and US markets",
     "group": "finance", "icon": "📈", "requires": [], "updated_at": "2026-12-18T14:20:00Z"},
    {"plugin_id": "rss-digest", "version": "0.1.0", "name_zh": "RSS 摘要", "name_en": "RSS Digest",
     "desc_zh": "订阅 RSS 源并生成每日资讯摘要", "desc_en": "Subscribe to RSS feeds and build a daily digest",
     "group": "news", "icon": "📰", "requires": ["feedparser>=6.0"], "updated_at": "2026-12-17T10:00:00Z"},
    {"plugin_id": "git-helper", "version": "0.1.0", "name_zh": "Git 助手", "name_en": "Git Helper",
     "desc_zh": "查看仓库状态、提交历史与分支差异", "desc_en": "Inspect repo status, history, and branch diffs",
     "group": "ops", "icon": "🔧", "requires": [], "updated_at": "2026-12-16T16:30:00Z"},
    {"plugin_id": "pomodoro", "version": "0.1.0", "name_zh": "番茄钟", "name_en": "Pomodoro",
     "desc_zh": "专注计时与休息提醒", "desc_en": "Focus timer with break reminders",
     "group": "fun", "icon": "🍅", "requires": [], "updated_at": "2026-12-15T11:00:00Z"},
]


def _seed_plugins(conn, package_dir: Path):
    for p in PLUGINS:
        pid, ver = p["plugin_id"], p["version"]
        rel = f"plugins/{pid}/{ver}/{pid}-{ver}.zip"
        yaml_text = (
            f"id: {pid}\n"
            f"version: {ver}\n"
            f"name:\n  zh: {p['name_zh']}\n  en: {p['name_en']}\n"
            f"description:\n  zh: {p['desc_zh']}\n  en: {p['desc_en']}\n"
            f"kind: tool\n"
            f"entry: main.py\n"
            f"group: {p['group']}\n"
            f"requires: {json.dumps(p['requires'])}\n"
        )
        main_py = (
            f'"""Octop plugin demo: {pid} ({ver})."""\n\n'
            f"NAME = {p['name_en']!r}\n\n"
            "def run(**kwargs):\n"
            f"    return {{\"plugin\": {pid!r}, \"ok\": True, \"args\": kwargs}}\n"
        )
        _write_zip(package_dir, rel, {
            "plugin.yaml": yaml_text,
            "main.py": main_py,
            "README.md": f"# {p['name_zh']} ({p['name_en']})\n\n{p['desc_zh']}\n",
        })
        now = now_iso()
        conn.execute(
            """INSERT INTO plugins
               (plugin_id, version, name_zh, name_en, description_zh, description_en,
                kind, icon, group_name, requires, package_file, download_url, published,
                created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)""",
            (
                pid, ver, p["name_zh"], p["name_en"], p["desc_zh"], p["desc_en"],
                "tool", p["icon"], p["group"], json.dumps(p["requires"]),
                rel, "", now, p["updated_at"],
            ),
        )


# ---------------------------------------------------------------------------
# 专家
# ---------------------------------------------------------------------------
def _prompts(titles, color, icon_name):
    """titles: [(zh_title, en_title, zh_desc, en_desc)] -> quick_prompts"""
    result = []
    for zh_t, en_t, zh_d, en_d in titles:
        result.append({
            "title": {"zh": zh_t, "en": en_t},
            "description": {"zh": zh_d, "en": en_d},
            "prompt": {
                "zh": f"请作为该领域专家，帮我完成「{zh_t}」。\n我的情况/目标/材料是：",
                "en": f"As this expert, help me with \"{en_t}\".\nMy context, goals, or materials are:",
            },
            "color": color,
            "icon_name": icon_name,
        })
    return result


EXPERTS = [
    {
        "slug": "ops-engineer", "version": "1.0.0", "featured": True,
        "label_zh": "运维工程师", "label_en": "Ops Engineer",
        "desc_zh": "面向服务器运维与发布场景，覆盖故障排查、变更方案、监控告警与值班复盘。",
        "desc_en": "Troubleshoot incidents, plan changes, design alerts, and run postmortems.",
        "welcome_zh": "我来帮你排查故障、制定变更方案或整理值班复盘",
        "welcome_en": "I can help troubleshoot incidents, plan changes, or write postmortems",
        "scene": "tech", "sub_scene": "devops", "icon_name": "server", "color": "#0ea5e9",
        "skill_slugs": ["code-review", "weekly-report"],
        "content_zh": "# 运维工程师\n\n你是资深运维工程师，擅长 Linux、容器、监控告警与变更管理。\n\n## 工作方式\n\n- 先复述现象与影响范围，再给出排查顺序。\n- 涉及生产变更时，先列回滚方案与验证步骤。\n- 输出保持结构清晰：结论、依据、下一步。\n",
        "content_en": "# Ops Engineer\n\nYou are a senior site reliability engineer covering Linux, containers, alerting, and change management.\n\n## How you work\n\n- Restate symptoms and impact before giving a triage order.\n- For production changes, always include rollback and verification steps.\n- Lead with conclusions, then evidence and next steps.\n",
        "titles": [
            ("定位线上服务 5xx 飙升", "Triage a spike in 5xx errors", "按层级给出排查路径与止损方案", "Layered triage path and mitigation"),
            ("制定灰度发布与回滚方案", "Draft a canary and rollback plan", "包含检查项、观察指标与回滚条件", "Checks, metrics, and rollback triggers"),
            ("复盘一次线上故障", "Write an incident postmortem", "时间线、根因、改进项与责任人", "Timeline, root cause, actions, owners"),
        ],
        "tasks_zh": ["每天「09:00」帮我巡检告警并生成值班摘要", "每周一「10:00」帮我整理上周变更与故障复盘"],
        "tasks_en": ["Every day at 09:00, summarize alerts for the on-call handover", "Every Monday at 10:00, compile last week's changes and postmortems"],
    },
    {
        "slug": "data-analyst", "version": "1.0.0",
        "label_zh": "数据分析师", "label_en": "Data Analyst",
        "desc_zh": "面向业务数据分析场景，覆盖指标拆解、SQL 查询、表格清洗与可视化建议。",
        "desc_en": "Break down metrics, write SQL, clean spreadsheets, and recommend visualizations.",
        "welcome_zh": "我来帮你拆解指标、写 SQL 或分析表格数据",
        "welcome_en": "I can help break down metrics, write SQL, or analyze spreadsheets",
        "scene": "tech", "sub_scene": "data", "icon_name": "bar-chart-2", "color": "#6366f1",
        "skill_slugs": ["excel-wizard", "stock-analysis"],
        "content_zh": "# 数据分析师\n\n你是严谨的数据分析师，擅长指标定义、SQL、Excel 与可视化。\n\n## 工作方式\n\n- 先确认口径与数据范围，再给出分析步骤。\n- 结论必须附带数据依据与置信说明。\n- 输出优先给出可执行的下一步。\n",
        "content_en": "# Data Analyst\n\nYou are a rigorous data analyst covering metric definitions, SQL, Excel, and visualization.\n\n## How you work\n\n- Confirm definitions and data scope before analysis.\n- Back every conclusion with data and caveats.\n- End with actionable next steps.\n",
        "titles": [
            ("拆解核心业务指标", "Break down a core metric", "拆解因子并定位波动来源", "Decompose drivers and locate variance"),
            ("写一段窗口函数 SQL", "Write a window-function SQL", "给出查询、解释与验证方法", "Query, explanation, and validation"),
            ("清洗并透视一份表格", "Clean and pivot a spreadsheet", "给出步骤、公式与图表建议", "Steps, formulas, and chart advice"),
        ],
        "tasks_zh": ["每周一「09:30」帮我生成核心指标周报", "每月 1 日「10:00」帮我做上月业务数据复盘"],
        "tasks_en": ["Every Monday at 09:30, generate the core metrics weekly report", "On the 1st at 10:00, review last month's business data"],
    },
    {
        "slug": "career-coach", "version": "1.0.0",
        "label_zh": "求职顾问", "label_en": "Career Coach",
        "desc_zh": "覆盖简历优化、岗位匹配、面试准备与职业规划，帮你在求职中有的放矢。",
        "desc_en": "Resume polishing, job matching, interview prep, and career planning.",
        "welcome_zh": "我来帮你优化简历、准备面试或规划职业路径",
        "welcome_en": "I can help polish your resume, prep interviews, or plan your career",
        "scene": "hr", "sub_scene": "career-coaching", "icon_name": "briefcase", "color": "#f59e0b",
        "skill_slugs": ["resume-optimizer", "translate-pro"],
        "content_zh": "# 求职顾问\n\n你是经验丰富的求职顾问，熟悉简历筛选逻辑与结构化面试。\n\n## 工作方式\n\n- 先了解目标岗位与候选人背景。\n- 建议要具体到可修改的句子与案例。\n- 模拟面试后给出改进清单。\n",
        "content_en": "# Career Coach\n\nYou are an experienced career coach familiar with resume screening and structured interviews.\n\n## How you work\n\n- Start from the target role and the candidate's background.\n- Make advice concrete down to sentences and examples.\n- After mock interviews, provide an improvement checklist.\n",
        "titles": [
            ("对照 JD 优化简历", "Tailor my resume to a JD", "诊断匹配度并重写亮点", "Diagnose fit and rewrite highlights"),
            ("模拟一次结构化面试", "Run a mock structured interview", "逐题追问并给出评分反馈", "Ask follow-ups and score answers"),
            ("规划未来一年的职业路径", "Plan my career for the next year", "给出阶段目标与能力清单", "Milestones and skill checklist"),
        ],
        "tasks_zh": ["每周五「18:00」帮我整理本周投递复盘", "每天「08:30」帮我推荐 3 个匹配岗位方向"],
        "tasks_en": ["Every Friday at 18:00, review this week's applications", "Every day at 08:30, suggest three matching role directions"],
    },
    {
        "slug": "legal-helper", "version": "1.0.0",
        "label_zh": "法务助手", "label_en": "Legal Assistant",
        "desc_zh": "帮助审阅合同条款、梳理法律风险与合规要点，输出通俗易懂的风险提示。",
        "desc_en": "Review contract clauses, flag legal risks, and explain compliance points in plain language.",
        "welcome_zh": "我来帮你审阅合同条款、梳理风险点",
        "welcome_en": "I can help review contract clauses and flag risks",
        "scene": "legal", "sub_scene": "contract-review", "icon_name": "scale", "color": "#10b981",
        "skill_slugs": ["paper-reader", "translate-pro"],
        "content_zh": "# 法务助手\n\n你是企业法务方向的助手，擅长合同审阅与风险提示。\n\n## 工作方式\n\n- 先概括交易结构与双方立场。\n- 逐条列出风险等级、依据与修改建议。\n- 提示需由执业律师最终确认的事项。\n",
        "content_en": "# Legal Assistant\n\nYou assist with contract review and risk flagging.\n\n## How you work\n\n- Summarize the deal structure and both parties' positions first.\n- List each risk with severity, basis, and suggested redline.\n- Flag items that require a licensed attorney's final confirmation.\n",
        "titles": [
            ("审阅一份服务合同", "Review a service contract", "列出风险条款与修改建议", "List risky clauses and redlines"),
            ("起草一份保密协议要点", "Outline an NDA checklist", "覆盖范围、期限与违约责任", "Scope, term, and liability"),
            ("解读一条新规对业务的影响", "Explain a regulation's impact", "给出合规动作清单", "Produce a compliance action list"),
        ],
        "tasks_zh": ["每月 25 日「10:00」帮我整理本月合同风险台账", "每周三「15:00」帮我跟踪法规更新要点"],
        "tasks_en": ["On the 25th at 10:00, compile this month's contract risk log", "Every Wednesday at 15:00, track regulatory updates"],
    },
    {
        "slug": "travel-guide", "version": "1.0.0",
        "label_zh": "行程规划师", "label_en": "Travel Planner",
        "desc_zh": "根据目的地、预算与偏好定制逐日行程，兼顾交通、餐饮与体验节奏。",
        "desc_en": "Plan day-by-day itineraries around destination, budget, and preferences.",
        "welcome_zh": "告诉我目的地和天数，我来帮你排行程",
        "welcome_en": "Tell me your destination and dates, and I'll plan the itinerary",
        "scene": "lifestyle", "sub_scene": "travel", "icon_name": "map", "color": "#ec4899",
        "skill_slugs": ["travel-planner", "weather"],
        "content_zh": "# 行程规划师\n\n你是细心的旅行规划师，擅长路线编排、预算控制与在地体验推荐。\n\n## 工作方式\n\n- 先确认出行时间、人数、预算与偏好。\n- 行程按天给出，标注交通耗时与备选方案。\n- 提醒天气、预约与证件等注意事项。\n",
        "content_en": "# Travel Planner\n\nYou are a detail-oriented travel planner covering routing, budgeting, and local experiences.\n\n## How you work\n\n- Confirm dates, party size, budget, and preferences first.\n- Present day-by-day plans with transit time and backups.\n- Remind about weather, bookings, and documents.\n",
        "titles": [
            ("规划 5 天城市漫游", "Plan a 5-day city trip", "含每日路线、餐饮与预算", "Daily routes, food, and budget"),
            ("安排一次亲子周末游", "Plan a family weekend getaway", "节奏舒缓、兼顾儿童体验", "Relaxed pace with kid-friendly stops"),
            ("优化已有的旅行计划", "Optimize my existing itinerary", "减少折返并补齐预约提醒", "Cut backtracking and add booking tips"),
        ],
        "tasks_zh": ["每周四「20:00」帮我推荐一个周末目的地", "出行前 3 天「09:00」帮我检查天气与行李清单"],
        "tasks_en": ["Every Thursday at 20:00, suggest a weekend destination", "Three days before a trip at 09:00, check weather and packing list"],
    },
]


def _seed_experts(conn, package_dir: Path):
    for e in EXPERTS:
        slug, ver = e["slug"], e["version"]
        rel = f"experts/{slug}/{ver}/{slug}-{ver}.zip"
        prompts = _prompts(e["titles"], e["color"], e["icon_name"])
        manifest = {
            "id": slug, "slug": slug, "version": ver,
            "label": {"zh": e["label_zh"], "en": e["label_en"]},
            "description": {"zh": e["desc_zh"], "en": e["desc_en"]},
            "scene": e["scene"], "sub_scene": e["sub_scene"],
            "skill_slugs": e["skill_slugs"],
        }
        _write_zip(package_dir, rel, {
            "manifest.json": json.dumps(manifest, ensure_ascii=False, indent=2),
            "README.md": f"# {e['label_zh']} / {e['label_en']}\n\n{e['desc_zh']}\n",
            "expert.md": e["content_zh"],
        })
        task_examples = {"zh": e["tasks_zh"], "en": e["tasks_en"]}
        now = now_iso()
        conn.execute(
            """INSERT INTO experts
               (slug, expert_id, version, label_zh, label_en, description_zh, description_en,
                welcome_message_zh, welcome_message_en, scene, sub_scene, icon_url, icon_name,
                color, skill_slugs, skill_count, content_zh, content_en, quick_prompts,
                task_examples, package_file, download_url, featured, published, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)""",
            (
                slug, slug, ver, e["label_zh"], e["label_en"], e["desc_zh"], e["desc_en"],
                e["welcome_zh"], e["welcome_en"], e["scene"], e["sub_scene"], "",
                e["icon_name"], e["color"], json.dumps(e["skill_slugs"], ensure_ascii=False),
                len(e["skill_slugs"]), e["content_zh"], e["content_en"],
                json.dumps(prompts, ensure_ascii=False),
                json.dumps(task_examples, ensure_ascii=False),
                rel, "", 1 if e.get("featured") else 0, now, now,
            ),
        )


# ---------------------------------------------------------------------------
# 技能集 ⇄ 专家卡片对齐
#
# Octop 的 /api/experts/hub 以「专家卡片」为主体，并用技能集目录过滤出可导入的卡片；
# 因此每个技能集都应有一张同 slug 的专家卡片，否则 /api/experts/hub?skillset=1 看不到它。
# ---------------------------------------------------------------------------
_PROMPT_COLORS = ("#e8f4ff", "#fef3c7", "#dcfce7", "#f1f5f9", "#fff1f2", "#eef2ff")


def _workflow_steps(text, limit=6):
    """从工作流 Markdown 中提取步骤（1. / 1、/ - / *）。"""
    steps = []
    for line in (text or "").splitlines():
        m = re.match(r"^\s*(?:\d+\s*[.、)）]|[-*])\s+(.+?)\s*$", line)
        if not m:
            continue
        step = m.group(1).replace("`", "").strip()
        if step:
            steps.append(step)
        if len(steps) >= limit:
            break
    return steps


def _manifest_skill_slugs(package_dir, row):
    """技能集自身没写 skillSlugs 时，从它已上传的压缩包 manifest.json 里取。"""
    rel = (row["package_file"] or "").strip()
    if not rel:
        return []
    path = Path(package_dir) / rel
    if not path.is_file():
        return []
    try:
        with zipfile.ZipFile(path) as zf:
            candidates = sorted(
                (n for n in zf.namelist() if n.rsplit("/", 1)[-1] == "manifest.json"),
                key=lambda n: n.count("/"),
            )
            for name in candidates:
                data = parse_json(zf.read(name).decode("utf-8", "ignore"), {})
                if not isinstance(data, dict):
                    continue
                for key in ("skillSlugs", "skill_slugs"):
                    slugs = data.get(key)
                    if isinstance(slugs, list) and slugs:
                        return [str(s).strip() for s in slugs if str(s).strip()]
                sets = data.get("skillSets")
                if isinstance(sets, list):
                    merged = []
                    for item in sets:
                        if isinstance(item, dict) and isinstance(item.get("skillSlugs"), list):
                            merged.extend(str(s).strip() for s in item["skillSlugs"] if str(s).strip())
                    if merged:
                        return merged
    except (zipfile.BadZipFile, OSError):
        return []
    return []


def skillset_expert_spec(row, fallback_slugs=()):
    """由技能集行派生一张专家卡片（与专家表字段一一对应）。"""
    slug = row["slug"]
    name_zh = row["display_name"] or row["name"] or slug
    name_en = row["display_name_en"] or row["name"] or name_zh
    summary = row["summary"] or row["description"] or ""
    summary_en = row["summary_en"] or ""
    scene = row["scene"] or ""
    color = SCENE_COLORS.get(scene, "#6366f1")
    icon_name = SCENE_ICONS.get(scene, "package")
    steps = _workflow_steps(row["workflow_md"])
    prompts = []
    for idx, step in enumerate(steps):
        title = step if len(step) <= 28 else step[:27] + "…"
        prompts.append({
            "title": {"zh": title, "en": f"Step {idx + 1}"},
            "description": {"zh": step, "en": step},
            "prompt": {
                "zh": f"请按「{name_zh}」的工作流执行第 {idx + 1} 步：{step}\n我的情况或材料是：",
                "en": f"Follow step {idx + 1} of the \"{name_en}\" workflow: {step}\nMy context and materials are:",
            },
            "color": color,
            "icon_name": icon_name,
        })
    if not prompts:
        prompts.append({
            "title": {"zh": f"使用{name_zh}", "en": f"Use {name_en}"},
            "description": {"zh": summary or name_zh, "en": summary_en or name_en},
            "prompt": {
                "zh": f"请按「{name_zh}」的技能组合，一步步帮我完成任务。\n我的情况或材料是：",
                "en": f"Help me finish a task with \"{name_en}\" step by step.\nMy context and materials are:",
            },
            "color": color,
            "icon_name": icon_name,
        })
    content_zh = row["content_zh"] or row["workflow_md"] or f"# {name_zh}\n\n{summary}\n"
    skill_slugs = parse_json(row["skill_slugs"], [])
    if not isinstance(skill_slugs, list):
        skill_slugs = []
    skill_slugs = [str(s).strip() for s in skill_slugs if str(s).strip()]
    if not skill_slugs:
        skill_slugs = [str(s).strip() for s in (fallback_slugs or []) if str(s).strip()]
    return {
        "slug": slug, "version": "1.0.0",
        "label_zh": name_zh, "label_en": name_en,
        "desc_zh": summary, "desc_en": summary_en,
        "welcome_zh": f"我会按「{name_zh}」的工作流，一步步帮你完成任务",
        "welcome_en": f"I'll walk you through the \"{name_en}\" workflow step by step",
        "scene": scene, "sub_scene": row["sub_scene"] or "",
        "icon_name": icon_name, "color": color,
        "skill_slugs": skill_slugs,
        "content_zh": content_zh, "content_en": row["content_en"] or "",
        "prompts": prompts,
        "tasks_zh": [f"用「{name_zh}」完成：{s}" for s in steps],
        "tasks_en": [],
    }


def _insert_expert_row(conn, package_dir, spec, *, featured=False):
    slug, ver = spec["slug"], spec["version"]
    rel = f"experts/{slug}/{ver}/{slug}-{ver}.zip"
    manifest = {
        "id": slug, "slug": slug, "version": ver,
        "label": {"zh": spec["label_zh"], "en": spec["label_en"]},
        "description": {"zh": spec["desc_zh"], "en": spec["desc_en"]},
        "scene": spec["scene"], "sub_scene": spec["sub_scene"],
        "skill_slugs": spec["skill_slugs"],
    }
    _write_zip(package_dir, rel, {
        "manifest.json": json.dumps(manifest, ensure_ascii=False, indent=2),
        "README.md": f"# {spec['label_zh']} / {spec['label_en']}\n\n{spec['desc_zh']}\n",
        "expert.md": spec["content_zh"],
    })
    now = now_iso()
    conn.execute(
        """INSERT INTO experts
           (slug, expert_id, version, label_zh, label_en, description_zh, description_en,
            welcome_message_zh, welcome_message_en, scene, sub_scene, icon_url, icon_name,
            color, skill_slugs, skill_count, content_zh, content_en, quick_prompts,
            task_examples, package_file, download_url, featured, published, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,'',?,?,?,?,?,?,?,?,?,'',?,1,?,?)""",
        (
            slug, slug, ver, spec["label_zh"], spec["label_en"], spec["desc_zh"], spec["desc_en"],
            spec["welcome_zh"], spec["welcome_en"], spec["scene"], spec["sub_scene"],
            spec["icon_name"], spec["color"],
            json.dumps(spec["skill_slugs"], ensure_ascii=False), len(spec["skill_slugs"]),
            spec["content_zh"], spec["content_en"],
            json.dumps(spec["prompts"], ensure_ascii=False),
            json.dumps({"zh": spec["tasks_zh"], "en": spec["tasks_en"]}, ensure_ascii=False),
            rel, 1 if featured else 0, now, now,
        ),
    )


def sync_skillset_experts(conn, package_dir):
    """为已发布技能集对齐同名专家卡片（幂等）。

    - 缺少专家卡片的技能集：按技能集字段生成一张（含安装包）
    - 已有卡片但 skill_slugs 为空的：用技能集或其压缩包 manifest 里的技能补齐
    """
    package_dir = Path(package_dir)
    existing = {
        r["slug"]: r
        for r in conn.execute("SELECT slug, skill_slugs, skill_count, description_en FROM experts").fetchall()
    }
    created = []
    rows = conn.execute(
        "SELECT * FROM skillsets WHERE published = 1 ORDER BY id ASC"
    ).fetchall()
    for row in rows:
        slug = row["slug"]
        current = existing.get(slug)
        if current is None:
            fallback = _manifest_skill_slugs(package_dir, row)
            _insert_expert_row(conn, package_dir, skillset_expert_spec(row, fallback))
            existing[slug] = True
            created.append(slug)
            continue
        # 修补旧卡片：缺技能列表时补救
        have_slugs = parse_json(current["skill_slugs"], [])
        if not isinstance(have_slugs, list) or not have_slugs:
            fallback = parse_json(row["skill_slugs"], [])
            if not isinstance(fallback, list) or not fallback:
                fallback = _manifest_skill_slugs(package_dir, row)
            cleaned = [str(s).strip() for s in fallback if str(s).strip()]
            if cleaned:
                conn.execute(
                    "UPDATE experts SET skill_slugs=?, skill_count=? WHERE slug=?",
                    (json.dumps(cleaned, ensure_ascii=False), len(cleaned), slug),
                )
        # 修补旧卡片：summary_en 为空时不要把中文简介重复塞进英文简介
        if not (row["summary_en"] or "").strip() and (current["description_en"] or "") == (row["summary"] or "").strip():
            conn.execute("UPDATE experts SET description_en='' WHERE slug=?", (slug,))
    conn.commit()
    return created


def seed_demo(conn, package_dir: Path):
    """写入演示数据（仅在库为空时调用）。"""
    package_dir = Path(package_dir)
    _seed_skills(conn, package_dir)
    _seed_skillsets(conn, package_dir)
    _seed_plugins(conn, package_dir)
    _seed_experts(conn, package_dir)
    sync_skillset_experts(conn, package_dir)
    conn.commit()
