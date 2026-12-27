"""仓库自检测试：`python -m unittest discover -s tests -v`"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import audit as audit_mod  # noqa: E402
from scripts.build_catalog import (  # noqa: E402
    load_gallery,
    render_index_html,
    render_learn_html,
    render_readme,
)

# 最小仓库里的四个内容字段：长度满足审计下限（intro≥50、principle≥80、howto≥30、learn 2–5 条）
DEMO_CONTENT = {
    "intro": "这是一段用于自检测试的原创中文介绍，描述演示作品的画面构成、视觉风格、交互方式与运行环境，文字长度足够通过审计规定的最低字数下限。",
    "principle": "这是用于自检测试的技术原理说明：程序每一帧根据时间与指针位置重新计算几何参数，再把参数映射成颜色与位置。"
                 "说明文字故意写长一些，确保超过审计要求的最低字数，用来验证内容字段确实会被渲染、同步与校验。",
    "howto": "打开页面即可自动播放；点击画面可以暂停或切换配色，按空格键恢复。",
    "learn": ["第一条学习要点：参数随时间变化", "第二条学习要点：把数值映射到颜色", "第三条学习要点：逐帧重绘"],
}

INDEX_SKELETON = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8"><title>t</title></head><body>
<a class="toggle" href="learn.html">🧭 学习路径</a>
<button class="active" data-filter="all">全部作品 (0)</button>
<button data-filter="web">🌐 Web 在线交互 (0)</button>
<button data-filter="python">🐍 Python 桌面动画 (0)</button>
<section aria-label="作品解读">
<p id="modalIntro"></p>
<p id="modalPrinciple"></p>
<p id="modalHowto"></p>
<ul id="modalLearn"></ul>
</section>
<script>
const ITEMS = [];
// 弹窗填充入口：fillContent(it)
</script></body></html>
"""

README_SKELETON = """# Demo

## 📂 作品目录（共 0 个精选与原创展示）

## 🚀 快速开始
"""

