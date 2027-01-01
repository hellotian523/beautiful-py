"""第 4 轮新增测试：首页纯逻辑（assets/gallery-core.js）+ 首页新功能锚点 + 3 个新作完整性。

纯逻辑通过本机 Node 执行 UMD 模块（没有 Node 时自动跳过），页面完整性直接读源码做静态检查。
运行：python -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_catalog = json.loads((ROOT / "gallery.json").read_text(encoding="utf-8"))
WEB_WORKS = len(_catalog["web"])
PYTHON_WORKS = len(_catalog["python"])
TOTAL_WORKS = WEB_WORKS + PYTHON_WORKS

CORE_JS = ROOT / "assets" / "gallery-core.js"
INDEX_HTML = ROOT / "index.html"
NODE = shutil.which("node")

# 新作清单：id → (页面路径, 标签页标题关键字, 必须存在的控件 id, 必须出现的中文关键词)
NEW_WORKS = {
    "laser_mirrors": (
        "web/laser-mirrors/index.html", "激光镜阵",
        ["cols", "speed", "toggle", "reset", "fresh", "clear", "palette", "stat"],
        ["激光", "反射镜", "水晶"],
    ),
    "julia_lab": (
        "web/julia-lab/index.html", "朱利亚集合",
        ["modeJulia", "modeMandel", "preset", "roam", "toggle", "reset", "zoomIn", "zoomOut",
         "palette", "cre", "cim", "iter", "stat"],
        ["朱利亚", "曼德博", "拖拽"],
    ),
    "rain_erosion": (
        "web/rain-erosion/index.html", "雨蚀地貌",
        ["rain", "erode", "deposit", "toggle", "reset", "fresh", "burst", "contour", "palette", "stat"],
        ["雨", "侵蚀", "河"],
    ),
}

SAMPLE = [
    {"id": "w1", "type": "web", "title": "乙 · 星海", "desc": "粒子星空", "tag": "Web Canvas",
     "tags": ["粒子", "星空", "交互"]},
    {"id": "p1", "type": "python", "title": "甲 · 螺旋", "desc": "海龟绘制", "tag": "Python Turtle",
     "tags": ["手绘", "数学"], "cmd": "python python/generative/x.py"},
    {"id": "w2", "type": "web", "title": "丙 · 棱镜", "desc": "光的折射", "tag": "Web Canvas",
     "tags": ["光学", "交互"], "url": "web/x/index.html"},
    {"id": "w3", "type": "web", "title": "A 字头", "desc": "abc", "tag": "Web WebGL",
     "tags": ["粒子", "流体"], "repoLabel": "GitHub"},
]


def run_core(expr: str, payload=None):
    """在 Node 里 require assets/gallery-core.js 并执行一段表达式，返回 JSON 结果。

    expr 里可以用 C（模块）和 p（payload）。
    """
    script = (
        "const fs=require('fs');const C=require(process.argv[1]);"
        "const p=JSON.parse(fs.readFileSync(0,'utf8'));"
        "const out=(function(C,p){" + expr + "})(C,p);"
        "process.stdout.write(JSON.stringify(out===undefined?null:out));"
    )
    proc = subprocess.run(
        [NODE, "-e", script, str(CORE_JS)],
        input=json.dumps(payload, ensure_ascii=False),
        capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    if proc.returncode != 0:
        raise AssertionError(f"Node 执行 gallery-core.js 失败：\n{proc.stderr}")
    return json.loads(proc.stdout)


@unittest.skipUnless(NODE, "需要本机 node 才能执行 assets/gallery-core.js")
class GalleryCoreFilterTest(unittest.TestCase):
    def test_module_shape(self):
        out = run_core("return {types:C.TYPES, sorts:C.SORTS.map(s=>s.key)};")
        self.assertEqual(out["types"], ["all", "web", "python"])
        self.assertEqual(out["sorts"], ["default", "title", "type"])

    def test_filter_by_type(self):
        ids = run_core("return C.filterItems(p.items,{type:'web'}).map(i=>i.id);", {"items": SAMPLE})
        self.assertEqual(ids, ["w1", "w2", "w3"])
        ids = run_core("return C.filterItems(p.items,{type:'python'}).map(i=>i.id);", {"items": SAMPLE})
        self.assertEqual(ids, ["p1"])

    def test_filter_by_single_and_multiple_tags(self):
        ids = run_core("return C.filterItems(p.items,{tags:['交互']}).map(i=>i.id);", {"items": SAMPLE})
        self.assertEqual(ids, ["w1", "w2"])
        ids = run_core("return C.filterItems(p.items,{tags:['粒子','交互']}).map(i=>i.id);", {"items": SAMPLE})
        self.assertEqual(ids, ["w1"], "多个标签应按 AND 叠加")

    def test_type_tags_query_and_favorites_stack(self):
        out = run_core(
            "return {"
            " a:C.filterItems(p.items,{type:'web',tags:['交互']}).map(i=>i.id),"
            " b:C.filterItems(p.items,{type:'python',tags:['交互']}).map(i=>i.id),"
            " c:C.filterItems(p.items,{query:'  折射 '}).map(i=>i.id),"
            " d:C.filterItems(p.items,{query:'棱镜',tags:['光学']}).map(i=>i.id),"
            " e:C.filterItems(p.items,{query:'python',type:'python'}).map(i=>i.id),"
            " f:C.filterItems(p.items,{query:'粒子',type:'python'}).map(i=>i.id),"
            " g:C.filterItems(p.items,{favOnly:true,favorites:['p1','w3']}).map(i=>i.id),"
            " h:C.filterItems(p.items,{favOnly:true,favorites:['p1'],type:'web'}).map(i=>i.id),"
            " i:C.filterItems(p.items,{favOnly:true}).map(i=>i.id)"
            "};",
            {"items": SAMPLE},
        )
        self.assertEqual(out["a"], ["w1", "w2"])
        self.assertEqual(out["b"], [])
        self.assertEqual(out["c"], ["w2"])
        self.assertEqual(out["d"], ["w2"])
        self.assertEqual(out["e"], ["p1"], "搜索应覆盖 cmd 字段")
        self.assertEqual(out["f"], [])
        self.assertEqual(out["g"], ["p1", "w3"])
        self.assertEqual(out["h"], [], "只看收藏 + 类型也要叠加")
        self.assertEqual(out["i"], [], "没有任何收藏时只看收藏应为空")

    def test_search_matches_tags_and_url(self):
        out = run_core(
            "return {a:C.filterItems(p.items,{query:'星空'}).map(i=>i.id),"
            " b:C.filterItems(p.items,{query:'WEB/X'}).map(i=>i.id),"
            " c:C.filterItems(p.items,{query:'流体'}).map(i=>i.id)};",
            {"items": SAMPLE},
        )
        self.assertEqual(out, {"a": ["w1"], "b": ["w2"], "c": ["w3"]})

    def test_normalize_query(self):
        out = run_core("return [C.normalizeQuery('  ABC '),C.normalizeQuery(null),C.normalizeQuery(undefined),C.normalizeQuery('   ')];")
        self.assertEqual(out, ["abc", "", "", ""])

    def test_unknown_type_falls_back_to_all(self):
        ids = run_core("return C.filterItems(p.items,{type:'bogus'}).map(i=>i.id);", {"items": SAMPLE})
        self.assertEqual(ids, ["w1", "p1", "w2", "w3"])

    def test_empty_inputs_are_safe(self):
        out = run_core(
            "return {a:C.filterItems(null,{type:'web'}).length,b:C.filterItems(p.items).length,"
            " c:C.filterItems(p.items,{tags:'不是数组',favorites:'也不是数组'}).length};",
            {"items": SAMPLE},
        )
        self.assertEqual(out, {"a": 0, "b": 4, "c": 4})


@unittest.skipUnless(NODE, "需要本机 node 才能执行 assets/gallery-core.js")
class GalleryCoreSortTest(unittest.TestCase):
    def test_default_keeps_catalog_order(self):
        ids = run_core("return C.sortItems(p.items,'default').map(i=>i.id);", {"items": SAMPLE})
        self.assertEqual(ids, ["w1", "p1", "w2", "w3"])

    def test_sort_does_not_mutate_input(self):
        out = run_core(
            "const src=p.items.slice();C.sortItems(src,'title');C.sortItems(src,'type');"
            "return src.map(i=>i.id);",
            {"items": SAMPLE},
        )
        self.assertEqual(out, ["w1", "p1", "w2", "w3"])

    def test_sort_by_title_numeric(self):
        items = [{"id": "a", "title": "作品 10", "type": "web"}, {"id": "b", "title": "作品 2", "type": "web"},
                 {"id": "c", "title": "作品 1", "type": "python"}]
        ids = run_core("return C.sortItems(p.items,'title').map(i=>i.id);", {"items": items})
        self.assertEqual(ids, ["c", "b", "a"], "按名称排序应使用自然数序（2 在 10 前）")

    def test_sort_by_type_groups_web_then_python_stably(self):
        ids = run_core("return C.sortItems(p.items,'type').map(i=>i.id);", {"items": SAMPLE})
        self.assertEqual(ids, ["w1", "w2", "w3", "p1"])

    def test_visible_items_combines_filter_and_sort(self):
        latin = [{"id": "x", "title": "Beta", "type": "web", "tags": ["粒子"]},
                 {"id": "y", "title": "alpha", "type": "web", "tags": ["粒子", "交互"]},
                 {"id": "z", "title": "Gamma", "type": "python", "tags": ["交互"]}]
        out = run_core(
            "return {a:C.visibleItems(p.items,{tags:['粒子'],sort:'type'}).map(i=>i.id),"
            " b:C.visibleItems(p.latin,{tags:['粒子'],sort:'title'}).map(i=>i.id),"
            " c:C.visibleItems(p.items,{type:'python',sort:'title'}).map(i=>i.id),"
            " d:C.visibleItems(p.items,{query:'不存在的东西',sort:'title'}),"
            " e:C.visibleItems(p.latin,{type:'python',sort:'title'}).map(i=>i.id)};",
            {"items": SAMPLE, "latin": latin},
        )
        self.assertEqual(out["a"], ["w1", "w3"])
        self.assertEqual(out["b"], ["y", "x"], "标签筛选后仍按名称排序（alpha 在 Beta 前）")
        self.assertEqual(out["c"], ["p1"])
        self.assertEqual(out["d"], [])
        self.assertEqual(out["e"], ["z"])


@unittest.skipUnless(NODE, "需要本机 node 才能执行 assets/gallery-core.js")
class GalleryCoreTagsTest(unittest.TestCase):
    def test_all_tags_unique_in_catalog_order(self):
        tags = run_core("return C.allTags(p.items);", {"items": SAMPLE})
        self.assertEqual(tags, ["粒子", "星空", "交互", "手绘", "数学", "光学", "流体"])

    def test_tag_counts_count_every_work_once(self):
        rows = run_core("return C.tagCounts(p.items,{});", {"items": SAMPLE})
        self.assertEqual({r["tag"]: r["count"] for r in rows},
                         {"粒子": 2, "星空": 1, "交互": 2, "手绘": 1, "数学": 1, "光学": 1, "流体": 1})
        counts = [r["count"] for r in rows]
        self.assertEqual(counts, sorted(counts, reverse=True), "计数应从多到少排列")

    def test_tag_counts_follow_type_query_and_favorites(self):
        out = run_core(
            "return {a:C.tagCounts(p.items,{type:'python'}).map(r=>r.tag),"
            " b:C.tagCounts(p.items,{query:'棱镜'}).map(r=>r.tag),"
            " c:C.tagCounts(p.items,{favOnly:true,favorites:['w3']}).map(r=>r.tag),"
            " d:C.tagCounts(p.items,{tags:['交互']}).map(r=>r.tag)};",
            {"items": SAMPLE},
        )
        self.assertEqual(sorted(out["a"]), sorted(["数学", "手绘"]))
        self.assertEqual(sorted(out["b"]), sorted(["光学", "交互"]))
        self.assertEqual(sorted(out["c"]), sorted(["流体", "粒子"]))
        self.assertEqual(sorted(out["d"]), sorted(["交互", "光学", "手绘", "数学", "流体", "粒子", "星空"]),
                         "已选标签不应影响候选标签的计数")
        self.assertEqual(len(out["d"]), 7)

    def test_toggle_in_list(self):
        out = run_core(
            "const a=['粒子'];const b=C.toggleInList(a,'交互');const c=C.toggleInList(b,'粒子');"
            "return {a,b,c,d:C.toggleInList(null,'x'),e:C.toggleInList('bad','x')};"
        )
        self.assertEqual(out, {"a": ["粒子"], "b": ["粒子", "交互"], "c": ["交互"], "d": ["x"], "e": ["x"]})

    def test_catalog_tag_vocabulary_is_small_and_clean(self):
        vocab = run_core(
            "const tags=C.allTags(p.items);"
            "return {n:tags.length,tags:tags.filter(t=>typeof t!=='string'||!t.trim()||t!==t.trim())};",
            {"items": SAMPLE},
        )
        self.assertEqual(vocab["tags"], [])
        self.assertLessEqual(vocab["n"], 40)


@unittest.skipUnless(NODE, "需要本机 node 才能执行 assets/gallery-core.js")
class GalleryCoreFavoritesTest(unittest.TestCase):
    def test_parse_fav_store_rejects_garbage(self):
        out = run_core(
            "return {a:C.parseFavStore(null),b:C.parseFavStore(''),c:C.parseFavStore('{坏的'),"
            " d:C.parseFavStore('{}'),e:C.parseFavStore('\"只有字符串\"'),f:C.parseFavStore('42'),"
            " g:C.parseFavStore('[\"p1\",\"p1\",3,\"\",\" w2 \",null,[\"x\"],{\"id\":\"w3\"},\"w2\"]'),"
            " h:C.parseFavStore(['p1','w2'])};"
        )
        self.assertEqual(out["a"], [])
        self.assertEqual(out["b"], [])
        self.assertEqual(out["c"], [])
        self.assertEqual(out["d"], [])
        self.assertEqual(out["e"], [])
        self.assertEqual(out["f"], [])
        self.assertEqual(out["g"], ["p1", " w2 ", "w2"], "只保留非空字符串并去重，顺序不变")
        self.assertEqual(out["h"], [], "非字符串输入不应抛异常")

    def test_serialize_round_trip(self):
        out = run_core(
            "return {a:C.serializeFavStore(['w1','p1','w1','','']),"
            " b:C.serializeFavStore(null),c:C.serializeFavStore('w1'),"
            " d:C.parseFavStore(C.serializeFavStore(['p1','w3']))};"
        )
        self.assertEqual(out["a"], '["w1","p1"]')
        self.assertEqual(out["b"], "[]")
        self.assertEqual(out["c"], "[]")
        self.assertEqual(out["d"], ["p1", "w3"])

    def test_known_favorites_drops_removed_works(self):
        out = run_core(
            "return {a:C.knownFavorites(['p1','ghost','w2','p1'],p.items),"
            " b:C.knownFavorites('p1',p.items),c:C.knownFavorites(null,p.items),"
            " d:C.knownFavorites(['w1'],null),e:C.knownFavorites(['w1'],[])};",
            {"items": SAMPLE},
        )
        self.assertEqual(out["a"], ["p1", "w2"])
        self.assertEqual(out["b"], [])
        self.assertEqual(out["c"], [])
        self.assertEqual(out["d"], [])
        self.assertEqual(out["e"], [])

    def test_local_storage_key_contract_in_index(self):
        html = INDEX_HTML.read_text(encoding="utf-8")
        self.assertIn('"vag.favorites.v1"', html)
        self.assertIn("localStorage", html)
        self.assertIn("try", html, "localStorage 访问必须有降级保护")


@unittest.skipUnless(NODE, "需要本机 node 才能执行 assets/gallery-core.js")
class GalleryCoreHashTest(unittest.TestCase):
    def test_normalize_hash(self):
        out = run_core(
            "return ['#w1','w1','#a%20b','#  w2  ','#%E7%81%AB','','#','#/route','#%2Fabc','#%E7%8','x'].map(h=>C.normalizeHash(h));"
        )
        self.assertEqual(out, ["w1", "w1", "a b", "w2", "火", "", "", "", "", "%E7%8", "x"])

    def test_normalize_hash_handles_non_strings(self):
        out = run_core("return [C.normalizeHash(null),C.normalizeHash(undefined),C.normalizeHash(123)];")
        self.assertEqual(out, ["", "", "123"])

    def test_hash_for_item_round_trips(self):
        out = run_core(
            "return ['w1','a b','激光_mirrors'].map(id=>[C.hashForItem(id),C.normalizeHash(C.hashForItem(id))]);"
        )
        self.assertEqual(out, [["#w1", "w1"], ["#a%20b", "a b"], ["#%E6%BF%80%E5%85%89_mirrors", "激光_mirrors"]])

    def test_find_index_by_id(self):
        out = run_core(
            "return [C.findIndexById(p.items,'w2'),C.findIndexById(p.items,'ghost'),C.findIndexById(null,'w1'),C.findIndexById([],'w1')];",
            {"items": SAMPLE},
        )
        self.assertEqual(out, [2, -1, -1, -1])

    def test_reveal_item_clears_only_blocking_filters(self):
        state = {"type": "python", "tags": ["手绘", "交互"], "query": "棱镜",
                 "favOnly": True, "favorites": ["p1"], "sort": "title"}
        out = run_core(
            "const r=C.revealItem(p.items,p.state,p.items[0]);"
            "return {state:r.state,changed:r.changed,"
            " visible:C.visibleItems(p.items,Object.assign({},r.state,{favorites:r.state.favorites})).map(i=>i.id)};",
            {"items": SAMPLE, "state": state},
        )
        self.assertTrue(out["changed"])
        self.assertEqual(out["state"], {
            "type": "all", "tags": ["交互"], "query": "", "favOnly": False,
            "favorites": ["p1"], "sort": "title",
        })
        self.assertIn("w1", out["visible"])

    def test_reveal_item_keeps_compatible_filters(self):
        state = {"type": "web", "tags": ["交互"], "query": "粒子", "favOnly": True,
                 "favorites": ["w1"], "sort": "type"}
        out = run_core(
            "const r=C.revealItem(p.items,p.state,p.items[0]);return {state:r.state,changed:r.changed};",
            {"items": SAMPLE, "state": state},
        )
        self.assertFalse(out["changed"])
        self.assertEqual(out["state"], state)

    def test_reveal_item_defaults_and_no_mutation(self):
        out = run_core(
            "const item=p.items[2];const r=C.revealItem(p.items,{type:'python',tags:['光学']},item);"
            "return {state:r.state,changed:r.changed,itemTags:item.tags};",
            {"items": SAMPLE},
        )
        self.assertTrue(out["changed"])
        self.assertEqual(out["state"], {"type": "all", "tags": ["光学"], "query": "", "favOnly": False,
                                        "favorites": [], "sort": "default"})
        self.assertEqual(out["itemTags"], ["光学", "交互"])

    def test_has_active_filters(self):
        out = run_core(
            "return [C.hasActiveFilters({}),C.hasActiveFilters({sort:'title'}),C.hasActiveFilters({query:'   '}),"
            " C.hasActiveFilters({type:'all',tags:[],query:''}),C.hasActiveFilters({type:'py'.replace('py','python')}),"
            " C.hasActiveFilters({tags:['光学']}),C.hasActiveFilters({query:'a'}),C.hasActiveFilters({favOnly:true}),C.hasActiveFilters(null)];"
        )
        self.assertEqual(out, [False, False, False, False, True, True, True, True, False])

    def test_empty_state(self):
        out = run_core(
            "return {a:C.emptyState('title'),b:C.emptyState('bogus'),c:C.emptyState(),d:C.emptyState('type')};"
        )
        self.assertEqual(out["a"], {"type": "all", "tags": [], "query": "", "favOnly": False, "sort": "title"})
        self.assertEqual(out["b"], {"type": "all", "tags": [], "query": "", "favOnly": False, "sort": "default"})
        self.assertEqual(out["c"]["sort"], "default")
        self.assertEqual(out["d"]["sort"], "type")

    def test_step_index_wraps(self):
        out = run_core(
            "return [C.stepIndex(0,1,3),C.stepIndex(2,1,3),C.stepIndex(0,-1,3),C.stepIndex(-1,1,3),"
            " C.stepIndex(1,0,3),C.stepIndex(0,1,1),C.stepIndex(0,1,0),C.stepIndex(0,-1,-5),C.stepIndex(4,5,3)];"
        )
        self.assertEqual(out, [1, 0, 2, 0, 1, 0, -1, -1, 0])


class IndexFeaturesTest(unittest.TestCase):
    """首页升级项在源码里必须有对应实现锚点（配合预览实测）。"""

    @classmethod
    def setUpClass(cls):
        cls.html = INDEX_HTML.read_text(encoding="utf-8")
        cls.items = json.loads(re.search(r"const ITEMS = (\[.*?\n\]);", cls.html, re.S).group(1))

    def test_core_module_is_loaded(self):
        self.assertIn('<script src="assets/gallery-core.js"></script>', self.html)

    def test_embedded_catalog_matches_gallery_json(self):
        data = json.loads((ROOT / "gallery.json").read_text(encoding="utf-8"))
        expected = [w["id"] for w in data["web"]] + [p["id"] for p in data["python"]]
        self.assertEqual([it["id"] for it in self.items], expected)
        self.assertEqual(len(self.items), TOTAL_WORKS)
        self.assertEqual(sum(1 for it in self.items if it["type"] == "web"), WEB_WORKS)
        self.assertEqual(sum(1 for it in self.items if it["type"] == "python"), PYTHON_WORKS)

    def test_every_embedded_item_carries_valid_tags(self):
        for it in self.items:
            tags = it.get("tags")
            self.assertIsInstance(tags, list, it["id"])
            self.assertTrue(tags, it["id"])
            self.assertLessEqual(len(tags), 6, it["id"])
            self.assertEqual(len(tags), len(set(tags)), it["id"])
            for t in tags:
                self.assertTrue(isinstance(t, str) and t and t == t.strip(), (it["id"], t))

    def test_tag_filter_ui_anchors(self):
        for needle in ('id="tagbar"', 'id="clearAll"', 'btn.className = "chip"', 'id="resultCount"', "清空",
                       "C.allTags(ITEMS)", "C.tagCounts(ITEMS"):
            self.assertIn(needle, self.html, f"缺少标签筛选锚点 {needle}")

    def test_sort_and_favorites_ui_anchors(self):
        for needle in ('id="sort"', 'id="favOnly"', 'class="empty"', "还没有收藏的作品", "vag.favorites.v1"):
            self.assertIn(needle, self.html, f"缺少排序/收藏锚点 {needle}")
        self.assertIn("C.SORTS.forEach", self.html, "排序选项应由 SORTS 配置生成")
        self.assertIn("sortSelect.value = state.sort", self.html, "切换筛选后排序下拉应保持同步")

    def test_theme_anchors(self):
        self.assertIn("prefers-color-scheme: light", self.html)
        self.assertIn(':root[data-theme="light"]', self.html)
        self.assertIn(':root:not([data-theme="dark"])', self.html)
        self.assertIn("vag.theme.v1", self.html)
        self.assertIn('id="themeBtn"', self.html)

    def test_theme_tertiary_text_meets_aa_contrast_on_backgrounds(self):
        dark = re.search(r":root\s*\{([^}]*)\}", self.html)
        self.assertIsNotNone(dark, "深色主题需有根色板")
        blocks = [dark.group(1)]
        blocks.extend(re.findall(
            r':root(?::not\(\[data-theme="dark"\]\)|\[data-theme="light"\])\s*\{([^}]*)\}', self.html
        ))
        self.assertEqual(len(blocks), 3, "需覆盖深色、系统跟随浅色与手动浅色")

        def luminance(color):
            channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in channels]
            return sum(weight * value for weight, value in zip((0.2126, 0.7152, 0.0722), linear))

        for block in blocks:
            colors = dict(re.findall(r"(--(?:bg|bg-glow|ink-3)):\s*(#[0-9a-fA-F]{6});", block))
            self.assertEqual(set(colors), {"--bg", "--bg-glow", "--ink-3"})
            for background in ("--bg", "--bg-glow"):
                high, low = sorted((luminance(colors["--ink-3"]), luminance(colors[background])), reverse=True)
                self.assertGreaterEqual((high + 0.05) / (low + 0.05), 4.5, background)

    def test_gallery_controls_and_hints_are_in_named_landmarks(self):
        self.assertRegex(
            self.html,
            r'<div class="toolbar" id="toolbar" role="region" aria-label="作品筛选与显示选项">[\s\S]*?id="search"[\s\S]*?id="tagbar"',
        )
        self.assertRegex(
            self.html,
            r'<div class="resultline" role="region" aria-label="作品浏览状态与快捷键">[\s\S]*?class="hintkeys"',
        )

    def test_preview_images_fall_back_when_load_fails(self):
        self.assertIn("onerror=\"this.parentNode.classList.add('noimg')\"", self.html)
        self.assertIn(".thumb.noimg img { display: none; }", self.html)
        self.assertIn('img.onerror = () => media.classList.add("noimg");', self.html)
        self.assertIn(".daily-media.noimg img { display: none; }", self.html)
        self.assertIn('img.onerror = () => modalMedia.classList.add("noimg");', self.html)
        self.assertIn(".modal-media.noimg img.poster { display: none; }", self.html)

    def test_keyboard_and_hash_anchors(self):
        for needle in ('e.key === "/"', '"Escape"', '"ArrowLeft"', '"ArrowRight"', '"Enter"',
                       "hashchange", "popstate", "history.pushState", "history.replaceState", "located"):
            self.assertIn(needle, self.html, f"缺少键盘/哈希锚点 {needle}")

    def test_modal_anchors(self):
        for needle in ('role="dialog"', "aria-modal", "modalFocusables", "stepModal", 'id="modalCopy"',
                       'id="modalPrev"', 'id="modalNext"', 'id="modalFav"', 'id="modalNewTab"',
                       'id="modalRun"', 'classList.add("modal-open")'):
            self.assertIn(needle, self.html, f"缺少详情弹窗锚点 {needle}")

    def test_mobile_and_reduced_motion_anchors(self):
        self.assertIn('name="viewport"', self.html)
        self.assertIn("prefers-reduced-motion: reduce", self.html)
        self.assertIn("overflow-x: auto", self.html)
        self.assertIn("scroll-snap-type", self.html)
        self.assertIn("@media (max-width: 760px)", self.html)
        self.assertIn("@media (max-width: 820px)", self.html)


class NewWorksTest(unittest.TestCase):
    """3 个第 4 轮新作：目录登记、页面基础设施与可访问性要求。"""

    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / "gallery.json").read_text(encoding="utf-8"))
        cls.web = {w["id"]: w for w in cls.data["web"]}
        cls.py = {p["id"]: p for p in cls.data["python"]}
        cls.html = {i: (ROOT / path).read_text(encoding="utf-8") for i, (path, *_rest) in NEW_WORKS.items()}

    def test_new_works_registered(self):
        self.assertEqual(set(self.web) - {"laser_mirrors", "julia_lab", "rain_erosion"},
                         set(self.web) - set(NEW_WORKS), "新作不应改动其它 id")
        for i, (path, title_kw, *_rest) in NEW_WORKS.items():
            self.assertIn(i, self.web, f"gallery.json 缺少 web:{i}")
            self.assertNotIn(i, self.py, "新作 id 与 Python 作品冲突")
            item = self.web[i]
            self.assertEqual(item["type"], "web")
            self.assertEqual(item["url"], path)
            self.assertIn(title_kw, item["title"])
            self.assertTrue(item["desc"].strip())
            self.assertTrue(item.get("icon"))
            self.assertIsInstance(item.get("tags"), list)
            self.assertGreaterEqual(len(item["tags"]), 2)
            self.assertLessEqual(len(item["tags"]), 4)
            self.assertIn("原创", item.get("tag", ""), "新作应标注原创")

    def test_new_works_have_real_thumbnails(self):
        for i in NEW_WORKS:
            item = self.web[i]
            img = item.get("img", "")
            self.assertEqual(img, f"assets/previews/{i}.jpg")
            path = ROOT / img
            self.assertTrue(path.is_file(), f"缩略图缺失: {img}")
            blob = path.read_bytes()
            self.assertGreater(len(blob), 15000, f"缩略图过小，疑似占位图: {img}")
            self.assertEqual(blob[:2], b"\xff\xd8", f"不是合法 JPEG: {img}")

    def test_pages_have_required_infrastructure(self):
        for i, (_path, _kw, ids, keywords) in NEW_WORKS.items():
            html = self.html[i]
            self.assertRegex(html, r"(?i)<meta charset=\"?utf-8\"?", i)
            self.assertIn('name="viewport"', html)
            self.assertIn("<title>", html, i)
            self.assertIn("</html>", html, i)
            self.assertIn('lang="zh-CN"', html, i)
            self.assertIn("shot=1", html, "需要支持 ?shot=1 缩略图模式")
            self.assertIn('classList.add("clean")', html, "shot 模式应隐藏界面")
            self.assertIn("prefers-reduced-motion", html, "需要尊重减弱动态偏好")
            self.assertIn("visibilitychange", html, "页面隐藏时应暂停")
            self.assertIn("document.hidden", html)
            self.assertGreaterEqual(html.count("requestAnimationFrame"), 2, "应有动画主循环")
            self.assertIn("devicePixelRatio", html, "高分屏适配")
            self.assertIn("touch-action: none", html, "触控手势不触发页面滚动")
            self.assertIn("pointerdown", html)
            self.assertIn("pointermove", html)
            for ev in ("pointerup", "pointercancel"):
                self.assertIn(ev, html, i)
            self.assertIn("aria-pressed", html)
            for eid in ids:
                self.assertIn(f'id="{eid}"', html, f"{i} 缺少控件 #{eid}")
            for kw in keywords:
                self.assertIn(kw, html, f"{i} 缺少关键词『{kw}』")

    def test_pages_have_no_placeholders_or_external_assets(self):
        bad = re.compile(r"TODO|FIXME|lorem ipsum|占位|placeholder", re.I)
        for i, html in self.html.items():
            self.assertIsNone(bad.search(html), f"{i} 残留占位/TODO")
            for m in re.finditer(r"""(?:src|href)\s*=\s*["']([^"']+)["']""", html):
                ref = m.group(1)
                self.assertFalse(re.match(r"(?i)https?://|//", ref), f"{i} 引用了外部资源 {ref}")
            self.assertIsNone(re.search(r"<script[^>]+\bsrc\s*=", html), f"{i} 不应引入外部脚本")

    def test_pages_have_parameter_controls_and_reset(self):
        expects = {
            "laser_mirrors": ['type="range"', 'id="reset"', 'id="fresh"', 'id="clear"', 'id="toggle"'],
            "julia_lab": ['type="range"', 'id="reset"', '<select', 'id="toggle"', 'id="preset"'],
            "rain_erosion": ['type="range"', 'id="reset"', 'id="fresh"', 'id="toggle"', 'id="contour"'],
        }
        for i, needles in expects.items():
            for n in needles:
                self.assertIn(n, self.html[i], f"{i} 缺少 {n}")

    def test_pages_are_linked_from_index_and_readme(self):
        index = INDEX_HTML.read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for i, (path, *_rest) in NEW_WORKS.items():
            self.assertIn(f'"{path}"', index)
            self.assertIn(f"`{path}`", readme)
        self.assertIn(f"（共 {TOTAL_WORKS} 个", readme)

    def test_readme_is_in_sync_with_gallery(self):
        from scripts.build_catalog import load_gallery, render_readme

        data = load_gallery()
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertEqual(render_readme(readme, data), readme)


# 第 5 轮新增的 8 张 Python 代表图：必须是真实 JPEG（以 FFD8 开头），且不比旧图小得离谱
NEW_POSTERS = (
    "galaxy_collision", "lorenz_attractor_3d", "neon_mandala", "starry_fireworks",
    "floating_hearts", "sakura_tree", "love_tree", "tesseract_4d",
)
CONTENT_FIELDS = ("intro", "principle", "howto", "learn")


class ContentAndLearnTest(unittest.TestCase):
    """原创内容字段、弹窗展示、学习路径与 learn.html。"""

    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / "gallery.json").read_text(encoding="utf-8"))
        cls.items = cls.data["web"] + cls.data["python"]
        cls.by_id = {it["id"]: it for it in cls.items}
        cls.index = INDEX_HTML.read_text(encoding="utf-8")
        cls.learn = (ROOT / "learn.html").read_text(encoding="utf-8")
        cls.embedded = json.loads(re.search(r"const ITEMS = (\[.*?\n\]);", cls.index, re.S).group(1))

    # ---------- (a) 内容字段 ----------
    def test_catalog_size_unchanged(self):
        self.assertEqual(len(self.data["web"]), WEB_WORKS)
        self.assertEqual(len(self.data["python"]), PYTHON_WORKS)
        self.assertEqual(len(self.items), TOTAL_WORKS)
        self.assertEqual(len(self.by_id), TOTAL_WORKS)

    def test_every_work_has_four_content_fields(self):
        for it in self.items:
            iid = it["id"]
            for key, minimum in (("intro", 50), ("principle", 80), ("howto", 30)):
                value = it.get(key)
                self.assertIsInstance(value, str, f"{iid}.{key}")
                self.assertEqual(value, value.strip(), f"{iid}.{key} 含首尾空白")
                self.assertGreaterEqual(len(value), minimum, f"{iid}.{key} 过短")
                self.assertRegex(value, r"[\u4e00-\u9fff]", f"{iid}.{key} 应为中文")
                self.assertNotRegex(value, r"(?i)\b(TODO|TBD|FIXME|lorem ipsum)\b|\{\{.*?\}\}|待补充|占位", f"{iid}.{key} 像占位文本")
            learn = it.get("learn")
            self.assertIsInstance(learn, list, iid)
            self.assertGreaterEqual(len(learn), 2, iid)
            self.assertLessEqual(len(learn), 5, iid)
            self.assertEqual(len(learn), len(set(learn)), f"{iid}.learn 有重复条目")
            for point in learn:
                self.assertIsInstance(point, str, iid)
                self.assertEqual(point, point.strip(), f"{iid}.learn 条目含首尾空白")
                self.assertGreaterEqual(len(point), 6, f"{iid}.learn 条目过短: {point}")

    def test_content_is_original_not_copied_across_works(self):
        intros = [it["intro"] for it in self.items]
        self.assertEqual(len(intros), len(set(intros)), "intro 出现重复，疑似复制粘贴")
        details = [it["principle"] + it["howto"] + "".join(it["learn"]) for it in self.items]
        self.assertEqual(len(details), len(set(details)), "原理/操作/要点组合出现重复")

    def test_content_fields_are_embedded_in_index(self):
        for it in self.embedded:
            src = self.by_id[it["id"]]
            for key in CONTENT_FIELDS:
                self.assertEqual(it.get(key), src.get(key), f"index.html 内嵌数据缺少或改动了 {it['id']}.{key}")

    # ---------- (b) 弹窗展示 ----------
    def test_modal_renders_four_blocks(self):
        for needle in (
            'id="modalContent"', 'id="modalIntro"', 'id="modalPrinciple"', 'id="modalHowto"', 'id="modalLearn"',
            'id="mcIntroBlock"', 'id="mcPrincipleBlock"', 'id="mcHowtoBlock"', 'id="mcLearnBlock"',
            "function fillContent(it)", "fillContent(it);", "it.intro", "it.principle", "it.howto", "it.learn",
            'id="modalContent"', "modal-content", "mc-block",
        ):
            self.assertIn(needle, self.index, f"缺少弹窗内容锚点 {needle}")
        # 四个板块必须位于弹窗信息栏内、标签之后、事实表之前
        info = self.index.split('<div class="modal-info">', 1)[1].split('<div class="toast"', 1)[0]
        order = [info.index(k) for k in ('id="modalTags"', 'id="modalIntro"', 'id="modalPrinciple"',
                                         'id="modalHowto"', 'id="modalLearn"', 'id="modalFacts"')]
        self.assertEqual(order, sorted(order), "弹窗内容板块顺序不对")
        # 弹窗信息栏本身可滚动，移动端高度受限
        self.assertIn("overflow-y: auto", self.index)
        self.assertIn("@media (max-width: 860px)", self.index)

    # ---------- (c) 学习路径与 learn.html ----------
    def test_paths_cover_every_work_exactly_once(self):
        paths = self.data.get("paths")
        self.assertIsInstance(paths, list)
        self.assertEqual(len(paths), 9)
        steps = [s for p in paths for s in p["steps"]]
        ids = [s["id"] for s in steps]
        self.assertEqual(len(ids), TOTAL_WORKS)
        self.assertEqual(len(ids), len(set(ids)), "有作品被重复收录")
        self.assertCountEqual(ids, list(self.by_id))
        for p in paths:
            for key in ("id", "icon", "title", "level", "summary"):
                self.assertTrue(isinstance(p.get(key), str) and p[key].strip(), f"路径缺少 {key}")
            self.assertRegex(p["id"], r"^[a-z0-9-]+$")
            self.assertGreaterEqual(len(p["steps"]), 5, p["id"])
            for s in p["steps"]:
                self.assertIn(s["id"], self.by_id, f"路径 {p['id']} 引用了不存在的作品 {s['id']}")
                self.assertTrue(isinstance(s["why"], str) and len(s["why"].strip()) >= 8, f"{p['id']}/{s['id']} 说明过短")

    def test_learn_html_is_generated_and_idempotent(self):
        from scripts.build_catalog import render_learn_html

        self.assertEqual(render_learn_html(self.learn, self.data), self.learn)
        self.assertEqual(self.learn.count("<!-- LEARN:START -->"), 1)
        self.assertEqual(self.learn.count("<!-- LEARN:END -->"), 1)

    def test_learn_html_links_every_work_and_each_path(self):
        linked = re.findall(r'href="index\.html#([^"]+)"', self.learn)
        self.assertEqual(len(linked), TOTAL_WORKS)
        self.assertCountEqual(linked, list(self.by_id))
        for p in self.data["paths"]:
            self.assertIn(f'id="path-{p["id"]}"', self.learn)
            self.assertIn(f'href="#path-{p["id"]}"', self.learn)
        # Web 步骤附直接打开链接，Python 步骤给出脚本路径
        web = [it for it in self.data["web"] if it["url"] not in self.learn]
        py = [it for it in self.data["python"] if it["rel"] not in self.learn]
        self.assertEqual(web, [], "learn.html 缺少 Web 作品的直接打开链接")
        self.assertEqual(py, [], "learn.html 缺少 Python 作品脚本路径")
        self.assertNotRegex(self.learn, r"\{\{|\}\}|<!--\s*(TODO|FIXME|占位)")

    def test_learn_html_page_infrastructure(self):
        for needle in (
            'lang="zh-CN"', 'name="viewport"', 'name="color-scheme"', "vag.theme.v1",
            "prefers-color-scheme: light", ':root:not([data-theme="dark"])', ':root[data-theme="light"]',
            "@media (max-width: 760px)", "@media (prefers-reduced-motion: reduce)", ":focus-visible",
            "scroll-padding-top", 'id="themeBtn"', 'href="index.html"', "skip-link", 'class="toc"',
        ):
            self.assertIn(needle, self.learn, f"learn.html 缺少 {needle}")
        self.assertNotIn("http://", self.learn.replace("http://www.w3.org", ""), "learn.html 不应依赖外部资源")
        self.assertNotIn("https://", self.learn, "learn.html 不应依赖外部资源")
        self.assertNotIn("<script src=", self.learn, "learn.html 不应加载外部脚本")

    # ---------- (d) 入口、缩略图与 README ----------
    def test_index_links_to_learn_page(self):
        self.assertIn('href="learn.html"', self.index)
        self.assertIn('id="learnEntry"', self.index)
        self.assertIn('id="learnLink"', self.index)
        # 带 #作品id 进入首页时，定位卡片后同时打开详情弹窗（学习路径点进来即可读四字段）
        self.assertIn("openModal(id, { fromHistory: true })", self.index)

    def test_every_work_has_existing_thumbnail(self):
        for it in self.items:
            img = it.get("img", "")
            self.assertTrue(img, f"{it['id']} 没有缩略图")
            self.assertTrue((ROOT / img).is_file(), f"{it['id']} 缩略图不存在: {img}")

    def test_new_python_posters_are_real_jpegs(self):
        for iid in NEW_POSTERS:
            it = self.by_id[iid]
            self.assertEqual(it["img"], f"assets/previews/{iid}.jpg")
            raw = (ROOT / it["img"]).read_bytes()
            self.assertTrue(raw.startswith(b"\xff\xd8\xff"), f"{iid} 不是 JPEG")
            self.assertTrue(raw.rstrip().endswith(b"\xff\xd9"), f"{iid} JPEG 未正常结束")
            self.assertGreater(len(raw), 12_000, f"{iid} 图片过小，疑似空白")

    def test_readme_mentions_learning_paths(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("[`learn.html`](learn.html)", readme)
        self.assertIn("9 条主题学习路径", readme)


# 第 6 轮新增的 4 件原创 WebGL/Shader 作品
ROUND6_WORKS = {
    "sdf_raymarch": ("web/sdf-raymarch/index.html", "sdf-raymarch", ["sdf-raymarch", "sdf_raymarch"]),
    "terrain_contours": ("web/terrain-contours/index.html", "terrain-contours", ["terrain-contours", "terrain_contours"]),
    "plasma_lamp": ("web/plasma-lamp/index.html", "plasma-lamp", ["plasma-lamp", "plasma_lamp"]),
    "polar_kaleidoscope": ("web/polar-kaleidoscope/index.html", "polar-kaleidoscope", ["polar-kaleidoscope", "polar_kaleidoscope"]),
}


class Round6ShaderWorksTest(unittest.TestCase):
    """第 6 轮：4 件原创 WebGL/Shader 作品、内容字段、学习路径、缩略图与 375px 溢出修复。"""

    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / "gallery.json").read_text(encoding="utf-8"))
        cls.web = {w["id"]: w for w in cls.data["web"]}
        cls.by_id = {it["id"]: it for it in cls.data["web"] + cls.data["python"]}
        cls.index = INDEX_HTML.read_text(encoding="utf-8")
        cls.learn = (ROOT / "learn.html").read_text(encoding="utf-8")
        cls.html = {}
        for iid, (path, _dir, _needles) in ROUND6_WORKS.items():
            page = ROOT / path
            cls.html[iid] = page.read_text(encoding="utf-8") if page.is_file() else ""

    def test_four_new_works_registered_once(self):
        self.assertEqual(len(self.data["web"]), WEB_WORKS)
        self.assertEqual(len(self.data["python"]), PYTHON_WORKS)
        for iid, (path, _dir, _needles) in ROUND6_WORKS.items():
            self.assertIn(iid, self.web, f"gallery.json 缺少 {iid}")
            item = self.web[iid]
            self.assertEqual(item["url"], path)
            self.assertEqual(item["type"], "web")
            self.assertIn("原创", item["tag"])
            self.assertTrue((ROOT / path).is_file(), f"页面不存在: {path}")
            self.assertTrue(item.get("desc", "").strip(), iid)
            self.assertGreaterEqual(len(item.get("tags", [])), 2, iid)

    def test_new_works_have_real_jpeg_thumbnails(self):
        for iid in ROUND6_WORKS:
            item = self.web[iid]
            self.assertEqual(item.get("img"), f"assets/previews/{iid}.jpg")
            blob = (ROOT / item["img"]).read_bytes()
            self.assertEqual(blob[:3], b"\xff\xd8\xff", f"{iid} 不是 JPEG")
            self.assertTrue(blob.rstrip().endswith(b"\xff\xd9"), f"{iid} JPEG 未正常结束")
            self.assertGreater(len(blob), 12_000, f"{iid} 缩略图过小，疑似空白")

    def test_pages_have_shader_work_infrastructure(self):
        common = (
            'name="viewport"', 'lang="zh-CN"', "<title>", "shot=1", "gl=0", "showFallback",
            "prefers-reduced-motion", "visibilitychange", "document.hidden",
            "devicePixelRatio", "dprCap", "touch-action: none",
            "pointerdown", "pointermove", "pointerup", "pointercancel",
            'type="range"', 'id="toggle"', 'id="reset"', 'id="palette"', "aria-pressed",
            'id="fallback"', "WebGL", "requestAnimationFrame", "cancelAnimationFrame",
        )
        for iid, (_path, _dir, _needles) in ROUND6_WORKS.items():
            html = self.html[iid]
            self.assertGreater(len(html), 8000, iid)
            for needle in common:
                self.assertIn(needle, html, f"{iid} 缺少 {needle}")
            # 降级海报指向自己的缩略图，且页面里没有外部资源
            self.assertIn(f"../../assets/previews/{iid}.jpg", html, iid)
            self.assertIsNone(re.search(r"<script[^>]+\bsrc\s*=", html), f"{iid} 不应引入外部脚本")
            for m in re.finditer(r"""(?:src|href)\s*=\s*["']([^"']+)["']""", html):
                ref = m.group(1)
                self.assertFalse(re.match(r"(?i)https?://|//", ref), f"{iid} 引用了外部资源 {ref}")
            self.assertIsNone(re.search(r"TODO|FIXME|lorem ipsum|占位|placeholder", html, re.I), f"{iid} 残留占位")

    def test_pages_controls_have_unique_ids(self):
        for iid, (_path, _dir, _needles) in ROUND6_WORKS.items():
            ids = re.findall(r'\bid="([^"]+)"', self.html[iid])
            self.assertEqual(len(ids), len(set(ids)), f"{iid} 存在重复 id")
            self.assertGreaterEqual(self.html[iid].count('type="range"'), 3, f"{iid} 滑杆少于 3 个")

    def test_new_works_have_content_fields(self):
        for iid in ROUND6_WORKS:
            item = self.web[iid]
            for key, minimum in (("intro", 50), ("principle", 80), ("howto", 30)):
                value = item.get(key, "")
                self.assertIsInstance(value, str, f"{iid}.{key}")
                self.assertEqual(value, value.strip(), f"{iid}.{key}")
                self.assertGreaterEqual(len(value), minimum, f"{iid}.{key} 过短")
                self.assertRegex(value, r"[\u4e00-\u9fff]", f"{iid}.{key} 应为中文")
            learn = item.get("learn")
            self.assertIsInstance(learn, list, iid)
            self.assertTrue(2 <= len(learn) <= 5, iid)
            for point in learn:
                self.assertGreaterEqual(len(point), 6, f"{iid}.learn: {point}")

    def test_new_works_in_learning_paths_once(self):
        paths = self.data["paths"]
        self.assertEqual(len(paths), 9)
        steps = [s for p in paths for s in p["steps"]]
        self.assertEqual(len(steps), TOTAL_WORKS)
        for iid in ROUND6_WORKS:
            hits = [(p["id"], s) for p in paths for s in p["steps"] if s["id"] == iid]
            self.assertEqual(len(hits), 1, f"{iid} 在学习路径中应恰好出现一次")
            self.assertGreaterEqual(len(hits[0][1]["why"].strip()), 8, iid)
            self.assertIn(f'href="index.html#{iid}"', self.learn, f"learn.html 缺少 {iid} 的详情链接")
            self.assertIn(self.web[iid]["url"], self.learn, f"learn.html 缺少 {iid} 的直接打开链接")

    def test_learn_html_counts_updated(self):
        self.assertNotIn("81 件", self.learn, "learn.html 静态文案仍写着 81 件")
        self.assertIn(f"{TOTAL_WORKS} 件作品", self.learn)

    def test_index_embedded_includes_new_works(self):
        embedded = json.loads(re.search(r"const ITEMS = (\[.*?\n\]);", self.index, re.S).group(1))
        by_id = {it["id"]: it for it in embedded}
        self.assertEqual(len(embedded), TOTAL_WORKS)
        for iid in ROUND6_WORKS:
            self.assertIn(iid, by_id)
            self.assertEqual(by_id[iid]["intro"], self.web[iid]["intro"])
            self.assertEqual(by_id[iid]["img"], f"assets/previews/{iid}.jpg")
            self.assertEqual(by_id[iid]["url"], self.web[iid]["url"])

    def test_mobile_overflow_fix_present(self):
        m = re.search(r"@media \(max-width: 760px\) \{(.*?)\n    \}", self.index, re.S)
        self.assertIsNotNone(m, "找不到移动端媒体查询")
        block = m.group(1)
        self.assertRegex(block, r"\.toolbar-inner\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)")
        self.assertRegex(block, r"\.controls\s*\{[^}]*min-width:\s*0")
        self.assertRegex(block, r"\.search-wrap\s*\{[^}]*min-width:\s*0")
        self.assertRegex(block, r"\.segmented\s*\{[^}]*min-width:\s*0[^}]*overflow-x:\s*auto")
        # 桌面端规则不受影响：媒体查询之外仍保留原来的网格定义
        self.assertIn(".toolbar-inner {", self.index.split("@media (max-width: 760px)")[0])


@unittest.skipUnless(NODE, "需要本机 node 才能执行 assets/gallery-core.js")
class GalleryCoreShareDailyTest(unittest.TestCase):
    def test_work_param_parse_and_write(self):
        out = run_core("""
            return {
              a: C.workFromSearch("?foo=1&work=abc%20d"),
              b: C.workFromSearch("?work="),
              c: C.workFromSearch(""),
              d: C.setWorkParam("?foo=1&work=old&bar=2", "new"),
              e: C.setWorkParam("?work=old", ""),
              f: C.setWorkParam("", "x y")
            };""")
        self.assertEqual(out["a"], "abc d")
        self.assertEqual(out["b"], "")
        self.assertEqual(out["c"], "")
        self.assertEqual(out["d"], "?foo=1&bar=2&work=new")
        self.assertEqual(out["e"], "")
        self.assertEqual(out["f"], "?work=x%20y")

    def test_share_url_and_location_compat(self):
        out = run_core("""
            return {
              share: C.shareUrl("/g/index.html", "?a=1", "id_1"),
              clear: C.shareUrl("/g/index.html", "?work=id_1", ""),
              hashFirst: C.itemIdFromLocation("#hashid", "?work=qid"),
              queryOnly: C.itemIdFromLocation("", "?work=qid"),
              empty: C.itemIdFromLocation("#", "")
            };""")
        self.assertEqual(out["share"], "/g/index.html?a=1&work=id_1#id_1")
        self.assertEqual(out["clear"], "/g/index.html")
        self.assertEqual(out["hashFirst"], "hashid")
        self.assertEqual(out["queryOnly"], "qid")
        self.assertEqual(out["empty"], "")

    def test_daily_item_is_deterministic_per_date(self):
        days = ["2026-12-27", "2026-12-28", "2026-12-29", "2027-01-01"]
        out = run_core("""
            return {
              repeated: p.days.map(d => C.dailyItem(p.items, d).id),
              again: p.days.map(d => C.dailyItem(p.items, d).id),
              bad: C.dailyIndex(5, "2026/12/27"),
              zero: C.dailyIndex(0, "2026-12-27"),
              empty: C.dailyItem([], "2026-12-27")
            };""", {"items": SAMPLE, "days": days})
        self.assertEqual(out["repeated"], out["again"])
        self.assertEqual(len(out["repeated"]), len(days))
        self.assertEqual(out["bad"], -1)
        self.assertEqual(out["zero"], -1)
        self.assertIsNone(out["empty"])

    def test_random_item_uses_injected_rng(self):
        out = run_core("""
            return {
              first: C.randomItem(p, () => 0).id,
              last: C.randomItem(p, () => 0.9999).id,
              clamped: C.randomItem(p, () => 1).id,
              empty: C.randomItem([], () => 0.5)
            };""", SAMPLE)
        self.assertEqual(out["first"], "w1")
        self.assertEqual(out["last"], "w3")
        self.assertEqual(out["clamped"], "w3")
        self.assertIsNone(out["empty"])

    def test_index_has_export_share_daily_anchors(self):
        for needle in ('id="modalExport"', "exportCurrentPng", "itemIdFromLocation(location.hash, location.search)",
                       'id="daily"', 'id="randomBtn"', 'id="dailyOpen"', "C.dailyItem(ITEMS", "C.randomItem(ITEMS"):
            self.assertIn(needle, INDEX_HTML.read_text(encoding="utf-8"), f"index.html 缺少 {needle}")


# 第 7 轮新增的 4 件原创「种子复现」Canvas 2D 作品
ROUND7_WORKS = {
    "seed_vines": ("web/seed-vines/index.html", "seed-vines", 20260707, "fractals"),
    "seed_flowfield": ("web/seed-flowfield/index.html", "seed-flowfield", 20260708, "canvas-basics"),
    "seed_constellation": ("web/seed-constellation/index.html", "seed-constellation", 20260709, "physics-chaos"),
    "seed_harmonograph": ("web/seed-harmonograph/index.html", "seed-harmonograph", 20260710, "geometry-symmetry"),
}


class Round7SeedWorksTest(unittest.TestCase):
    """第 7 轮：4 件种子复现作品（种子控件、复现链接、交互、缩略图、内容字段、路径与目录同步）。"""

    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / "gallery.json").read_text(encoding="utf-8"))
        cls.web = {w["id"]: w for w in cls.data["web"]}
        cls.by_id = {it["id"]: it for it in cls.data["web"] + cls.data["python"]}
        cls.index = INDEX_HTML.read_text(encoding="utf-8")
        cls.learn = (ROOT / "learn.html").read_text(encoding="utf-8")
        cls.html = {}
        for iid, (path, _dir, _seed, _path_id) in ROUND7_WORKS.items():
            page = ROOT / path
            cls.html[iid] = page.read_text(encoding="utf-8") if page.is_file() else ""

    def test_four_new_works_registered_once(self):
        self.assertEqual(len(self.data["web"]), WEB_WORKS)
        self.assertEqual(len(self.data["python"]), PYTHON_WORKS)
        ids = [w["id"] for w in self.data["web"]]
        self.assertEqual(len(ids), len(set(ids)), "web 作品 id 出现重复")
        for iid, (path, _dir, _seed, _path_id) in ROUND7_WORKS.items():
            self.assertIn(iid, self.web, f"gallery.json 缺少 {iid}")
            item = self.web[iid]
            self.assertEqual(item["url"], path)
            self.assertEqual(item["type"], "web")
            self.assertIn("原创", item["tag"])
            self.assertTrue((ROOT / path).is_file(), f"页面不存在: {path}")
            self.assertTrue(item.get("desc", "").strip(), iid)
            self.assertGreaterEqual(len(item.get("tags", [])), 2, iid)

    def test_new_works_have_real_jpeg_thumbnails(self):
        for iid in ROUND7_WORKS:
            item = self.web[iid]
            self.assertEqual(item.get("img"), f"assets/previews/{iid}.jpg")
            blob = (ROOT / item["img"]).read_bytes()
            self.assertEqual(blob[:3], b"\xff\xd8\xff", f"{iid} 不是 JPEG")
            self.assertTrue(blob.rstrip().endswith(b"\xff\xd9"), f"{iid} JPEG 未正常结束")
            self.assertGreater(len(blob), 12_000, f"{iid} 缩略图过小，疑似空白")

    def test_pages_have_seed_work_infrastructure(self):
        common = (
            'name="viewport"', 'lang="zh-CN"', "<title>", "shot=1", "shot\"",
            "prefers-reduced-motion", "visibilitychange", "document.hidden",
            "devicePixelRatio", "DPR_CAP", "MAX_PARTICLES", "touch-action: none",
            "pointerdown", "pointermove", "pointerup", "pointercancel",
            'type="range"', 'id="toggle"', 'id="reset"', 'id="palette"', "aria-pressed",
            "requestAnimationFrame", "cancelAnimationFrame", "body.classList.add(\"clean\")",
            "URLSearchParams", "history.replaceState", "navigator.clipboard",
            "normalizeSeed", "hashSeed", "mulberry32", "makeRng", "?seed=",
            'id="seed"', 'id="seedApply"', 'id="randomSeed"', 'id="copySeed"',
            "@media (max-width: 640px)",
        )
        for iid, (_path, _dir, seed, _path_id) in ROUND7_WORKS.items():
            html = self.html[iid]
            self.assertGreater(len(html), 8000, iid)
            for needle in common:
                self.assertIn(needle, html, f"{iid} 缺少 {needle}")
            self.assertIn(f'value="{seed}"', html, f"{iid} 默认种子应为 {seed}")
            self.assertIsNone(re.search(r"<script[^>]+\bsrc\s*=", html), f"{iid} 不应引入外部脚本")
            self.assertIsNone(re.search(r"<link[^>]+\bhref\s*=", html), f"{iid} 不应引入外部样式")
            for m in re.finditer(r"""(?:src|href)\s*=\s*["']([^"']+)["']""", html):
                ref = m.group(1)
                self.assertFalse(re.match(r"(?i)https?://|//", ref), f"{iid} 引用了外部资源 {ref}")
            self.assertIsNone(re.search(r"https?://|//cdn|//unpkg", html), f"{iid} 残留外链")
            self.assertIsNone(re.search(r"TODO|FIXME|lorem ipsum|占位|placeholder", html, re.I), f"{iid} 残留占位")

    def test_pages_controls_have_unique_ids(self):
        for iid in ROUND7_WORKS:
            ids = re.findall(r'\bid="([^"]+)"', self.html[iid])
            self.assertEqual(len(ids), len(set(ids)), f"{iid} 存在重复 id")
            self.assertGreaterEqual(self.html[iid].count('type="range"'), 4, f"{iid} 滑杆少于 4 个")

    def test_new_works_have_content_fields(self):
        for iid in ROUND7_WORKS:
            item = self.web[iid]
            for key, minimum in (("intro", 50), ("principle", 80), ("howto", 30)):
                value = item.get(key, "")
                self.assertIsInstance(value, str, f"{iid}.{key}")
                self.assertEqual(value, value.strip(), f"{iid}.{key}")
                self.assertGreaterEqual(len(value), minimum, f"{iid}.{key} 过短")
                self.assertRegex(value, r"[\u4e00-\u9fff]", f"{iid}.{key} 应为中文")
            learn = item.get("learn")
            self.assertIsInstance(learn, list, iid)
            self.assertTrue(2 <= len(learn) <= 5, iid)
            for point in learn:
                self.assertGreaterEqual(len(point), 6, f"{iid}.learn: {point}")

    def test_new_works_in_learning_paths_once(self):
        paths = self.data["paths"]
        self.assertEqual(len(paths), 9)
        steps = [s for p in paths for s in p["steps"]]
        self.assertEqual(len(steps), TOTAL_WORKS)
        self.assertEqual(len({s["id"] for s in steps}), TOTAL_WORKS, "有作品被重复收录或遗漏")
        for iid, (_path, _dir, _seed, path_id) in ROUND7_WORKS.items():
            hits = [(p["id"], s) for p in paths for s in p["steps"] if s["id"] == iid]
            self.assertEqual(len(hits), 1, f"{iid} 在学习路径中应恰好出现一次")
            self.assertEqual(hits[0][0], path_id, f"{iid} 应落在 {path_id} 路径")
            self.assertGreaterEqual(len(hits[0][1]["why"].strip()), 8, iid)
            self.assertIn(f'href="index.html#{iid}"', self.learn, f"learn.html 缺少 {iid} 的详情链接")
            self.assertIn(self.web[iid]["url"], self.learn, f"learn.html 缺少 {iid} 的直接打开链接")

    def test_learn_html_counts_updated(self):
        self.assertNotIn("81 件", self.learn, "learn.html 静态文案仍写着 81 件")
        self.assertIn(f"{TOTAL_WORKS} 件作品", self.learn)
        self.assertIn(f'data-steps="{TOTAL_WORKS}"', self.learn)

    def test_index_embedded_includes_new_works(self):
        embedded = json.loads(re.search(r"const ITEMS = (\[.*?\n\]);", self.index, re.S).group(1))
        by_id = {it["id"]: it for it in embedded}
        self.assertEqual(len(embedded), TOTAL_WORKS)
        for iid in ROUND7_WORKS:
            self.assertIn(iid, by_id)
            self.assertEqual(by_id[iid]["intro"], self.web[iid]["intro"])
            self.assertEqual(by_id[iid]["img"], f"assets/previews/{iid}.jpg")
            self.assertEqual(by_id[iid]["url"], self.web[iid]["url"])
        self.assertIn(f"全部作品 ({TOTAL_WORKS})", self.index)


# 第 8 轮新增的 4 件原创 Python 桌面动画（Tkinter 单文件零依赖）
ROUND8_WORKS = {
    "magnetic_pendulum": ("python/generative/magnetic_pendulum_tk.py", "physics-chaos", "MAX_PENDULUMS", "🧲"),
    "heat_field": ("python/generative/heat_field_tk.py", "physics-chaos", "MAX_CELLS", "🌡️"),
    "logistic_bifurcation": ("python/generative/logistic_bifurcation_tk.py", "fractals", "MAX_POINTS", "📈"),
    "newton_fractal": ("python/generative/newton_fractal_tk.py", "fractals", "MAX_PIXELS", "❄️"),
}


class Round8PythonWorksTest(unittest.TestCase):
    """第 8 轮：4 件 Python 桌面动画（注册、文件、Tkinter 约定、上限与快捷键、缩略图、内容字段、路径与目录同步）。"""

    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / "gallery.json").read_text(encoding="utf-8"))
        cls.python = {p["id"]: p for p in cls.data["python"]}
        cls.by_id = {it["id"]: it for it in cls.data["web"] + cls.data["python"]}
        cls.index = INDEX_HTML.read_text(encoding="utf-8")
        cls.learn = (ROOT / "learn.html").read_text(encoding="utf-8")
        cls.src = {}
        for iid, (path, _path_id, _cap, _icon) in ROUND8_WORKS.items():
            page = ROOT / path
            cls.src[iid] = page.read_text(encoding="utf-8") if page.is_file() else ""

    def test_four_new_works_registered_once(self):
        self.assertEqual(len(self.data["web"]), WEB_WORKS)
        self.assertEqual(len(self.data["python"]), PYTHON_WORKS)
        ids = [p["id"] for p in self.data["python"]]
        all_ids = [it["id"] for it in self.data["web"] + self.data["python"]]
        self.assertEqual(len(all_ids), len(set(all_ids)), "作品 id 出现重复")
        for iid, (path, _path_id, _cap, icon) in ROUND8_WORKS.items():
            self.assertIn(iid, self.python, f"gallery.json 缺少 {iid}")
            self.assertEqual(ids.count(iid), 1, f"{iid} 重复登记")
            item = self.python[iid]
            self.assertEqual(item["type"], "python")
            self.assertEqual(item["rel"], path)
            self.assertEqual(item["cmd"], f"python {path}")
            self.assertIn("原创", item["tag"])
            self.assertIn("Tkinter", item["tag"])
            self.assertEqual(item.get("icon"), icon)
            self.assertTrue((ROOT / path).is_file(), f"脚本不存在: {path}")
            self.assertTrue(item.get("desc", "").strip(), iid)
            self.assertTrue(2 <= len(item.get("tags", [])) <= 4, iid)
        order = [p["id"] for p in self.data["python"]]
        positions = [order.index(iid) for iid in ROUND8_WORKS]
        self.assertEqual(positions, list(range(positions[0], positions[0] + len(ROUND8_WORKS))),
                         "第 8 轮作品应在 Python 列表中保持连续")

    def test_new_works_have_real_jpeg_thumbnails(self):
        for iid in ROUND8_WORKS:
            item = self.python[iid]
            self.assertEqual(item.get("img"), f"assets/previews/{iid}.jpg")
            blob = (ROOT / item["img"]).read_bytes()
            self.assertEqual(blob[:3], b"\xff\xd8\xff", f"{iid} 不是 JPEG")
            self.assertTrue(blob.rstrip().endswith(b"\xff\xd9"), f"{iid} JPEG 未正常结束")
            self.assertGreater(len(blob), 12_000, f"{iid} 预览图过小，疑似空白")

    def test_scripts_follow_tk_template(self):
        common = (
            "import tkinter as tk", "def run_gui", "root = tk.Tk()", "tk.Scale", "tk.Button",
            "root.after(", "root.bind(\"<space>\"", "root.bind(\"<Escape>\"", "<Button-1>", "<Button-3>",
            "暂停", "重置", "FPS", "MAX_", "def smoke(", "def render_preview(", "def main(",
            "--smoke", "--preview", "--seconds", "argparse", "sys.exit(main())",
        )
        for iid, (_path, _path_id, cap, _icon) in ROUND8_WORKS.items():
            src = self.src[iid]
            self.assertGreater(len(src), 12000, iid)
            for needle in common:
                self.assertIn(needle, src, f"{iid} 缺少 {needle}")
            self.assertIn(cap, src, f"{iid} 缺少上限常量 {cap}")
            # tkinter 必须在 run_gui 内部延迟导入，--smoke / --preview 才能在无 tkinter 的环境里运行
            first_import = src.find("import tkinter")
            self.assertGreater(first_import, src.find("def run_gui"), f"{iid} 的 tkinter 应在 run_gui 内延迟导入")
            self.assertEqual(src.count("import tkinter"), 1, f"{iid} 只应在 run_gui 内导入一次 tkinter")
            self.assertIsNone(re.search(r"^\s*(?:from|import)\s+(?!argparse|math|random|struct|sys|zlib|colorsys|time|tkinter|pathlib|__future__)\w+",
                                        src, re.M), f"{iid} 引入了标准库以外的依赖")
            self.assertIsNone(re.search(r"TODO|FIXME|lorem ipsum|占位|placeholder", src, re.I), f"{iid} 残留占位")
            compile(src, f"{iid}.py", "exec")               # 语法必须能编译

    def test_new_works_have_content_fields(self):
        for iid in ROUND8_WORKS:
            item = self.python[iid]
            for key, minimum in (("intro", 50), ("principle", 80), ("howto", 30)):
                value = item.get(key, "")
                self.assertIsInstance(value, str, f"{iid}.{key}")
                self.assertEqual(value, value.strip(), f"{iid}.{key}")
                self.assertGreaterEqual(len(value), minimum, f"{iid}.{key} 过短")
                self.assertRegex(value, r"[\u4e00-\u9fff]", f"{iid}.{key} 应为中文")
            learn = item.get("learn")
            self.assertIsInstance(learn, list, iid)
            self.assertTrue(2 <= len(learn) <= 5, iid)
            for point in learn:
                self.assertGreaterEqual(len(point), 6, f"{iid}.learn: {point}")

    def test_new_works_in_learning_paths_once(self):
        paths = self.data["paths"]
        self.assertEqual(len(paths), 9)
        steps = [s for p in paths for s in p["steps"]]
        self.assertEqual(len(steps), TOTAL_WORKS)
        self.assertEqual(len({s["id"] for s in steps}), TOTAL_WORKS, "有作品被重复收录或遗漏")
        for iid, (_path, path_id, _cap, _icon) in ROUND8_WORKS.items():
            hits = [(p["id"], s) for p in paths for s in p["steps"] if s["id"] == iid]
            self.assertEqual(len(hits), 1, f"{iid} 在学习路径中应恰好出现一次")
            self.assertEqual(hits[0][0], path_id, f"{iid} 应落在 {path_id} 路径")
            self.assertGreaterEqual(len(hits[0][1]["why"].strip()), 8, iid)
            self.assertIn(f'href="index.html#{iid}"', self.learn, f"learn.html 缺少 {iid} 的详情链接")
            self.assertIn(self.python[iid]["rel"], self.learn, f"learn.html 缺少 {iid} 的脚本路径")
        sizes = {p["id"]: len(p["steps"]) for p in paths}
        self.assertEqual(sizes["fractals"], 10)

    def test_learn_html_counts_updated(self):
        self.assertNotIn("85 件", self.learn, "learn.html 静态文案仍写着 85 件")
        self.assertIn(f"{TOTAL_WORKS} 件作品", self.learn)
        self.assertIn(f'data-steps="{TOTAL_WORKS}"', self.learn)

    def test_index_embedded_includes_new_works(self):
        embedded = json.loads(re.search(r"const ITEMS = (\[.*?\n\]);", self.index, re.S).group(1))
        by_id = {it["id"]: it for it in embedded}
        self.assertEqual(len(embedded), TOTAL_WORKS)
        for iid in ROUND8_WORKS:
            self.assertIn(iid, by_id)
            self.assertEqual(by_id[iid]["intro"], self.python[iid]["intro"])
            self.assertEqual(by_id[iid]["img"], f"assets/previews/{iid}.jpg")
            self.assertEqual(by_id[iid]["cmd"], self.python[iid]["cmd"])
            self.assertEqual(by_id[iid]["type"], "python")
        self.assertIn(f"全部作品 ({TOTAL_WORKS})", self.index)
        self.assertIn(f"🐍 Python 桌面动画 ({PYTHON_WORKS})", self.index)

    def test_readme_lists_new_works(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"（共 {TOTAL_WORKS} 个", readme)
        self.assertIn(f"Python 桌面动画展示（{PYTHON_WORKS} 个", readme)
        for iid, (path, _path_id, _cap, _icon) in ROUND8_WORKS.items():
            self.assertIn(f"`{path}`", readme, f"README 缺少 {iid}")


# 第 9 轮新增的 4 件原创 Web 交互作品（单文件零依赖 Canvas）
ROUND9_WORKS = {
    "spectrum_garden": ("web/spectrum-garden/index.html", "canvas-basics", "🎵"),
    "glyph_tide": ("web/glyph-tide/index.html", "canvas-basics", "🔤"),
    "drift_illusion": ("web/drift-illusion/index.html", "geometry-symmetry", "👁️"),
    "metro_atlas": ("web/metro-atlas/index.html", "algorithms", "🚇"),
}


class Round9WebWorksTest(unittest.TestCase):
    """第 9 轮：音乐可视化 / 文字艺术 / 光学错觉 / 地图生成——注册、模板、缩略图、内容字段、路径与目录同步。"""

    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / "gallery.json").read_text(encoding="utf-8"))
        cls.web = {w["id"]: w for w in cls.data["web"]}
        cls.index = INDEX_HTML.read_text(encoding="utf-8")
        cls.learn = (ROOT / "learn.html").read_text(encoding="utf-8")
        cls.html = {}
        for iid, (path, _path_id, _icon) in ROUND9_WORKS.items():
            page = ROOT / path
            cls.html[iid] = page.read_text(encoding="utf-8") if page.is_file() else ""

    def test_four_new_works_registered_once(self):
        self.assertEqual(len(self.data["web"]), WEB_WORKS)
        self.assertEqual(len(self.data["python"]), PYTHON_WORKS)
        all_ids = [it["id"] for it in self.data["web"] + self.data["python"]]
        self.assertEqual(len(all_ids), TOTAL_WORKS)
        self.assertEqual(len(all_ids), len(set(all_ids)), "作品 id 出现重复")
        for iid, (path, _path_id, icon) in ROUND9_WORKS.items():
            self.assertIn(iid, self.web, f"gallery.json 缺少 {iid}")
            item = self.web[iid]
            self.assertEqual(item["type"], "web")
            self.assertEqual(item["url"], path)
            self.assertIn("原创", item["tag"])
            self.assertEqual(item.get("icon"), icon)
            self.assertTrue((ROOT / path).is_file(), f"页面不存在: {path}")
            self.assertTrue(item.get("desc", "").strip(), iid)
            self.assertTrue(2 <= len(item.get("tags", [])) <= 6, iid)
            dir_files = sorted(p.name for p in (ROOT / path).parent.iterdir())
            self.assertEqual(dir_files, ["index.html"], f"{iid} 应为单文件作品")
        order = [w["id"] for w in self.data["web"]]
        self.assertEqual(order[-4:], list(ROUND9_WORKS), "4 件新作应追加在 web 列表末尾")

    def test_new_works_have_real_jpeg_thumbnails(self):
        for iid in ROUND9_WORKS:
            item = self.web[iid]
            self.assertEqual(item.get("img"), f"assets/previews/{iid}.jpg")
            blob = (ROOT / item["img"]).read_bytes()
            self.assertEqual(blob[:3], b"\xff\xd8\xff", f"{iid} 不是 JPEG")
            self.assertTrue(blob.rstrip().endswith(b"\xff\xd9"), f"{iid} JPEG 未正常结束")
            self.assertGreater(len(blob), 12_000, f"{iid} 缩略图过小，疑似空白")

    def test_pages_follow_web_template(self):
        common = (
            'name="viewport"', 'lang="zh-CN"', "<title>", "shot=1", "shot\"",
            "prefers-reduced-motion", "visibilitychange", "document.hidden",
            "devicePixelRatio", "DPR_CAP", "MAX_PARTICLES", "touch-action: none",
            "pointerdown", "pointermove", "pointerup", "pointercancel",
            'type="range"', 'id="toggle"', 'id="reset"', 'id="palette"', "aria-pressed",
            "requestAnimationFrame", "cancelAnimationFrame", "body.classList.add(\"clean\")",
            "URLSearchParams", "history.replaceState", "navigator.clipboard",
            "normalizeSeed", "hashSeed", "mulberry32", "makeRng", "?seed=",
            'id="seed"', 'id="seedApply"', 'id="randomSeed"', 'id="copySeed"',
            "@media (max-width: 640px)", "暂停", "重置",
        )
        for iid, (_path, _path_id, _icon) in ROUND9_WORKS.items():
            html = self.html[iid]
            self.assertGreater(len(html), 18000, iid)
            for needle in common:
                self.assertIn(needle, html, f"{iid} 缺少 {needle}")
            # 单文件零依赖：不引入外部脚本、样式或图片
            self.assertIsNone(re.search(r"<script[^>]+\bsrc\s*=", html), f"{iid} 不应引入外部脚本")
            self.assertIsNone(re.search(r"<link[^>]+\bhref\s*=", html), f"{iid} 不应引入外部样式")
            self.assertIsNone(re.search(r"https?://|//cdn|//unpkg", html), f"{iid} 残留外链")
            self.assertIsNone(re.search(r"TODO|FIXME|lorem ipsum|占位|placeholder", html, re.I), f"{iid} 残留占位")
            ids = re.findall(r'\bid="([^"]+)"', html)
            self.assertEqual(len(ids), len(set(ids)), f"{iid} 存在重复 id")
            self.assertGreaterEqual(html.count('type="range"'), 3, f"{iid} 滑杆少于 3 个")

    def test_new_works_have_content_fields(self):
        for iid in ROUND9_WORKS:
            item = self.web[iid]
            for key, minimum in (("intro", 50), ("principle", 80), ("howto", 30)):
                value = item.get(key, "")
                self.assertIsInstance(value, str, f"{iid}.{key}")
                self.assertEqual(value, value.strip(), f"{iid}.{key}")
                self.assertGreaterEqual(len(value), minimum, f"{iid}.{key} 过短")
                self.assertRegex(value, r"[\u4e00-\u9fff]", f"{iid}.{key} 应为中文")
            learn = item.get("learn")
            self.assertIsInstance(learn, list, iid)
            self.assertTrue(2 <= len(learn) <= 5, iid)
            for point in learn:
                self.assertGreaterEqual(len(point), 6, f"{iid}.learn: {point}")

    def test_new_works_in_learning_paths_once(self):
        paths = self.data["paths"]
        self.assertEqual(len(paths), 9)
        steps = [s for p in paths for s in p["steps"]]
        self.assertEqual(len(steps), TOTAL_WORKS)
        self.assertEqual(len({s["id"] for s in steps}), TOTAL_WORKS, "有作品被重复收录或遗漏")
        for iid, (_path, path_id, _icon) in ROUND9_WORKS.items():
            hits = [(p["id"], s) for p in paths for s in p["steps"] if s["id"] == iid]
            self.assertEqual(len(hits), 1, f"{iid} 在学习路径中应恰好出现一次")
            self.assertEqual(hits[0][0], path_id, f"{iid} 应落在 {path_id} 路径")
            self.assertGreaterEqual(len(hits[0][1]["why"].strip()), 8, iid)
            self.assertIn(f'href="index.html#{iid}"', self.learn, f"learn.html 缺少 {iid} 的详情链接")
            self.assertIn(self.web[iid]["url"], self.learn, f"learn.html 缺少 {iid} 的直接打开链接")

    def test_pages_listed_in_index_readme_and_learn(self):
        embedded = json.loads(re.search(r"const ITEMS = (\[.*?\n\]);", self.index, re.S).group(1))
        by_id = {it["id"]: it for it in embedded}
        self.assertEqual(len(embedded), TOTAL_WORKS)
        for iid in ROUND9_WORKS:
            self.assertIn(iid, by_id)
            self.assertEqual(by_id[iid]["intro"], self.web[iid]["intro"])
            self.assertEqual(by_id[iid]["url"], self.web[iid]["url"])
            self.assertEqual(by_id[iid]["img"], f"assets/previews/{iid}.jpg")
        self.assertIn(f"全部作品 ({TOTAL_WORKS})", self.index)
        self.assertIn(f"🌐 Web 在线交互 ({WEB_WORKS})", self.index)
        self.assertIn(f"🐍 Python 桌面动画 ({PYTHON_WORKS})", self.index)
        self.assertNotIn("89 件", self.learn, "learn.html 静态文案仍写着 89 件")
        self.assertIn(f"{TOTAL_WORKS} 件作品", self.learn)
        self.assertIn(f'data-steps="{TOTAL_WORKS}"', self.learn)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"（共 {TOTAL_WORKS} 个", readme)
        self.assertIn(f"Python 桌面动画展示（{PYTHON_WORKS} 个", readme)
        for iid, (path, _path_id, _icon) in ROUND9_WORKS.items():
            self.assertIn(f"`{path}`", readme, f"README 缺少 {iid}")


ROUND10_WORKS = {
    "penrose_pentagrid": ("python/generative/penrose_pentagrid_tk.py", "geometry-symmetry", "MAX_TILES", "🔷"),
    "delaunay_mesh": ("python/generative/delaunay_mesh_tk.py", "algorithms", "MAX_POINTS", "🔺"),
    "forest_fire": ("python/generative/forest_fire_tk.py", "life-selforg", "MAX_CELLS", "🔥"),
    "three_body_dance": ("python/generative/three_body_dance_tk.py", "physics-chaos", "MAX_TRAIL", "🪐"),
}


class Round10PythonWorksTest(unittest.TestCase):
    """第 10 轮：四件标准库 Tkinter 作品、数值冒烟、预览、内容与路径登记。"""

    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / "gallery.json").read_text(encoding="utf-8"))
        cls.python = {item["id"]: item for item in cls.data["python"]}
        cls.by_id = {item["id"]: item for item in cls.data["web"] + cls.data["python"]}
        cls.index = INDEX_HTML.read_text(encoding="utf-8")
        cls.learn = (ROOT / "learn.html").read_text(encoding="utf-8")
        cls.sources = {
            iid: (ROOT / path).read_text(encoding="utf-8")
            for iid, (path, _path_id, _cap, _icon) in ROUND10_WORKS.items()
        }

    def test_four_python_works_are_registered_once_and_appended(self):
        ids = [item["id"] for item in self.data["python"]]
        all_ids = [item["id"] for item in self.data["web"] + self.data["python"]]
        self.assertEqual(len(all_ids), len(set(all_ids)), "作品 id 出现重复")
        self.assertEqual(ids[-4:], list(ROUND10_WORKS), "四件新作应追加在 Python 列表末尾")
        for iid, (path, _path_id, _cap, icon) in ROUND10_WORKS.items():
            item = self.python[iid]
            self.assertEqual(item["type"], "python")
            self.assertEqual(item["rel"], path)
            self.assertEqual(item["cmd"], f"python {path}")
            self.assertIn("原创", item["tag"])
            self.assertIn("Tkinter", item["tag"])
            self.assertEqual(item["icon"], icon)
            self.assertEqual(item["img"], f"assets/previews/{iid}.jpg")
            self.assertTrue((ROOT / path).is_file(), f"脚本不存在: {path}")
            self.assertTrue(2 <= len(item["tags"]) <= 4, iid)

    def test_four_previews_are_real_jpegs(self):
        for iid in ROUND10_WORKS:
            blob = (ROOT / "assets" / "previews" / f"{iid}.jpg").read_bytes()
            self.assertGreater(len(blob), 12_000, f"{iid} 缩略图过小")
            self.assertTrue(blob.startswith(b"\xff\xd8\xff"), f"{iid} 不是 JPEG")
            self.assertTrue(blob.endswith(b"\xff\xd9"), f"{iid} JPEG 未正常结束")

    def test_scripts_use_only_standard_library_and_share_tk_controls(self):
        common = ("import tkinter as tk", "def run_gui", "root = tk.Tk()", "tk.Button",
                  "def smoke(", "def render_preview(", "def main(", "--smoke", "--preview",
                  'root.bind("<space>"', 'root.bind("<Escape>"', "sys.exit(main())")
        third_party = re.compile(
            r"^\s*(?:from|import)\s+(?!argparse|math|random|sys|tkinter|pathlib|__future__)\w+",
            re.M,
        )
        for iid, (_path, _path_id, cap, _icon) in ROUND10_WORKS.items():
            src = self.sources[iid]
            self.assertGreater(len(src), 6500, iid)
            for needle in common:
                self.assertIn(needle, src, f"{iid} 缺少 {needle}")
            self.assertIn(cap, src, f"{iid} 缺少上限常量 {cap}")
            first_tk = src.find("import tkinter as tk")
            self.assertGreater(first_tk, src.find("def run_gui"), f"{iid} 应延迟导入 Tkinter")
            self.assertEqual(src.count("import tkinter as tk"), 1, iid)
            self.assertIsNone(third_party.search(src), f"{iid} 引入了标准库以外的依赖")
            self.assertIsNone(re.search(r"TODO|FIXME|lorem ipsum|占位|placeholder", src, re.I), iid)
            compile(src, f"{iid}.py", "exec")

    def test_all_four_headless_smoke_commands_pass(self):
        for iid, (path, _path_id, _cap, _icon) in ROUND10_WORKS.items():
            proc = subprocess.run(
                [sys.executable, str(ROOT / path), "--smoke"],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=45, check=False,
            )
            self.assertEqual(proc.returncode, 0, f"{iid} smoke 失败:\n{proc.stdout}\n{proc.stderr}")
            self.assertIn("smoke OK", proc.stdout, iid)

    def test_preview_commands_render_valid_svg(self):
        with tempfile.TemporaryDirectory() as temp:
            for iid, (path, _path_id, _cap, _icon) in ROUND10_WORKS.items():
                target = Path(temp) / f"{iid}.svg"
                proc = subprocess.run(
                    [sys.executable, str(ROOT / path), "--preview", str(target)],
                    cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=45, check=False,
                )
                self.assertEqual(proc.returncode, 0, f"{iid} preview 失败:\n{proc.stdout}\n{proc.stderr}")
                svg = target.read_text(encoding="utf-8")
                self.assertIn('<svg xmlns="http://www.w3.org/2000/svg"', svg, iid)
                self.assertGreater(len(svg), 20_000, iid)

    def test_content_fields_are_complete_and_unique(self):
        for iid in ROUND10_WORKS:
            item = self.python[iid]
            for key, minimum in (("intro", 50), ("principle", 80), ("howto", 30)):
                value = item.get(key, "")
                self.assertEqual(value, value.strip(), f"{iid}.{key}")
                self.assertGreaterEqual(len(value), minimum, f"{iid}.{key} 过短")
                self.assertRegex(value, r"[\u4e00-\u9fff]", f"{iid}.{key} 应为中文")
            self.assertTrue(2 <= len(item["learn"]) <= 5, iid)
        intros = [self.python[iid]["intro"] for iid in ROUND10_WORKS]
        self.assertEqual(len(intros), len(set(intros)), "新作介绍出现重复")

    def test_each_work_is_in_its_learning_path_and_generated_pages(self):
        paths = self.data["paths"]
        steps = [step for path in paths for step in path["steps"]]
        self.assertEqual(len(steps), TOTAL_WORKS)
        self.assertEqual(len({step["id"] for step in steps}), TOTAL_WORKS)
        embedded = json.loads(re.search(r"const ITEMS = (\[.*?\n\]);", self.index, re.S).group(1))
        embedded_by_id = {item["id"]: item for item in embedded}
        for iid, (path, path_id, _cap, _icon) in ROUND10_WORKS.items():
            matches = [(p["id"], step) for p in paths for step in p["steps"] if step["id"] == iid]
            self.assertEqual(len(matches), 1, f"{iid} 应恰好进入一条路径")
            self.assertEqual(matches[0][0], path_id, iid)
            self.assertGreaterEqual(len(matches[0][1]["why"].strip()), 8, iid)
            item = self.python[iid]
            self.assertEqual(embedded_by_id[iid]["cmd"], item["cmd"])
            self.assertEqual(embedded_by_id[iid]["img"], item["img"])
            self.assertIn(item["rel"], self.learn)
            self.assertIn(f'href="index.html#{iid}"', self.learn)
            self.assertIn(f"`{path}`", (ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertIn(f"全部作品 ({TOTAL_WORKS})", self.index)
        self.assertIn(f"🐍 Python 桌面动画 ({PYTHON_WORKS})", self.index)
        self.assertIn(f'data-steps="{TOTAL_WORKS}"', self.learn)


if __name__ == "__main__":
    unittest.main()
