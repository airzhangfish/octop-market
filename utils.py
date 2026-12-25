"""通用工具：时间、Localized、JSON、ZIP 校验与解析。"""
import hashlib
import html
import io
import json
import re
import zipfile
from datetime import datetime, timezone

from config import MAX_ZIP_ENTRIES, MAX_ZIP_UNCOMPRESSED

SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")


def now_iso():
    """UTC ISO-8601，统一写法 2026-12-22T08:00:00Z（Octop 按字符串排序）。"""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_slug(value):
    return bool(value) and bool(SLUG_RE.match(value))


def localized(zh, en):
    """Octop 的 Localized 字段：中英文不同时输出 {zh,en}，相同/单语时输出字符串。"""
    zh = (zh or "").strip() if isinstance(zh, str) else (zh or "")
    en = (en or "").strip() if isinstance(en, str) else (en or "")
    if zh and en and zh != en:
        return {"zh": zh, "en": en}
    return zh or en or ""


def loc_parts(value):
    """把 Localized（字符串或 {zh,en}）拆成 (zh, en)。"""
    if isinstance(value, dict):
        zh = value.get("zh") or ""
        en = value.get("en") or ""
        return (zh if isinstance(zh, str) else str(zh)), (en if isinstance(en, str) else str(en))
    if isinstance(value, str):
        return value, ""
    return "", ""


def parse_json(text, default):
    if isinstance(text, (dict, list)):
        return text
    if text is None or text == "":
        return default
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return default


def to_list(value):
    """接受 list 或逗号/换行分隔字符串，返回去空白后的字符串列表。"""
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    if isinstance(value, str):
        parts = re.split(r"[,，\n]", value)
        return [p.strip() for p in parts if p.strip()]
    return []


def to_bool(value, default=True):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def to_int(value, default=0):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def is_http_url(value):
    return bool(re.match(r"^https?://[^\s/]+", value or "", re.I))


def normalize_zip_name(name):
    n = name.replace("\\", "/")
    while n.startswith("./"):
        n = n[2:]
    return n


def inspect_zip_bytes(data, max_bytes=None):
    """校验 ZIP 安全性（加密、绝对路径、..、符号链接、条目数、解压体积）。
    返回 (ok, error_message, names)。
    """
    if max_bytes is not None and len(data) > max_bytes:
        return False, f"压缩包超过 {max_bytes // (1024 * 1024)} MiB 限制", []
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except Exception:
        return False, "不是有效的 ZIP 压缩包", []
    try:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            return False, f"压缩包条目超过 {MAX_ZIP_ENTRIES} 个", []
        names = []
        total = 0
        for info in infos:
            raw = info.filename
            norm = normalize_zip_name(raw)
            if info.flag_bits & 0x1:
                return False, f"压缩包包含加密条目：{raw}", []
            if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm) or ".." in norm.split("/"):
                return False, f"压缩包包含非法路径：{raw}", []
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                return False, f"压缩包包含符号链接：{raw}", []
            total += info.file_size
            names.append(norm)
        if total > MAX_ZIP_UNCOMPRESSED:
            return False, "解压后总体积超过 64 MiB", []
        if not names:
            return False, "压缩包为空", []
        return True, "", names
    finally:
        zf.close()


def _file_entries(names):
    return [n for n in names if n and not n.endswith("/")]


def zip_root_file(names, filename):
    """文件是否位于压缩包根目录，或位于唯一的顶层目录内（Octop 会剥离这一层）。"""
    files = _file_entries(names)
    target = filename.lower()
    if any(n.lower() == target for n in files):
        return True
    tops = {n.split("/", 1)[0] for n in files if "/" in n}
    direct_children = {n for n in files if "/" in n and n.count("/") == 1}
    if len(tops) != 1:
        return False
    top = next(iter(tops))
    # 所有文件都在同一顶层目录下
    if any("/" not in n for n in files):
        return False
    return any(n.lower() == f"{top.lower()}/{target}" for n in direct_children)


def read_zip_text(data, filename):
    """读取根目录或唯一顶层目录下的文本文件内容，找不到返回 ''。"""
    zf = zipfile.ZipFile(io.BytesIO(data))
    try:
        files = [normalize_zip_name(i.filename) for i in zf.infolist()
                 if not i.filename.endswith("/") and not (i.flag_bits & 0x1)]
        target = filename.lower()
        candidate = None
        for n in files:
            if n.lower() == target:
                candidate = n
                break
        if candidate is None:
            tops = {n.split("/", 1)[0] for n in files if "/" in n}
            if len(tops) == 1:
                top = next(iter(tops))
                for n in files:
                    if n.lower() == f"{top.lower()}/{target}":
                        candidate = n
                        break
        if candidate is None:
            return ""
        # 需要找到原始 ZipInfo 名称
        for info in zf.infolist():
            if normalize_zip_name(info.filename) == candidate:
                return zf.read(info).decode("utf-8", errors="replace")
        return ""
    finally:
        zf.close()


def parse_simple_yaml(text):
    """极简解析 plugin.yaml 的顶层标量字段（id / version 等）。"""
    result = {}
    for line in (text or "").splitlines():
        if not line or line.startswith((" ", "\t", "#", "-")):
            continue
        m = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", line)
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if val and not val.startswith(("{", "[", "|", ">")):
            result[key] = val
    return result


def build_zip_bytes(files):
    """files: {arcname: str|bytes} -> ZIP 字节。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            if isinstance(content, str):
                content = content.encode("utf-8")
            zf.writestr(name, content)
    return buf.getvalue()


def avatar_svg(text, hue=None):
    """生成本地可加载的字母头像 SVG，避免图标指向公网。"""
    label = (text or "?").strip()
    letter = html.escape((label[0] if label else "?").upper())
    if hue is None:
        digest = hashlib.md5(label.encode("utf-8")).hexdigest()
        hue = int(digest[:4], 16) % 360
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">'
        f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0" stop-color="hsl({hue},72%,58%)"/>'
        f'<stop offset="1" stop-color="hsl({(hue + 38) % 360},72%,44%)"/>'
        '</linearGradient></defs>'
        '<rect width="128" height="128" rx="30" fill="url(#g)"/>'
        f'<text x="64" y="82" font-family="Segoe UI,Arial,sans-serif" font-size="62" font-weight="700" '
        f'fill="#ffffff" text-anchor="middle">{letter}</text>'
        '</svg>'
    )
