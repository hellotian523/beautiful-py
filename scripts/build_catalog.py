#!/usr/bin/env python3
"""自动化展厅构建脚本：从 gallery.json 单一事实来源同步生成 index.html、README.md 与 run.py 菜单

渲染函数均为纯函数（输入文本 -> 输出文本），`run.py --check` 会用它们校验仓库产物是否与 gallery.json 保持同步。
"""
from __future__ import annotations

import html as _html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GALLERY_JSON = ROOT / "gallery.json"
INDEX_HTML = ROOT / "index.html"
README_MD = ROOT / "README.md"
LEARN_HTML = ROOT / "learn.html"

LEARN_START = "<!-- LEARN:START -->"
LEARN_END = "<!-- LEARN:END -->"

# 第 5 轮新增的内容字段：随 ITEMS 一起嵌入首页，弹窗直接读取，不必再请求 gallery.json
CONTENT_FIELDS = ("intro", "principle", "howto", "learn")

CATALOG_START = "## 📂 作品目录"
CATALOG_END = "## 🚀 快速开始"


def load_gallery(path: Path = GALLERY_JSON) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def split_items(data: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """把 Web 作品拆成「殿堂开源」与「其余 Web」，外加 Python 作品。"""
    web_items = data.get("web", [])
    featured = [w for w in web_items if w.get("repo")]
    web_only = [w for w in web_items if not w.get("repo")]
    py_items = data.get("python", [])
    return featured, web_only, py_items


def render_index_html(html: str, data: dict) -> str:
    featured, web_only, py_items = split_items(data)
    total_web = len(featured) + len(web_only)
    total_py = len(py_items)
    total = total_web + total_py

    # 1. 筛选按钮计数
    html = re.sub(
        r'(<button[^>]*data-filter="all"[^>]*>)[^<]*(</button>)',
        lambda m: f"{m.group(1)}全部作品 ({total}){m.group(2)}",
        html,
    )
    html = re.sub(
        r'(<button[^>]*data-filter="web"[^>]*>)[^<]*(</button>)',
        lambda m: f"{m.group(1)}🌐 Web 在线交互 ({total_web}){m.group(2)}",
        html,
    )
    html = re.sub(
        r'(<button[^>]*data-filter="python"[^>]*>)[^<]*(</button>)',
        lambda m: f"{m.group(1)}🐍 Python 桌面动画 ({total_py}){m.group(2)}",
        html,
    )

    # 2. 内嵌数据（Web 在前、Python 在后）
    #    id 用于收藏持久化与 #作品id 哈希定位；tags 是首页标签筛选的唯一数据来源（不要在 JS 里硬编码清单）
    all_items: list[dict] = []
    for w in data.get("web", []):
        it = {
            "id": w.get("id", ""),
            "type": "web",
            "tag": w.get("tag", "Web"),
            "tags": list(w.get("tags", [])),
            "title": w["title"],
            "desc": w["desc"],
            "url": w["url"],
        }
        if w.get("img"):
            it["img"] = w["img"]
        if w.get("icon"):
            it["icon"] = w["icon"]
        if w.get("repo"):
            it["repo"] = w["repo"]
            it["repoLabel"] = f"{w.get('author', '')} · ★{w.get('stars', '-')} · {w.get('license', 'MIT')}".strip(" ·")
        for key in CONTENT_FIELDS:
            it[key] = list(w.get(key, [])) if key == "learn" else w.get(key, "")
        all_items.append(it)

    for p in py_items:
        it = {
            "id": p.get("id", ""),
            "type": "python",
            "tag": p.get("tag", "Python"),
            "tags": list(p.get("tags", [])),
            "title": p["title"],
            "desc": p["desc"],
            "cmd": p["cmd"],
        }
        if p.get("img"):
            it["img"] = p["img"]
        if p.get("icon"):
            it["icon"] = p["icon"]
        for key in CONTENT_FIELDS:
            it[key] = list(p.get(key, [])) if key == "learn" else p.get(key, "")
        all_items.append(it)

    items_json = json.dumps(all_items, ensure_ascii=False, indent=6)
    html = re.sub(
        r"const ITEMS = \[.*?\];",
        lambda _m: f"const ITEMS = {items_json};",
        html,
        flags=re.DOTALL,
    )
    return html


def _table(header: tuple[str, str, str], rows: list[str]) -> list[str]:
    lines = [f"| {header[0]} | {header[1]} | {header[2]} |", "| :--- | :--- | :--- |"]
    lines.extend(rows)
    return lines


def render_readme(readme: str, data: dict) -> str:
    featured, web_only, py_items = split_items(data)
    total = len(featured) + len(web_only) + len(py_items)

    parts: list[str] = [f"{CATALOG_START}（共 {total} 个精选与原创展示）", ""]

    if featured:
        parts.append("### 🌌 殿堂级开源 WebGL / GPGPU 视觉模拟（MIT 协议完整收录）")
        parts.append("")
        rows = []
        for w in featured:
            label = w["repo"].rstrip("/").split("github.com/")[-1]
            # desc 里已带有 “作者 (★x, MIT)。” 前缀，与链接信息重复，表格中移除
            desc = re.sub(r"^[^。]*\(★[^)]*\)。\s*", "", w["desc"])
            rows.append(
                f"| **{w['title']}** | [`{w['url']}`]({w['url']}) | "
                f"[{label}]({w['repo']}) (★{w.get('stars', '-')}, {w.get('license', 'MIT')})。{desc} |"
            )
        parts.extend(_table(("作品", "路径", "原作者与亮点说明"), rows))
        parts.append("")

    parts.append(f"### 🌐 Web 交互视觉展示（{len(web_only)} 个，支持 GitHub Pages 在线运行）")
    parts.append("")
    rows = [
        f"| **{w['title']}** | [`{w['url']}`]({w['url']}) | {w['desc']} |"
        for w in web_only
    ]
    parts.extend(_table(("作品", "路径", "亮点说明"), rows))
    parts.append("")

    parts.append(f"### 🐍 Python 桌面动画展示（{len(py_items)} 个，标准库 `turtle` & `tkinter`，零安装）")
    parts.append("")
    rows = [
        f"| **{p['title']}** | [`{p['rel']}`]({p['rel']}) | {p['desc']} |"
        for p in py_items
    ]
    parts.extend(_table(("作品", "路径", "亮点说明"), rows))

    path_count = len(data.get("paths") or [])
    if path_count:
        parts.append("")
        parts.append(
            f"> 🧭 不知道从哪件看起？打开 [`learn.html`](learn.html) 查看 **{path_count} 条主题学习路径**："
            "每条路线按由浅入深排好作品顺序，并给出一句话导读。"
        )

    catalog_section = "\n".join(parts)

    pattern = re.compile(
        rf"{re.escape(CATALOG_START)}.*?(?=\n+---\n+{re.escape(CATALOG_END)})",
        re.DOTALL,
    )
    if not pattern.search(readme):
        raise ValueError("README.md 中找不到作品目录区段标记，无法同步")
    return pattern.sub(lambda _m: catalog_section, readme, count=1)


def _learn_steps_html(path: dict, index: int, by_id: dict[str, dict], seen_steps: set[str]) -> list[str]:
    esc = lambda s: _html.escape(str(s), quote=True)  # noqa: E731
    pid = path["id"]
    steps = path.get("steps") or []
    lines = [f'      <ol class="steps" start="1">']
    for pos, step in enumerate(steps, 1):
        sid = step.get("id", "")
        if sid not in by_id:
            raise ValueError(f"learn.html: 路径 {pid} 引用了不存在的作品 id: {sid!r}")
        if sid in seen_steps:
            raise ValueError(f"learn.html: 作品 {sid!r} 被学习路径重复收录")
        seen_steps.add(sid)
        item = by_id[sid]
        is_web = item["type"] == "web"
        type_label = "Web 交互" if is_web else "Python 桌面"
        why = str(step.get("why", "")).strip()
        if not why:
            raise ValueError(f"learn.html: 路径 {pid} 的步骤 {sid} 缺少一句话说明")
        meta: list[str] = [f'<span class="type-chip {"web" if is_web else "py"}">{type_label}</span>']
        if is_web:
            meta.append(
                f'<a class="step-open" href="{esc(item["url"])}" target="_blank" rel="noopener">直接打开 ↗</a>'
            )
        else:
            meta.append(f'<code class="step-cmd">{esc(item.get("rel") or item.get("cmd", ""))}</code>')
        lines.append(
            f'        <li class="step" id="step-{esc(pid)}-{esc(sid)}" data-id="{esc(sid)}">\n'
            f'          <span class="step-no" aria-hidden="true">{pos:02d}</span>\n'
            f'          <div class="step-body">\n'
            f'            <div class="step-top">\n'
            f'              <a class="step-title" href="index.html#{esc(sid)}">{esc(item["title"])}</a>\n'
            f'              {"".join(meta)}\n'
            f'            </div>\n'
            f'            <p class="step-why">{esc(why)}</p>\n'
            f'          </div>\n'
            f'        </li>'
        )
    lines.append("      </ol>")
    return lines


def render_learn_html(html: str, data: dict) -> str:
    """把 data["paths"] 渲染进 learn.html 的 LEARN:START … LEARN:END 区段（纯函数，幂等）。"""
    esc = lambda s: _html.escape(str(s), quote=True)  # noqa: E731
    by_id: dict[str, dict] = {}
    for w in data.get("web", []):
        by_id[w["id"]] = dict(w, type="web")
    for p in data.get("python", []):
        by_id[p["id"]] = dict(p, type="python")

    paths = data.get("paths") or []
    total_steps = sum(len(p.get("steps") or []) for p in paths)

    out: list[str] = []
    out.append(LEARN_START)
    if not paths:
        out.append('<p class="learn-empty">还没有学习路径数据。</p>')
    else:
        out.append(f'<div class="learn" data-paths="{len(paths)}" data-steps="{total_steps}">')
        out.append('  <nav class="toc" aria-label="学习路径目录">')
        out.append(f'    <h2 class="toc-title">{len(paths)} 条主题路线，共 {total_steps} 件作品</h2>')
        out.append('    <ol class="toc-list">')
        for path in paths:
            pid = esc(path["id"])
            out.append(
                f'      <li><a class="toc-link" href="#path-{pid}">'
                f'<span class="toc-icon" aria-hidden="true">{esc(path.get("icon", "🧭"))}</span>'
                f'<span class="toc-text"><strong>{esc(path["title"])}</strong>'
                f'<small>{esc(path.get("level", ""))} · {len(path.get("steps") or [])} 件</small></span></a></li>'
            )
        out.append('    </ol>')
        out.append('  </nav>')

        seen_paths: set[str] = set()
        seen_steps: set[str] = set()
        for idx, path in enumerate(paths, 1):
            pid = str(path["id"])
            if pid in seen_paths:
                raise ValueError(f"learn.html: 路径 id 重复: {pid!r}")
            seen_paths.add(pid)
            steps = path.get("steps") or []
            out.append(
                f'  <section class="path" id="path-{esc(pid)}" data-path="{esc(pid)}" '
                f'aria-labelledby="path-{esc(pid)}-title">'
            )
            out.append('    <header class="path-head">')
            out.append(f'      <div class="path-icon" aria-hidden="true">{esc(path.get("icon", "🧭"))}</div>')
            out.append('      <div class="path-headtext">')
            out.append(
                f'        <p class="path-meta"><span class="path-index">路线 {idx:02d}</span>'
                f'<span class="level">{esc(path.get("level", ""))}</span>'
                f'<span class="path-count">{len(steps)} 件作品</span></p>'
            )
            out.append(f'        <h2 id="path-{esc(pid)}-title">{esc(path["title"])}</h2>')
            out.append(f'        <p class="path-summary">{esc(path.get("summary", ""))}</p>')
            out.append('      </div>')
            out.append('    </header>')
            out.extend(_learn_steps_html(path, idx, by_id, seen_steps))
            out.append('    <p class="path-foot"><a class="back-top" href="#top">↑ 回到目录</a></p>')
            out.append('  </section>')
        out.append('</div>')
    out.append(LEARN_END)
    payload = "\n".join(out)

    pattern = re.compile(rf"{re.escape(LEARN_START)}.*?{re.escape(LEARN_END)}", re.DOTALL)
    if not pattern.search(html):
        raise ValueError("learn.html 中找不到 LEARN:START / LEARN:END 标记，无法同步")
    return pattern.sub(lambda _m: payload, html, count=1)


def build() -> None:
    data = load_gallery()
    featured, web_only, py_items = split_items(data)
    total = len(featured) + len(web_only) + len(py_items)

    html = render_index_html(INDEX_HTML.read_text(encoding="utf-8"), data)
    INDEX_HTML.write_text(html, encoding="utf-8")
    print(f"✓ index.html synced: {total} items ({len(featured) + len(web_only)} web, {len(py_items)} python).")

    readme = render_readme(README_MD.read_text(encoding="utf-8"), data)
    README_MD.write_text(readme, encoding="utf-8")
    print("✓ README.md synced with updated tables.")

    if LEARN_HTML.is_file():
        learn = render_learn_html(LEARN_HTML.read_text(encoding="utf-8"), data)
        LEARN_HTML.write_text(learn, encoding="utf-8")
        n_paths = len(data.get("paths") or [])
        n_steps = sum(len(p.get("steps") or []) for p in data.get("paths") or [])
        print(f"✓ learn.html synced: {n_paths} paths, {n_steps} steps.")
    else:
        print("! learn.html 不存在，跳过学习路径同步。")


if __name__ == "__main__":
    build()
