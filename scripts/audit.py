#!/usr/bin/env python3
"""仓库完整性审计：数据源、文件、语法、去广告、目录同步一次查完。

供 `python run.py --check`、CI 与单元测试调用；返回问题列表，空列表代表全部通过。
"""
from __future__ import annotations

import json
import py_compile
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

BANNED_SNIPPETS = ("hm.baidu.com", "weidian.com", "pan.quark.cn", "mp.weixin.qq.com", "hide_buttom")

REQUIRED_WEB = ("id", "title", "desc", "url", "tag", "tags")
REQUIRED_PY = ("id", "title", "desc", "rel", "cmd", "tag", "tags")
MAX_TAGS = 6

# 第 5 轮：每件作品必须有原创的四个内容字段（弹窗与学习路径的数据源）
CONTENT_MIN = {"intro": 50, "principle": 80, "howto": 30}
LEARN_MIN, LEARN_MAX = 2, 5
# 外部链接只做格式校验（预览环境无外网，不去请求）；本地相对链接必须指向真实文件
EXTERNAL_PREFIXES = ("http://", "https://", "mailto:", "tel:", "javascript:", "data:", "about:")
SKIP_PREFIXES = ("#",) + EXTERNAL_PREFIXES


def _check_content(item: dict, label: str) -> list[str]:
    """intro / principle / howto 为非空中文长文本，learn 为 2–5 条非空字符串。"""
    problems: list[str] = []
    for key, minimum in CONTENT_MIN.items():
        value = item.get(key)
        if not isinstance(value, str) or not value.strip():
            problems.append(f"{label} 缺少内容字段 `{key}`（介绍 / 技术原理 / 操作说明不能为空）")
            continue
        text = value.strip()
        if len(text) < minimum:
            problems.append(f"{label} 内容字段 `{key}` 过短（{len(text)} 字，至少 {minimum} 字）")
        if value != text:
            problems.append(f"{label} 内容字段 `{key}` 含首尾空白")
        if not re.search(r"[\u4e00-\u9fff]", text):
            problems.append(f"{label} 内容字段 `{key}` 应为中文说明")
    learn = item.get("learn")
    if not isinstance(learn, list) or not learn:
        problems.append(f"{label} 缺少内容字段 `learn`（应为 {LEARN_MIN}–{LEARN_MAX} 条学习要点）")
        return problems
    if not (LEARN_MIN <= len(learn) <= LEARN_MAX):
        problems.append(f"{label} learn 条数应为 {LEARN_MIN}–{LEARN_MAX} 条（当前 {len(learn)} 条）")
    seen: set[str] = set()
    for point in learn:
        if not isinstance(point, str) or len(point.strip()) < 4:
            problems.append(f"{label} learn 含空条目或过短条目: {point!r}")
            continue
        if point != point.strip():
            problems.append(f"{label} learn 条目含首尾空白: {point!r}")
        if point in seen:
            problems.append(f"{label} learn 条目重复: {point}")
        seen.add(point)
    return problems


