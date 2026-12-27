#!/usr/bin/env python3
"""康威生命游戏 · 可点击编辑的元胞自动机（Tkinter）。

规则
----
每个格子只有“生 / 死”两种状态，下一代由周围 8 个邻居决定：
  · 活细胞邻居 < 2 → 孤独而死；邻居 = 2 或 3 → 继续存活；邻居 > 3 → 拥挤而死；
  · 死细胞恰好有 3 个活邻居 → 繁殖为活细胞。
看似简单的四条规则能演化出滑翔机、脉冲星、滑翔机枪等复杂结构。

操作
----
    python life_game_tk.py                 # 打开窗口（Tkinter）
    python life_game_tk.py --smoke         # 无头冒烟：跑纯逻辑后退出
    python life_game_tk.py --preview out.png    # 离屏渲染代表图（滑翔机枪演化 140 代）

窗口里：左键点击 / 拖动可切换格子生死；顶部按钮切换预设图案、开始/暂停、单步、随机、清空；
滑杆调「速度（代/秒）」与「格子大小」；空格暂停，R 重置，Esc 退出。
"""
from __future__ import annotations

import argparse
import math
import random
import struct
import sys
import zlib
from pathlib import Path

MAX_CELLS = 6000          # 活细胞上限，防止图案爆炸拖慢界面
Cell = tuple[int, int]


# ====================================================================
#  纯逻辑：规则、图案解析与预设
# ====================================================================
def step(cells: set[Cell]) -> set[Cell]:
    """推演一代（无限大网格，无边界）。"""
    counts: dict[Cell, int] = {}
    for x, y in cells:
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx or dy:
                    key = (x + dx, y + dy)
                    counts[key] = counts.get(key, 0) + 1
    return {c for c, n in counts.items() if n == 3 or (n == 2 and c in cells)}