LEARN_SKELETON = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8"><title>学习路径</title></head><body>
<a href="index.html">返回画廊</a>
<!-- LEARN:START -->
<!-- LEARN:END -->
</body></html>
"""


def _write_artifacts(base: Path, data: dict) -> None:
    """按 gallery.json 重写三份派生产物（与 run.py --build 的同步规则一致）。"""
    (base / "gallery.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    (base / "index.html").write_text(render_index_html(INDEX_SKELETON, data), encoding="utf-8")
    (base / "README.md").write_text(
        render_readme("# Demo\n\n## 📂 作品目录（共 0 个）\n\n---\n\n## 🚀 快速开始\n", data), encoding="utf-8"
    )
    learn_tmpl = (base / "learn.html").read_text(encoding="utf-8") if (base / "learn.html").is_file() else LEARN_SKELETON
    try:
        rendered = render_learn_html(learn_tmpl, data)
    except ValueError:
        # 故意造错的数据（未知 id、重复收录等）：保留模板原样，交给审计去报告问题
        rendered = learn_tmpl
    (base / "learn.html").write_text(rendered, encoding="utf-8")


def make_mini_repo(base: Path) -> Path:
    """在临时目录里搭一个最小但自洽的仓库，供审计逻辑做正反测试。"""
    (base / "web" / "demo-web").mkdir(parents=True)
    (base / "web" / "demo-web" / "index.html").write_text(
        '<!DOCTYPE html><html><head><meta charset="UTF-8"><title>Demo</title></head><body>ok</body></html>',
        encoding="utf-8",
    )
    (base / "python" / "generative").mkdir(parents=True)
    (base / "python" / "generative" / "demo_py.py").write_text("print('hi')\n", encoding="utf-8")
    data = {
        "web": [{
            "id": "demo_web", "type": "web", "tag": "Web Canvas", "title": "演示 Web",
            "desc": "演示描述", "url": "web/demo-web/index.html", "icon": "✨",
            "tags": ["几何", "交互"], **DEMO_CONTENT,
        }],
        "python": [{
            "id": "demo_py", "type": "python", "tag": "Python Turtle", "title": "演示 Python",
            "desc": "演示描述", "cmd": "python python/generative/demo_py.py",
            "rel": "python/generative/demo_py.py", "icon": "🎨",
            "tags": ["手绘"], **DEMO_CONTENT,
        }],
        "paths": [{
            "id": "demo-path", "icon": "🧪", "title": "演示路线", "level": "入门",
            "summary": "用于自检测试的最小学习路径，按顺序收录两件演示作品。",
            "steps": [
                {"id": "demo_web", "why": "先看浏览器里的交互演示，熟悉页面结构。"},
                {"id": "demo_py", "why": "再运行桌面脚本，对照同一套思路的本地实现。"},
            ],
        }],
    }
    _write_artifacts(base, data)
    return base


class RealRepoTest(unittest.TestCase):
    def test_repository_audit_is_clean(self):
        self.assertEqual(audit_mod.audit(ROOT), [])

    def test_gallery_ids_are_unique(self):
        data = load_gallery()
        ids = [item["id"] for item in data["web"] + data["python"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_readme_catalog_lists_every_work_once(self):
        data = load_gallery()
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        catalog = readme.split("## 📂 作品目录", 1)[1].split("## 🚀 快速开始", 1)[0]
        paths = re.findall(r"^\| \*\*(.+?)\*\* \| \[`(.+?)`\]", catalog, re.M)
        listed = [p for _, p in paths]
        expected = [w["url"] for w in data["web"]] + [p["rel"] for p in data["python"]]
        self.assertEqual(len(listed), len(set(listed)), "README 目录出现重复行")
        self.assertCountEqual(listed, expected)
        self.assertRegex(catalog, rf"^（共 {len(expected)} 个")

    def test_renderers_are_idempotent(self):
        data = load_gallery()
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        once_html = render_index_html(html, data)
        once_readme = render_readme(readme, data)
        self.assertEqual(render_index_html(once_html, data), once_html)
        self.assertEqual(render_readme(once_readme, data), once_readme)


class AuditDetectionTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = make_mini_repo(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    def test_clean_mini_repo_passes(self):
        self.assertEqual(audit_mod.audit(self.base), [])

    def test_detects_missing_page(self):
        (self.base / "web" / "demo-web" / "index.html").unlink()
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("页面不存在" in p for p in problems), problems)

    def test_detects_unregistered_web_dir(self):
        (self.base / "web" / "stray").mkdir()
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("web/stray" in p for p in problems), problems)

    def test_detects_banned_snippet(self):
        page = self.base / "web" / "demo-web" / "index.html"
        page.write_text(page.read_text(encoding="utf-8") + "<script>hm.baidu.com</script>", encoding="utf-8")
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("hm.baidu.com" in p for p in problems), problems)

    def test_detects_stale_index_and_readme(self):
        data = json.loads((self.base / "gallery.json").read_text(encoding="utf-8"))
        data["web"][0]["title"] = "改名后的 Web"
        (self.base / "gallery.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("index.html" in p and "不同步" in p for p in problems), problems)
        self.assertTrue(any("README.md" in p and "不同步" in p for p in problems), problems)

    def test_detects_duplicate_ids(self):
        data = json.loads((self.base / "gallery.json").read_text(encoding="utf-8"))
        data["python"][0]["id"] = data["web"][0]["id"]
        (self.base / "gallery.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("id 重复" in p for p in problems), problems)

    def _rewrite(self, data):
        (self.base / "gallery.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _load(self):
        return json.loads((self.base / "gallery.json").read_text(encoding="utf-8"))

    def test_detects_missing_tags(self):
        data = self._load()
        del data["web"][0]["tags"]
        self._rewrite(data)
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("缺少字段 `tags`" in p for p in problems), problems)

    def test_detects_empty_tags_list(self):
        data = self._load()
        data["python"][0]["tags"] = []
        self._rewrite(data)
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("缺少字段 `tags`" in p for p in problems), problems)

    def test_detects_bad_tag_values(self):
        data = self._load()
        data["web"][0]["tags"] = [" 几何", "几何", "几何", "", 3, "a", "b"]
        self._rewrite(data)
        problems = audit_mod.audit(self.base)
        joined = "\n".join(problems)
        self.assertIn("tags 过多", joined)
        self.assertIn("首尾空白", joined)
        self.assertIn("tag 重复", joined)
        self.assertIn("空标签或非字符串", joined)

    def test_detects_non_list_tags(self):
        data = self._load()
        data["web"][0]["tags"] = "几何"
        self._rewrite(data)
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("缺少字段 `tags`" in p for p in problems), problems)

    def test_tags_reach_index_html(self):
        data = self._load()
        data["web"][0]["tags"] = ["分形", "数学"]
        self._rewrite(data)
        (self.base / "index.html").write_text(
            render_index_html(INDEX_SKELETON, data), encoding="utf-8"
        )
        html = (self.base / "index.html").read_text(encoding="utf-8")
        self.assertIn('"id": "demo_web"', html)
        self.assertIn('"id": "demo_py"', html)
        self.assertRegex(html, r'"tags": \[\s*"分形",\s*"数学"\s*\]')
        self.assertRegex(html, r'"tags": \[\s*"手绘"\s*\]')

    def test_detects_python_syntax_error(self):
        (self.base / "python" / "generative" / "demo_py.py").write_text("def broken(:\n", encoding="utf-8")
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("语法错误" in p for p in problems), problems)

    def test_detects_orphan_preview(self):
        previews = self.base / "assets" / "previews"
        previews.mkdir(parents=True)
        (previews / "orphan.png").write_bytes(b"x")
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("未被任何作品引用" in p for p in problems), problems)

    # ---------- 第 5 轮：内容字段、学习路径、learn.html 与链接 ----------
    def _resync(self, data):
        _write_artifacts(self.base, data)

    def test_detects_missing_and_short_content(self):
        data = self._load()
        del data["web"][0]["intro"]
        data["python"][0]["principle"] = "太短了。"
        self._resync(data)
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("缺少内容字段 `intro`" in p for p in problems), problems)
        self.assertTrue(any("`principle` 过短" in p for p in problems), problems)

    def test_detects_non_chinese_content(self):
        data = self._load()
        data["web"][0]["howto"] = "Open the page and it plays automatically, click anywhere to pause or resume the animation."
        self._resync(data)
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("应为中文说明" in p for p in problems), problems)

    def test_detects_bad_learn_list(self):
        data = self._load()
        data["web"][0]["learn"] = ["只有一条要点"]
        data["python"][0]["learn"] = []
        self._resync(data)
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("learn 条数应为" in p for p in problems), problems)
        self.assertTrue(any("缺少内容字段 `learn`" in p for p in problems), problems)

        data = self._load()
        data["web"][0]["learn"] = ["要点一", "要点二", "要点三", "要点四", "要点五", "要点六"]
        data["python"][0]["learn"] = ["有效要点一", "  ", "有效要点二"]
        self._resync(data)
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("当前 6 条" in p for p in problems), problems)
        self.assertTrue(any("learn 含空条目" in p for p in problems), problems)

    def test_content_fields_reach_index_html(self):
        data = self._load()
        html = (self.base / "index.html").read_text(encoding="utf-8")
        self.assertIn("第一条学习要点：参数随时间变化", html)
        self.assertIn("用于自检测试的原创中文介绍", html)
        self.assertIn('"intro":', html)

    def test_detects_path_with_unknown_step(self):
        data = self._load()
        data["paths"][0]["steps"].append({"id": "ghost_work", "why": "这一步指向了不存在的作品。"})
        self._resync(data)
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("不存在的作品 id" in p for p in problems), problems)

    def test_detects_step_without_why(self):
        data = self._load()
        data["paths"][0]["steps"][0]["why"] = " "
        self._resync(data)
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("缺少一句话说明 `why`" in p for p in problems), problems)

    def test_detects_duplicate_step_and_missing_coverage(self):
        data = self._load()
        data["paths"].append({
            "id": "second-path", "icon": "🧪", "title": "第二条路线", "level": "进阶",
            "summary": "重复收录演示作品，用来验证去重规则。",
            "steps": [{"id": "demo_web", "why": "这一件已经在第一条路线里出现过了。"}],
        })
        self._resync(data)
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("重复收录" in p for p in problems), problems)

        data = self._load()
        data["paths"][0]["steps"] = [s for s in data["paths"][0]["steps"] if s["id"] != "demo_py"]
        self._resync(data)
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("demo_py" in p and "未被任何学习路径收录" in p for p in problems), problems)

    def test_detects_missing_paths_section(self):
        data = self._load()
        del data["paths"]
        self._resync(data)
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("缺少学习路径 `paths`" in p for p in problems), problems)

    def test_detects_stale_and_missing_learn_html(self):
        data = self._load()
        learn = self.base / "learn.html"
        original = learn.read_text(encoding="utf-8")
        self.assertIn("<!-- LEARN:START -->", original)
        # 在同步区段内手改内容，模拟 learn.html 与 gallery.json 脱节
        learn.write_text(original.replace("<!-- LEARN:START -->", "<!-- LEARN:START -->\n<!-- 手动改动 -->", 1), encoding="utf-8")
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("learn.html" in p and "不同步" in p for p in problems), problems)
        learn.unlink()
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("缺少 learn.html" in p for p in problems), problems)

    def test_learn_renderer_rejects_unknown_and_duplicate_ids(self):
        data = self._load()
        bad = json.loads(json.dumps(data))
        bad["paths"][0]["steps"].append({"id": "ghost_work", "why": "不存在的作品步骤。"})
        with self.assertRaises(ValueError):
            render_learn_html(LEARN_SKELETON, bad)
        bad = json.loads(json.dumps(data))
        bad["paths"][0]["steps"].append({"id": "demo_web", "why": "同一路径里又收录了一次。"})
        with self.assertRaises(ValueError):
            render_learn_html(LEARN_SKELETON, bad)
        with self.assertRaises(ValueError):
            render_learn_html("<html><body>没有标记</body></html>", data)

    def test_learn_html_lists_steps_and_links(self):
        learn = (self.base / "learn.html").read_text(encoding="utf-8")
        self.assertIn('href="index.html#demo_web"', learn)
        self.assertIn('href="index.html#demo_py"', learn)
        self.assertIn('href="web/demo-web/index.html"', learn)
        self.assertIn("python/generative/demo_py.py", learn)
        self.assertIn('id="path-demo-path"', learn)
        self.assertEqual(audit_mod.audit(self.base), [])

    def test_detects_learn_link_to_unknown_work(self):
        learn = self.base / "learn.html"
        learn.write_text(
            learn.read_text(encoding="utf-8").replace('href="index.html#demo_py"', 'href="index.html#no_such_work"'),
            encoding="utf-8",
        )
        problems = audit_mod.audit(self.base)
        joined = "\n".join(problems)
        self.assertIn("指向不存在作品的链接: no_such_work", joined)
        self.assertIn("漏掉了作品链接: demo_py", joined)

    def test_detects_broken_readme_link_and_image(self):
        readme = self.base / "README.md"
        readme.write_text(
            readme.read_text(encoding="utf-8") + "\n![坏图](assets/previews/missing.png)\n[坏链](web/nope/index.html)\n",
            encoding="utf-8",
        )
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("assets/previews/missing.png" in p and "不存在" in p for p in problems), problems)
        self.assertTrue(any("web/nope/index.html" in p and "不存在" in p for p in problems), problems)

    def test_detects_external_link_typo(self):
        readme = self.base / "README.md"
        readme.write_text(readme.read_text(encoding="utf-8") + "\n[坏外链](https://)\n", encoding="utf-8")
        problems = audit_mod.audit(self.base)
        self.assertTrue(any("外部链接格式异常" in p for p in problems), problems)

    def test_detects_missing_index_learn_entry(self):
        index = self.base / "index.html"
        index.write_text(index.read_text(encoding="utf-8").replace('href="learn.html"', 'href="gone.html"'), encoding="utf-8")
        problems = audit_mod.audit(self.base)
        joined = "\n".join(problems)
        self.assertIn("index.html 缺少 learn.html 入口链接", joined)
        self.assertIn("gone.html", joined)


class ScaffoldTemplateTest(unittest.TestCase):
    """脚手架生成的模板必须能直接运行，且 id 冲突要给出明确错误。"""

    def setUp(self):
        from scripts import scaffold

        self.scaffold = scaffold
        self._tmp = tempfile.TemporaryDirectory()
        self.base = make_mini_repo(Path(self._tmp.name))
        self._orig = (scaffold.ROOT, scaffold.GALLERY_JSON, scaffold.subprocess.run)
        scaffold.ROOT = self.base
        scaffold.GALLERY_JSON = self.base / "gallery.json"
        scaffold.subprocess.run = lambda *a, **k: None  # 跳过真实重建
        # 临时仓库中指向 demo-web 的页面路径需与新建的 slug 无关，模板内部只写文件
        (self.base / "web" / "demo-web").mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.scaffold.ROOT, self.scaffold.GALLERY_JSON, self.scaffold.subprocess.run = self._orig
        self._tmp.cleanup()

    def test_new_web_template_keeps_js_template_literals(self):
        dest = self.scaffold.new_web("probe-web")
        html = dest.read_text(encoding="utf-8")
        self.assertIn("hsl(${p.hue}, 90%, 65%)", html)
        self.assertIn("<title>", html)
        self.assertIn("requestAnimationFrame", html)

    def test_new_python_templates_compile(self):
        for tmpl in ("turtle", "tkinter"):
            dest = self.scaffold.new_python(f"probe_{tmpl}", tmpl=tmpl)
            compile(dest.read_text(encoding="utf-8"), str(dest), "exec")

    def test_duplicate_id_across_kinds_is_rejected(self):
        self.scaffold.new_web("same-name")
        with self.assertRaises(SystemExit) as ctx:
            self.scaffold.new_python("same_name")
        self.assertIn("same_name", str(ctx.exception))
        self.assertFalse((self.base / "python" / "generative" / "same_name.py").exists())


if __name__ == "__main__":
    unittest.main()