def _check_paths(data: dict, ids: set[str]) -> list[str]:
    """paths 是 learn.html 的唯一数据源：id 唯一、字段齐全、每步引用真实作品且不重复收录。"""
    problems: list[str] = []
    paths = data.get("paths")
    if not isinstance(paths, list) or not paths:
        return ["gallery.json 缺少学习路径 `paths`（应为非空列表）"]
    seen_pids: set[str] = set()
    seen_steps: dict[str, str] = {}
    for idx, path in enumerate(paths, 1):
        if not isinstance(path, dict):
            problems.append(f"paths 第 {idx} 项不是对象")
            continue
        pid = path.get("id")
        if not isinstance(pid, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", pid or ""):
            problems.append(f"paths 第 {idx} 项的 id 非法（只允许小写字母、数字与连字符）: {pid!r}")
            pid = f"path#{idx}"
        elif pid in seen_pids:
            problems.append(f"学习路径 id 重复: {pid}")
        seen_pids.add(pid)
        label = f"path:{pid}"
        for key in ("icon", "title", "level", "summary"):
            if not isinstance(path.get(key), str) or not path.get(key, "").strip():
                problems.append(f"{label} 缺少字段 `{key}`")
        steps = path.get("steps")
        if not isinstance(steps, list) or not steps:
            problems.append(f"{label} 缺少步骤列表 `steps`")
            continue
        seen_in_path: set[str] = set()
        for pos, step in enumerate(steps, 1):
            if not isinstance(step, dict):
                problems.append(f"{label} 第 {pos} 步不是对象")
                continue
            sid = step.get("id")
            why = step.get("why")
            if not isinstance(sid, str) or sid not in ids:
                problems.append(f"{label} 第 {pos} 步引用了不存在的作品 id: {sid!r}")
            elif sid in seen_steps:
                problems.append(f"作品 {sid} 在学习路径中被重复收录（{seen_steps[sid]} 与 {label}）")
            elif sid in seen_in_path:
                problems.append(f"{label} 第 {pos} 步重复收录作品 {sid}")
            else:
                seen_steps[sid] = label
            if sid:
                seen_in_path.add(sid)
            if not isinstance(why, str) or len(why.strip()) < 4:
                problems.append(f"{label} 第 {pos} 步缺少一句话说明 `why`")
    missing = sorted(ids - set(seen_steps))
    if missing:
        problems.append(f"以下作品未被任何学习路径收录（learn.html 会漏掉它们）: {', '.join(missing)}")
    return problems


def _scan_html_links(text: str) -> list[str]:
    """提取 HTML 中的 href / src（忽略 <script> 与 <style> 里的模板字符串）。"""
    stripped = re.sub(r"<script\b.*?</script>", "", text, flags=re.S | re.I)
    stripped = re.sub(r"<style\b.*?</style>", "", stripped, flags=re.S | re.I)
    stripped = re.sub(r"<!--.*?-->", "", stripped, flags=re.S)
    return re.findall(r"""(?:href|src)\s*=\s*["']([^"']+)["']""", stripped, flags=re.I)


def _check_local_link(root: Path, raw: str, label: str) -> list[str]:
    """本地相对链接必须指向仓库内真实存在的文件；外部链接只查格式。"""
    target = raw.strip()
    if target.startswith(("http://", "https://")):
        # 外部链接只校验格式：必须有协议、域名和顶级域；预览环境不联网请求
        return [] if re.match(r"^https?://[^\s/]+\.[^\s/]+", target) else [f"{label} 外部链接格式异常: {raw}"]
    if not target or target.startswith(SKIP_PREFIXES):
        return []
    if target.startswith("//"):
        return [f"{label} 出现协议相对的本地链接: {raw}"]
    path_part = re.split(r"[?#]", target, maxsplit=1)[0]
    if not path_part:
        return []
    if path_part.startswith("/"):
        return [f"{label} 使用了站点绝对路径（无法在子目录部署下定位）: {raw}"]
    from urllib.parse import unquote
    resolved = (root / unquote(path_part)).resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError:
        return [f"{label} 链接指向仓库之外: {raw}"]
    if not resolved.is_file():
        return [f"{label} 链接指向的文件不存在: {raw}"]
    return []


def _check_readme_links(readme: str, root: Path) -> list[str]:
    problems: list[str] = []
    # 行内链接与图片：[text](target) / ![alt](target)，支持可选标题
    for raw in re.findall(r"\]\(\s*([^)\s]+)(?:\s+\"[^\"]*\")?\s*\)", readme):
        problems.extend(_check_local_link(root, raw, "README.md"))
    return problems


def _check_tags(item: dict, label: str) -> list[str]:
    """tags 是首页标签筛选的数据源：必须是非空字符串列表、不带首尾空白、不重复、数量适中。"""
    problems: list[str] = []
    tags = item.get("tags")
    if not isinstance(tags, list) or not tags:
        return [f"{label} 缺少字段 `tags`（应为非空字符串列表）"]
    if len(tags) > MAX_TAGS:
        problems.append(f"{label} tags 过多（{len(tags)} 个，最多 {MAX_TAGS} 个）")
    seen: set[str] = set()
    for tag in tags:
        if not isinstance(tag, str) or not tag.strip():
            problems.append(f"{label} tags 含空标签或非字符串: {tag!r}")
            continue
        if tag != tag.strip():
            problems.append(f"{label} tag 含首尾空白: {tag!r}")
        if tag in seen:
            problems.append(f"{label} tag 重复: {tag}")
        seen.add(tag)
    return problems


def _check_entry(root: Path, item: dict, kind: str, required: tuple[str, ...]) -> list[str]:
    problems: list[str] = []
    label = f"{kind}:{item.get('id', '<no-id>')}"
    for key in required:
        if key == "tags":
            continue
        if not str(item.get(key, "")).strip():
            problems.append(f"{label} 缺少字段 `{key}`")
    problems.extend(_check_tags(item, label))
    problems.extend(_check_content(item, label))
    if kind == "web" and item.get("repo") and "author" not in item:
        problems.append(f"{label} 有 repo 但缺少 author")
    img = item.get("img")
    if img and not (root / img).is_file():
        problems.append(f"{label} 预览图不存在: {img}")
    return problems


def audit(root: Path = ROOT) -> list[str]:
    root = Path(root)
    gallery_json = root / "gallery.json"
    index_html = root / "index.html"
    readme_md = root / "README.md"
    preview_dir = root / "assets" / "previews"

    problems: list[str] = []

    if not gallery_json.is_file():
        return ["缺少 gallery.json"]
    try:
        data = json.loads(gallery_json.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"gallery.json 解析失败: {exc}"]

    web_items = data.get("web", [])
    py_items = data.get("python", [])
    if not web_items and not py_items:
        problems.append("gallery.json 中没有任何作品")

    seen_ids: set[str] = set()
    for kind, items in (("web", web_items), ("python", py_items)):
        for item in items:
            iid = item.get("id", "")
            if iid in seen_ids:
                problems.append(f"作品 id 重复: {kind}:{iid}")
            seen_ids.add(iid)

    problems.extend(_check_paths(data, seen_ids))

    registered_web_dirs: set[str] = set()
    used_imgs: set[str] = set()
    for item in web_items:
        problems.extend(_check_entry(root, item, "web", REQUIRED_WEB))
        rel = item.get("url", "")
        path = root / rel
        if rel:
            parts = Path(rel).parts
            registered_web_dirs.add(parts[1] if len(parts) > 1 else rel)
            if not path.is_file():
                problems.append(f"web:{item.get('id')} 页面不存在: {rel}")
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            if not re.search(r"<title>\s*\S", text, re.IGNORECASE):
                problems.append(f"web:{item.get('id')} 缺少 <title>")
            if "charset" not in text[:2000].lower():
                problems.append(f"web:{item.get('id')} 缺少 charset 声明")
            for bad in BANNED_SNIPPETS:
                if bad in text:
                    problems.append(f"web:{item.get('id')} 仍含广告/追踪片段: {bad}")
        if item.get("img"):
            used_imgs.add(item["img"])

    web_root = root / "web"
    if web_root.is_dir():
        for child in sorted(p.name for p in web_root.iterdir() if p.is_dir()):
            if child not in registered_web_dirs:
                problems.append(f"web/{child} 目录未登记到 gallery.json")

    registered_py: set[str] = set()
    for item in py_items:
        problems.extend(_check_entry(root, item, "python", REQUIRED_PY))
        rel = item.get("rel", "")
        path = root / rel
        if rel:
            registered_py.add(rel)
            if not path.is_file():
                problems.append(f"python:{item.get('id')} 文件不存在: {rel}")
                continue
            try:
                py_compile.compile(str(path), doraise=True)
            except py_compile.PyCompileError as exc:
                problems.append(f"python:{item.get('id')} 语法错误: {str(exc).splitlines()[-1]}")
            text = path.read_text(encoding="utf-8", errors="ignore")
            for bad in BANNED_SNIPPETS:
                if bad in text:
                    problems.append(f"python:{item.get('id')} 仍含广告/追踪片段: {bad}")
        cmd = item.get("cmd", "")
        if cmd and rel and rel not in cmd:
            problems.append(f"python:{item.get('id')} cmd 与 rel 不一致: {cmd}")
        if item.get("img"):
            used_imgs.add(item["img"])

    py_root = root / "python"
    if py_root.is_dir():
        for child in sorted(py_root.rglob("*.py")):
            rel = child.relative_to(root).as_posix()
            if rel not in registered_py:
                problems.append(f"{rel} 未登记到 gallery.json")

    if preview_dir.is_dir():
        for p in sorted(preview_dir.iterdir()):
            rel = p.relative_to(root).as_posix()
            if p.is_file() and rel not in used_imgs:
                problems.append(f"预览图未被任何作品引用: {rel}")

    # 目录产物同步检查（index.html / README.md / learn.html）
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from scripts.build_catalog import (
        LEARN_END,
        LEARN_START,
        render_index_html,
        render_learn_html,
        render_readme,
    )

    if index_html.is_file():
        html = index_html.read_text(encoding="utf-8")
        if "const ITEMS = [" not in html:
            problems.append("index.html 缺少 ITEMS 数据块")
        elif render_index_html(html, data) != html:
            problems.append("index.html 与 gallery.json 不同步，请运行 `python run.py --build`")
        # 首页弹窗必须真的展示四个内容字段，并且有学习路径入口
        for needle in ('id="modalIntro"', 'id="modalPrinciple"', 'id="modalHowto"', 'id="modalLearn"', "fillContent(it)"):
            if needle not in html:
                problems.append(f"index.html 缺少内容字段展示锚点: {needle}")
        if 'href="learn.html"' not in html:
            problems.append("index.html 缺少 learn.html 入口链接")
        for raw in _scan_html_links(html):
            problems.extend(_check_local_link(root, raw, "index.html"))
    else:
        problems.append("缺少 index.html")

    if readme_md.is_file():
        readme = readme_md.read_text(encoding="utf-8")
        try:
            if render_readme(readme, data) != readme:
                problems.append("README.md 与 gallery.json 不同步，请运行 `python run.py --build`")
        except ValueError as exc:
            problems.append(str(exc))
        if data.get("paths") and "[`learn.html`](learn.html)" not in readme:
            problems.append("README.md 缺少 learn.html 学习路径入口")
        problems.extend(_check_readme_links(readme, root))
    else:
        problems.append("缺少 README.md")

    learn_html = root / "learn.html"
    if learn_html.is_file():
        learn = learn_html.read_text(encoding="utf-8")
        if LEARN_START not in learn or LEARN_END not in learn:
            problems.append("learn.html 缺少 LEARN:START / LEARN:END 同步标记")
        else:
            try:
                expected = render_learn_html(learn, data)
            except ValueError as exc:
                problems.append(str(exc))
            else:
                if expected != learn:
                    problems.append("learn.html 与 gallery.json 的 paths 不同步，请运行 `python run.py --build`")
        # 生成区内每一件作品都应有一条 index.html#<id> 链接，且 id 必须真实存在
        linked = re.findall(r'href="index\.html#([^"]+)"', learn)
        bad = sorted({sid for sid in linked if sid not in seen_ids})
        if bad:
            problems.append(f"learn.html 存在指向不存在作品的链接: {', '.join(bad)}")
        if seen_ids - set(linked):
            problems.append(f"learn.html 漏掉了作品链接: {', '.join(sorted(seen_ids - set(linked)))}")
        if learn.count('href="index.html#') != len(linked):
            problems.append("learn.html 的作品链接格式不一致（应统一为 index.html#<id>）")
        for raw in _scan_html_links(learn):
            problems.extend(_check_local_link(root, raw, "learn.html"))
    else:
        problems.append("缺少 learn.html")

    return problems


def main() -> int:
    problems = audit()
    if problems:
        print(f"✗ 审计发现 {len(problems)} 个问题：")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("✓ 审计通过：gallery.json、Web 页面、Python 脚本、预览图、链接与目录产物全部一致。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