def neighbors(cell: Cell) -> list[Cell]:
    x, y = cell
    return [(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]


def parse_rle(pattern: str, ox: int = 0, oy: int = 0) -> set[Cell]:
    """解析简写 RLE（b=死 o=活 $=换行 !=结束，可带重复次数），原点放在 (ox, oy)。"""
    cells: set[Cell] = set()
    x = y = 0
    num = 0
    for ch in pattern.strip():
        if ch.isdigit():
            num = num * 10 + int(ch)
            continue
        run = num or 1
        num = 0
        if ch in "bB.":
            x += run
        elif ch in "oO":
            for k in range(run):
                cells.add((ox + x + k, oy + y))
            x += run
        elif ch == "$":
            y += run
            x = 0
        elif ch == "!":
            break
    return cells


def parse_rows(rows: list[str], ox: int = 0, oy: int = 0) -> set[Cell]:
    return {(ox + x, oy + y) for y, row in enumerate(rows) for x, ch in enumerate(row) if ch in "Oo#1*"}


PATTERNS: dict[str, str] = {
    "glider": "bo$2bo$3o!",
    "lwss": "bo2bo$o$o3bo$4o!",
    "pulsar": "\n".join([
        "..OOO...OOO..",
        ".............",
        "O....O.O....O",
        "O....O.O....O",
        "O....O.O....O",
        "..OOO...OOO..",
        ".............",
        "..OOO...OOO..",
        "O....O.O....O",
        "O....O.O....O",
        "O....O.O....O",
        ".............",
        "..OOO...OOO..",
    ]),
    "gun": "24bo$22bobo$12b2o6b2o12b2o$11bo3bo4b2o12b2o$2o8bo5bo3b2o$2o8bo3bob2o4bobo$10bo5bo7bo$11bo3bo$12b2o!",
    "acorn": "\n".join([".O.....", "...O...", "OO..OOO"]),
}
PATTERN_NAMES = {
    "glider": "滑翔机", "lwss": "轻型飞船", "pulsar": "脉冲星",
    "gun": "滑翔机枪", "acorn": "橡果", "random": "随机",
}


def load_pattern(name: str, cols: int, rows: int, rng: random.Random | None = None,
                 density: float = 0.28) -> set[Cell]:
    """把预设图案放到网格中央（超出边界的部分裁掉）。"""
    rng = rng or random.Random()
    if name == "random":
        return {(x, y) for y in range(rows) for x in range(cols) if rng.random() < density}
    if name not in PATTERNS:
        raise ValueError(f"未知图案: {name}")
    raw = parse_rows(PATTERNS[name].split("\n")) if "\n" in PATTERNS[name] else parse_rle(PATTERNS[name])
    w = max(x for x, _ in raw) + 1
    h = max(y for _, y in raw) + 1
    ox, oy = max(0, (cols - w) // 2), max(0, (rows - h) // 2)
    return {(x + ox, y + oy) for x, y in raw if x + ox < cols and y + oy < rows}


def clip(cells: set[Cell], cols: int, rows: int) -> set[Cell]:
    return {(x, y) for x, y in cells if 0 <= x < cols and 0 <= y < rows}


def advance_ages(cells: set[Cell], ages: dict[Cell, int], cols: int, rows: int) -> tuple[set[Cell], dict[Cell, int]]:
    """推演一代并维护“年龄”（刚出生的为 1，越老越大），用于上色。"""
    nxt = clip(step(cells), cols, rows)
    new_ages = {c: (ages.get(c, 0) + 1 if c in cells else 1) for c in nxt}
    return nxt, new_ages


def simulate(cells: set[Cell], generations: int, cols: int, rows: int) -> list[int]:
    """连续推演若干代（带边界裁剪），返回每一代的存活数量。"""
    history = []
    cur = clip(set(cells), cols, rows)
    for _ in range(generations):
        cur = clip(step(cur), cols, rows)
        history.append(len(cur))
    return history


def toggle(cells: set[Cell], cell: Cell) -> set[Cell]:
    """点击编辑：活变死、死变活（返回新集合，不修改入参）。"""
    out = set(cells)
    if cell in out:
        out.remove(cell)
    else:
        out.add(cell)
    return out


# ====================================================================
#  离屏绘制（纯 Python 写 PNG）
# ====================================================================
def _png_bytes(w: int, h: int, rgb: bytearray) -> bytes:
    stride = w * 3
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw.extend(rgb[y * stride:(y + 1) * stride])

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")


class Raster:
    def __init__(self, w: int, h: int, top=(9, 12, 28), bottom=(3, 4, 10)):
        self.w, self.h = w, h
        self.buf = bytearray(w * h * 3)
        for y in range(h):
            t = y / max(1, h - 1)
            row = bytes(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)) * w
            self.buf[y * w * 3:(y + 1) * w * 3] = row

    def add(self, x: int, y: int, col, a: float = 1.0) -> None:
        if 0 <= x < self.w and 0 <= y < self.h and a > 0:
            i = (y * self.w + x) * 3
            b = self.buf
            b[i] = min(255, int(b[i] + col[0] * a))
            b[i + 1] = min(255, int(b[i + 1] + col[1] * a))
            b[i + 2] = min(255, int(b[i + 2] + col[2] * a))

    def glow(self, cx: float, cy: float, rad: float, col, a: float = 1.0) -> None:
        r2 = rad * rad
        for y in range(max(0, int(cy - rad)), min(self.h - 1, int(cy + rad)) + 1):
            dy = y - cy
            for x in range(max(0, int(cx - rad)), min(self.w - 1, int(cx + rad)) + 1):
                d2 = (x - cx) ** 2 + dy * dy
                if d2 <= r2:
                    self.add(x, y, col, (1.0 - math.sqrt(d2) / rad) ** 2 * a)

    def fill_rect(self, x0: int, y0: int, x1: int, y1: int, col, a: float = 1.0) -> None:
        for y in range(max(0, y0), min(self.h - 1, y1) + 1):
            for x in range(max(0, x0), min(self.w - 1, x1) + 1):
                self.add(x, y, col, a)

    def save_png(self, path: str | Path) -> None:
        Path(path).write_bytes(_png_bytes(self.w, self.h, self.buf))


def age_color(age: int) -> tuple[int, int, int]:
    """年龄 → 颜色：新生细胞亮青，稳定细胞过渡到琥珀金。"""
    t = min(1.0, (age - 1) / 14.0)
    return (int(110 + 150 * t), int(240 - 55 * t), int(255 - 220 * t))


def render_preview(path: str | Path, w: int = 960, h: int = 600, pattern: str = "gun",
                   generations: int = 150) -> None:
    """离屏渲染：把预设图案在 80×50 网格上推演若干代，画出带光晕的细胞群。"""
    cols, rows = 80, 50
    cw, ch = w / cols, h / rows
    cells = load_pattern(pattern, cols, rows)
    ages: dict[Cell, int] = {c: 1 for c in cells}
    for _ in range(generations):
        cells, ages = advance_ages(cells, ages, cols, rows)
    img = Raster(w, h, (10, 14, 34), (3, 4, 12))
    # 细网格线
    for gx in range(0, cols + 1, 2):
        img.fill_rect(int(gx * cw), 0, int(gx * cw), h - 1, (16, 22, 48), 0.55)
    for gy in range(0, rows + 1, 2):
        img.fill_rect(0, int(gy * ch), w - 1, int(gy * ch), (16, 22, 48), 0.55)
    for (x, y) in cells:
        col = age_color(ages.get((x, y), 1))
        cx, cy = (x + 0.5) * cw, (y + 0.5) * ch
        img.glow(cx, cy, max(7.0, cw * 0.75), col, 0.34)
        pad = max(1, int(cw * 0.13))
        img.fill_rect(int(x * cw) + pad, int(y * ch) + pad, int((x + 1) * cw) - pad, int((y + 1) * ch) - pad, col, 0.95)
        img.fill_rect(int(x * cw) + pad, int(y * ch) + pad, int(x * cw) + pad + max(1, int((cw - 2 * pad) * 0.45)),
                      int(y * ch) + pad + max(1, int((ch - 2 * pad) * 0.25)), (255, 255, 255), 0.35)
    img.save_png(path)


# ====================================================================
#  Tkinter 界面
# ====================================================================
def run_gui() -> None:
    import tkinter as tk

    BG, PANEL, TXT, MUTED, ACCENT = "#060915", "#0e1330", "#e8ecff", "#8d97c4", "#7dd3fc"
    W, H, BAR = 1000, 620, 66
    rng = random.Random()
    root = tk.Tk()
    root.title("康威生命游戏 · Conway's Game of Life")
    root.configure(bg=BG)
    root.resizable(False, False)
    canvas = tk.Canvas(root, width=W, height=H - BAR, bg=BG, highlightthickness=0)
    canvas.pack(side="top", fill="both", expand=True)

    st = {"cells": set(), "ages": {}, "gen": 0, "running": True, "speed": 10, "cell": 10,
          "cols": (W - 20) // 10, "rows": (H - BAR - 20) // 10, "pattern": "gun", "clock": 0.0}

    def apply_pattern(name: str) -> None:
        st["pattern"] = name
        cells = clip(load_pattern(name, st["cols"], st["rows"], rng), st["cols"], st["rows"])
        st.update(cells=cells, ages={c: 1 for c in cells}, gen=0, clock=0.0)

    def resize_grid(px: int) -> None:
        st["cell"] = px
        st["cols"], st["rows"] = (W - 20) // px, (H - BAR - 20) // px
        apply_pattern(st["pattern"])

    # ---------------- 底部控制条 ----------------
    bar = tk.Frame(root, bg=PANEL)
    bar.pack(side="bottom", fill="x")
    btn_style = dict(relief="flat", cursor="hand2", bg="#1b2350", fg=TXT, activebackground=ACCENT,
                     font=("TkDefaultFont", 10), padx=9, pady=4)

    def button(text: str, cmd, side="left", **kw) -> tk.Button:
        b = tk.Button(bar, text=text, command=cmd, **dict(btn_style, **kw))
        b.pack(side=side, padx=3, pady=10)
        return b

    for key in ("gun", "pulsar", "glider", "lwss", "acorn", "random"):
        button(PATTERN_NAMES[key], lambda k=key: apply_pattern(k))

    def toggle_run() -> None:
        st["running"] = not st["running"]
        run_btn.configure(text="暂停" if st["running"] else "继续")

    def single() -> None:
        st["running"] = False
        run_btn.configure(text="继续")
        do_step()

    run_btn = button("暂停", toggle_run, side="right")
    button("单步", single, side="right")
    button("清空", lambda: st.update(cells=set(), ages={}, gen=0), side="right")

    def add_scale(label: str, lo: int, hi: int, init: int, fmt, setter) -> None:
        tk.Label(bar, text=label, bg=PANEL, fg=MUTED, font=("TkDefaultFont", 9)).pack(side="left", padx=(10, 2))
        val = tk.Label(bar, text=fmt(init), bg=PANEL, fg=TXT, width=4, font=("TkFixedFont", 9))
        val.pack(side="left")
        s = tk.Scale(bar, from_=lo, to=hi, resolution=1, orient="horizontal", showvalue=0, length=84,
                     bg=PANEL, troughcolor="#1b2350", highlightthickness=0, activebackground=ACCENT,
                     command=lambda v, st_=setter, lb=val, f=fmt: (st_(int(float(v))), lb.configure(text=f(int(float(v))))))
        s.set(init)
        s.pack(side="left", padx=(2, 0))

    add_scale("速度", 1, 30, 10, lambda v: f"{v}/s", lambda v: st.__setitem__("speed", v))
    add_scale("格子", 6, 16, 10, lambda v: f"{v}px", resize_grid)

    def do_step() -> None:
        if len(st["cells"]) > MAX_CELLS:
            st["running"] = False
            run_btn.configure(text="继续")
            return
        st["cells"], st["ages"] = advance_ages(st["cells"], st["ages"], st["cols"], st["rows"])
        st["gen"] += 1

    # ---------------- 鼠标编辑 ----------------
    drag = {"mode": None}

    def cell_at(event) -> Cell:
        px = st["cell"]
        return (int((event.x - 10) // px), int((event.y - 10) // px))

    def in_grid(c: Cell) -> bool:
        return 0 <= c[0] < st["cols"] and 0 <= c[1] < st["rows"]

    def paint(event, first: bool = False) -> None:
        c = cell_at(event)
        if not in_grid(c):
            return
        if first:
            drag["mode"] = c not in st["cells"]          # 本次拖动是“画活”还是“擦除”
        want_alive = drag["mode"] if drag["mode"] is not None else (c not in st["cells"])
        alive = c in st["cells"]
        if want_alive and not alive and len(st["cells"]) < MAX_CELLS:
            st["cells"].add(c)
            st["ages"][c] = 1
        elif not want_alive and alive:
            st["cells"].discard(c)
            st["ages"].pop(c, None)

    canvas.bind("<Button-1>", lambda e: paint(e, True))
    canvas.bind("<B1-Motion>", paint)
    canvas.bind("<ButtonRelease-1>", lambda _e: drag.__setitem__("mode", None))

    # ---------------- 绘制与主循环 ----------------
    def draw() -> None:
        px = st["cell"]
        canvas.delete("all")
        canvas.create_rectangle(0, 0, W, H - BAR, fill=BG, outline="")
        for gx in range(0, st["cols"] + 1):
            canvas.create_line(10 + gx * px, 10, 10 + gx * px, 10 + st["rows"] * px, fill="#101833")
        for gy in range(0, st["rows"] + 1):
            canvas.create_line(10, 10 + gy * px, 10 + st["cols"] * px, 10 + gy * px, fill="#101833")
        for (x, y) in st["cells"]:
            col = age_color(st["ages"].get((x, y), 1))
            x0, y0 = 10 + x * px + 1, 10 + y * px + 1
            canvas.create_rectangle(x0, y0, x0 + px - 2, y0 + px - 2, fill=f"#{col[0]:02x}{col[1]:02x}{col[2]:02x}", outline="")
        canvas.create_text(14, 16, anchor="nw", fill=TXT, font=("TkDefaultFont", 13, "bold"), text="康威生命游戏")
        canvas.create_text(W - 14, 16, anchor="ne", fill=MUTED, font=("TkFixedFont", 10),
                           text=f"第 {st['gen']} 代 · 存活 {len(st['cells'])} 个 · 左键点击/拖动编辑")
        if len(st["cells"]) > MAX_CELLS:
            canvas.create_text(W // 2, (H - BAR) // 2, fill="#fca5a5", font=("TkDefaultFont", 13, "bold"),
                               text=f"活细胞超过 {MAX_CELLS} 上限，已自动暂停")

    def tick() -> None:
        import time
        now = time.perf_counter()
        dt = min(0.1, now - st["clock"]) if st["clock"] else 0.0
        st["clock"] = now
        if st["running"]:
            st["acc"] = st.get("acc", 0.0) + dt * st["speed"]
            n = min(4, int(st["acc"]))          # 每帧最多推演 4 代，避免卡顿
            st["acc"] -= int(st["acc"])
            for _ in range(n):
                do_step()
        draw()
        root.after(33, tick)

    def on_key(event) -> None:
        if event.keysym == "space":
            toggle_run()
        elif event.keysym.lower() == "r":
            apply_pattern(st["pattern"])
        elif event.keysym == "n":
            single()

    root.bind("<space>", on_key)
    root.bind("r", on_key)
    root.bind("R", on_key)
    root.bind("n", on_key)
    root.bind("<Escape>", lambda _e: root.quit())
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    apply_pattern("gun")
    tick()
    root.mainloop()


# ====================================================================
#  命令行入口
# ====================================================================
def smoke(generations: int = 60) -> int:
    """无头冒烟：验证静态结构、振荡子周期、滑翔机位移与图案解析。"""
    # 1) 方块是静物；井字是周期 2 振荡子
    block = parse_rle("2o$2o!")
    assert step(block) == block, "方块应保持不变"
    blinker = parse_rle("3o!")
    assert step(blinker) == {(1, -1), (1, 0), (1, 1)} and step(step(blinker)) == blinker, "井字应周期 2 振荡"
    # 2) 滑翔机 4 代后沿对角线平移 (1, 1)
    glider = load_pattern("glider", 20, 20)
    g = glider
    for _ in range(4):
        g = step(g)
    assert g == {(x + 1, y + 1) for x, y in glider}, "滑翔机 4 代应平移 (1,1)"
    # 3) 脉冲星周期为 3
    p0 = load_pattern("pulsar", 30, 30)
    p = p0
    for _ in range(3):
        p = step(p)
    assert p == p0, "脉冲星应周期 3"
    # 4) 生命游戏没有“死亡”的滑翔机枪：连续推演仍保持活性
    hist = simulate(load_pattern("gun", 60, 40), generations, 60, 40)
    assert all(n > 10 for n in hist), hist[-5:]
    # 5) 点击编辑
    assert toggle({(1, 1)}, (1, 1)) == set() and toggle(set(), (2, 2)) == {(2, 2)}
    print(f"smoke OK: 方块静物 / 井字周期 2 / 脉冲星周期 3 / 滑翔机 4 代平移 (1,1)；"
          f"滑翔机枪 {generations} 代后存活 {hist[-1]} 个")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="康威生命游戏（Tkinter，可点击编辑）")
    ap.add_argument("--smoke", action="store_true", help="无头冒烟：跑纯逻辑后退出")
    ap.add_argument("--generations", type=int, default=60, help="冒烟推演代数")
    ap.add_argument("--preview", default="", help="离屏渲染代表图到指定 PNG 路径后退出")
    ap.add_argument("--pattern", default="gun", choices=sorted(PATTERNS))
    args = ap.parse_args(argv)
    if args.smoke:
        return smoke(args.generations)
    if args.preview:
        render_preview(args.preview, pattern=args.pattern)
        print(f"preview saved: {args.preview}")
        return 0
    try:
        run_gui()
    except ImportError as exc:
        print(f"无法启动图形界面（缺少 tkinter）：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
