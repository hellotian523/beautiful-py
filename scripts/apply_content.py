#!/usr/bin/env python3
"""把第 5–9 轮原创内容与学习路径写回 gallery.json。

内容按主题拆在 content_a.py … content_m.py；路径数据在 learn_paths.py。
本脚本只补写字段，不增删作品、不改 id。重复运行是幂等的。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import (  # noqa: E402
    content_a, content_b, content_c, content_d, content_e,
    content_f, content_g, content_h, content_i, content_j, content_k, content_l, content_m,
)
from scripts.learn_paths import PATHS  # noqa: E402

GALLERY_JSON = ROOT / "gallery.json"
MODULES = (content_a, content_b, content_c, content_d, content_e, content_f, content_g, content_h, content_i, content_j, content_k, content_l, content_m)


def merged_content() -> dict[str, dict]:
    merged: dict[str, dict] = {}
    for mod in MODULES:
        for iid, body in mod.CONTENT.items():
            if iid in merged:
                raise SystemExit(f"内容 id 重复: {iid}")
            merged[iid] = body
    return merged


def apply(data: dict) -> dict:
    content = merged_content()
    ids = [item["id"] for item in data.get("web", []) + data.get("python", [])]
    missing = [i for i in ids if i not in content]
    extra = [i for i in content if i not in ids]
    if missing or extra:
        raise SystemExit(f"内容与 gallery.json 不一致：缺少 {missing}，多余 {extra}")
    for item in data.get("web", []) + data.get("python", []):
        body = content[item["id"]]
        for key in ("intro", "principle", "howto", "learn"):
            item[key] = body[key]
    path_ids = [sid for p in PATHS for sid, _ in p["steps"]]
    if len(path_ids) != len(set(path_ids)):
        raise SystemExit("学习路径中有作品被重复收录")
    if set(path_ids) != set(ids):
        raise SystemExit(f"学习路径未完整覆盖作品：缺少 {sorted(set(ids) - set(path_ids))}，多余 {sorted(set(path_ids) - set(ids))}")
    data["paths"] = [
        {
            "id": p["id"],
            "icon": p["icon"],
            "title": p["title"],
            "level": p["level"],
            "summary": p["summary"],
            "steps": [{"id": sid, "why": why} for sid, why in p["steps"]],
        }
        for p in PATHS
    ]
    return data


def main() -> int:
    data = json.loads(GALLERY_JSON.read_text(encoding="utf-8"))
    apply(data)
    GALLERY_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    n = len(data["web"]) + len(data["python"])
    print(f"✓ 已写回 {n} 条作品的内容字段与 {len(data['paths'])} 条学习路径到 gallery.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
