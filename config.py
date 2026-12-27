"""全局配置：路径、端口、限制常量。均可通过环境变量覆盖。"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("MARKET_DATA_DIR", str(BASE_DIR / "data")))
PACKAGE_DIR = DATA_DIR / "packages"
DB_PATH = DATA_DIR / "market.db"

# 服务监听
HOST = os.environ.get("MARKET_HOST", "0.0.0.0")
PORT = int(os.environ.get("MARKET_PORT", "9000"))

# 管理员初始密码（仅首次初始化数据库时生效，之后可在后台修改）
DEFAULT_ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

# 系统名称初始值（可在后台「系统设置」随时修改，最长 60 字符）
DEFAULT_SYSTEM_NAME = os.environ.get("MARKET_SYSTEM_NAME", "Octop 私有市场")
MAX_SYSTEM_NAME_LENGTH = 60

# 门面页 hero 可定制项（后台「系统设置」维护，复用 settings 表）
DEFAULT_HERO_ICON = "🐙"
DEFAULT_HERO_BRAND = "Octop AI Market"
DEFAULT_HERO_TITLE = ""      # 留空时跟随 system_name
DEFAULT_HERO_SUBTITLE = "内网AI技能专家市场服务：提供SKILL技能、插件、AI专家下载。"
MAX_HERO_FIELD_LENGTH = 200

# 门面页底部文案（后台「门面定制」维护；留空使用默认：{system_name} · 固定后缀）
DEFAULT_FOOTER_SUFFIX = "Flask + SQLite · 仅供内网部署使用 · 点击任意条目标题查看详情"
DEFAULT_FOOTER_TEXT = "{system_name} · " + DEFAULT_FOOTER_SUFFIX
MAX_FOOTER_TEXT_LENGTH = 300

# 可选：固定会话密钥；留空时自动生成并持久化到 data/secret.key
SECRET_KEY = os.environ.get("SECRET_KEY", "")

# 大小限制（与 Octop 约定保持一致）
MAX_SKILL_ZIP_BYTES = 32 * 1024 * 1024          # 技能包 <= 32 MiB
MAX_OTHER_ZIP_BYTES = 32 * 1024 * 1024          # 插件/专家/技能集包 <= 32 MiB
MAX_REQUEST_BYTES = 40 * 1024 * 1024            # 单次请求上限
MAX_ZIP_ENTRIES = 2000                          # 解压后条目数上限
MAX_ZIP_UNCOMPRESSED = 64 * 1024 * 1024         # 解压后总体积上限 64 MiB
MAX_CATALOG_BYTES = 1024 * 1024                 # 目录响应 <= 1 MiB

# 统一分类默认值：技能 category / 插件 group / 专家与技能集 scene 共用同一套分类
# 实际生效的分类保存在 settings 表的 categories（JSON 数组），可在后台「分类管理」增删改
CATEGORIES = ("研发设计", "制造生产", "经营分析", "行政综合", "工具")
DEFAULT_CATEGORY = "工具"
MAX_CATEGORIES = 30
MAX_CATEGORY_NAME_LENGTH = 20
PLUGIN_GROUPS = CATEGORIES
EXPERT_SCENES = CATEGORIES

# 旧英文分类 → 统一分类（仅用于已有数据一次性归一化，不改表结构）
LEGACY_CATEGORY_MAP = {
    "tech": "研发设计", "design": "研发设计", "academic": "研发设计",
    "education": "研发设计", "mysticism": "研发设计", "content-creation": "研发设计",
    "ops": "制造生产", "games": "制造生产", "fun": "制造生产",
    "finance": "经营分析", "ecommerce": "经营分析", "marketing": "经营分析",
    "hr": "经营分析", "news": "经营分析",
    "lifestyle": "行政综合", "media": "行政综合", "legal": "行政综合",
    "healthcare": "行政综合", "productivity": "行政综合",
    "tools": "工具", "tool": "工具",
}


def normalize_category(value, categories=None):
    """把任意分类值归一到当前生效的分类列表之一。

    categories 为空时退回默认五类；未知值优先按旧英文分类映射，仍无法匹配时
    落到默认分类「工具」（若已被重命名则落到当前第一个分类）。
    """
    cats = [str(c).strip() for c in (categories or ()) if str(c).strip()] or list(CATEGORIES)
    v = str(value or "").strip()
    if v in cats:
        return v
    mapped = LEGACY_CATEGORY_MAP.get(v.lower())
    if mapped in cats:
        return mapped
    if DEFAULT_CATEGORY in cats:
        return DEFAULT_CATEGORY
    return cats[0]


# 后台写死的技能所属榜单（前端隐藏填写项，后端固定写入这四项）
RANKING_KINDS = ("hot", "featured", "newest", "recommended")

# Octop 客户端会并发请求六个榜单；trending / paid 由服务自动兜底，不开放后台配置
SHOWCASE_KINDS = ("hot", "featured", "newest", "recommended", "trending", "paid")

# 技能集卡片（/api/experts/hub）按分类取配色与默认图标名
SCENE_COLORS = {
    "研发设计": "#6366f1", "制造生产": "#f59e0b", "经营分析": "#10b981",
    "行政综合": "#0ea5e9", "工具": "#8b5cf6",
}
SCENE_ICONS = {
    "研发设计": "pen-tool", "制造生产": "factory", "经营分析": "trending-up",
    "行政综合": "briefcase", "工具": "wrench",
}
