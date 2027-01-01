#!/usr/bin/env python3
"""森林火线 · 风向驱动的林地元胞自动机（Tkinter）。

树木、火焰、焦土和新生树木各占一个网格状态。每步同步更新：
火焰变为焦土，树按附近火点与风向概率燃烧，空地缓慢长回树木。
模型用固定种子可复现，点击林地可以落下一粒新火星。

运行
----
    python forest_fire_tk.py
    python forest_fire_tk.py --smoke
    python forest_fire_tk.py --preview out.svg

点击画布点火；空格暂停，N 单步，R 重播；方向滑杆控制风势，Esc 退出。
"""
from __future__ import annotations

import argparse
import math
import random
import sys
from pathlib import Path

MAX_CELLS = 9000
EMPTY, TREE, BURNING, ASH = range(4)
TREE_COLORS = ("#145043", "#1b5b45", "#20664a", "#28734d", "#318054")
FIRE_COLORS = ("#ff613d", "#ff983b", "#ffd368")


class Forest:
    def __init__(self, cols: int = 88, rows: int = 54, seed: int = 3107):
        if cols < 8 or rows < 8 or cols * rows > MAX_CELLS:
            raise ValueError(f"网格应至少 8×8 且不超过 {MAX_CELLS} 格")
        self.cols, self.rows, self.seed = cols, rows, seed
        self.reset()

    def reset(self) -> None:
        self.rng = random.Random(self.seed)
        self.cells = [[TREE if self.rng.random() < .81 else EMPTY for _ in range(self.cols)]
                      for _ in range(self.rows)]
        for y in range(5, self.rows - 5):
            x = int(self.cols * (.18 + .025 * math.sin(y * .22)))
            for dx in (-1, 0, 1):
                xx = x + dx
                if 0 <= xx < self.cols and self.cells[y][xx] == TREE and self.rng.random() < .76:
                    self.cells[y][xx] = BURNING
        self.steps = 0

    def ignite(self, x: int, y: int) -> bool:
        if 0 <= x < self.cols and 0 <= y < self.rows and self.cells[y][x] != BURNING:
            self.cells[y][x] = BURNING
            return True
        return False

    def step(self, wind: float = .58, spread: float = .29, lightning: float = .00004,
             regrowth: float = .0005) -> list[tuple[int, int]]:
        if not -1 <= wind <= 1 or any(not 0 <= p <= 1 for p in (spread, lightning, regrowth)):
            raise ValueError("风势与概率参数超出允许范围")
        old = self.cells
        new = [row.copy() for row in old]
        changed = []
        for y in range(self.rows):
            for x in range(self.cols):
                state = old[y][x]
                if state == BURNING:
                    new[y][x] = ASH
                elif state == TREE:
                    risks = []
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            nx, ny = x + dx, y + dy
                            if (dx or dy) and 0 <= nx < self.cols and 0 <= ny < self.rows and old[ny][nx] == BURNING:
                                alignment = (x - nx) / math.hypot(dx, dy)
                                risks.append(spread * min(1., max(.10, 1 + wind * .72 * alignment)))
                    probability = 1 - math.prod(1 - risk for risk in risks)
                    if self.rng.random() < max(probability, lightning):
                        new[y][x] = BURNING
                elif self.rng.random() < regrowth:
                    new[y][x] = TREE
                if new[y][x] != state:
                    changed.append((x, y))
        self.cells = new
        self.steps += 1
        return changed

    def counts(self) -> tuple[int, int, int, int]:
        return tuple(sum(cell == state for row in self.cells for cell in row) for state in range(4))


def _tree_color(x: int, y: int) -> str:
    return TREE_COLORS[(x * 7 + y * 11 + x * y) % len(TREE_COLORS)]


def render_preview(path: str | Path, width: int = 960, height: int = 600) -> None:
    forest = Forest(96, 58, 3107)
    cell_w, cell_h = width / forest.cols, height / forest.rows
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<defs><linearGradient id="sky" x2="0" y2="1"><stop stop-color="#0b1b28"/><stop offset="1" stop-color="#071019"/></linearGradient>'
        '<radialGradient id="ember"><stop stop-color="#fff4b5"/><stop offset=".28" stop-color="#ff8b38"/>'
        '<stop offset="1" stop-color="#ed342e" stop-opacity="0"/></radialGradient></defs>',
        '<rect width="100%" height="100%" fill="url(#sky)"/>',
    ]
    for y, row in enumerate(forest.cells):
        for x, state in enumerate(row):
            px, py = x * cell_w, y * cell_h
            if state == TREE:
                color = _tree_color(x, y)
            elif state == BURNING:
                color = FIRE_COLORS[(x + y) % len(FIRE_COLORS)]
            elif state == ASH:
                color = "#302b30"
            else:
                continue
            parts.append(f'<rect x="{px:.2f}" y="{py:.2f}" width="{cell_w-.7:.2f}" height="{cell_h-.7:.2f}" rx="1" fill="{color}"/>')
            if state == BURNING:
                parts.append(f'<circle cx="{px+cell_w/2:.2f}" cy="{py+cell_h/2:.2f}" r="{cell_w*.9:.2f}" fill="url(#ember)"/>')
    parts.append('</svg>')
    Path(path).write_text("\n".join(parts), encoding="utf-8")


def run_gui() -> None:
    import tkinter as tk

    root = tk.Tk()
    root.title("森林火线 · Forest Fire")
    root.geometry("1000x720")
    root.minsize(760, 560)
    root.configure(bg="#08111a")
    bar = tk.Frame(root, bg="#111d28")
    bar.pack(side="bottom", fill="x", padx=10, pady=10)
    canvas = tk.Canvas(root, bg="#08111a", highlightthickness=0)
    canvas.pack(side="top", fill="both", expand=True, padx=10, pady=(8, 0))
    forest = Forest()
    state = {"running": True, "wind": .58, "delay": 110, "frame": 0, "ids": []}
    info = tk.Label(bar, text="", bg="#111d28", fg="#b8c8cf", font=("TkDefaultFont", 10))
    info.pack(side="right", padx=12)
    wind_label = tk.Label(bar, text="风向", bg="#111d28", fg="#b8c8cf")
    wind_label.pack(side="left", padx=(8, 2))

    def draw_all() -> None:
        canvas.delete("all")
        w, h = max(1, canvas.winfo_width()), max(1, canvas.winfo_height())
        cw, ch = w / forest.cols, h / forest.rows
        state["cell_size"] = (cw, ch)
        ids = []
        for y, row in enumerate(forest.cells):
            ids.append([
                canvas.create_rectangle(x * cw, y * ch, (x + 1) * cw - .7, (y + 1) * ch - .7,
                                        fill=_color(cell, x, y, state["frame"]), outline="")
                for x, cell in enumerate(row)
            ])
        state["ids"] = ids
        canvas.create_text(18, 16, anchor="nw", text="FOREST FIRE  /  WIND-FED FRONT",
                           fill="#e1eee9", font=("TkDefaultFont", 11, "bold"), tags="label")
        canvas.create_text(18, 40, anchor="nw", text="火焰沿林间空隙前进，焦土缓慢回绿",
                           fill="#9db4b1", font=("TkDefaultFont", 9), tags="label")
        _update_info()

    def _color(cell: int, x: int, y: int, frame: int) -> str:
        if cell == TREE:
            return _tree_color(x, y)
        if cell == BURNING:
            return FIRE_COLORS[(x + 2 * y + frame) % len(FIRE_COLORS)]
        return "#302b30" if cell == ASH else "#09131c"

    def _update_info() -> None:
        _, trees, fires, _ = forest.counts()
        info.config(text=f"第 {forest.steps} 步 · 林木 {trees} · 火点 {fires} · 风 {state['wind']:+.1f}")

    def tick() -> None:
        if state["running"]:
            state["frame"] += 1
            changed = forest.step(wind=state["wind"])
            for x, y in changed:
                canvas.itemconfigure(state["ids"][y][x], fill=_color(forest.cells[y][x], x, y, state["frame"]))
            for y, row in enumerate(forest.cells):
                for x, cell in enumerate(row):
                    if cell == BURNING:
                        canvas.itemconfigure(state["ids"][y][x], fill=_color(cell, x, y, state["frame"]))
            _update_info()
        root.after(state["delay"], tick)

    def toggle() -> None:
        state["running"] = not state["running"]
        run_button.config(text="暂停" if state["running"] else "继续")

    def single() -> None:
        state["running"] = False
        run_button.config(text="继续")
        changed = forest.step(wind=state["wind"])
        state["frame"] += 1
        for x, y in changed:
            canvas.itemconfigure(state["ids"][y][x], fill=_color(forest.cells[y][x], x, y, state["frame"]))
        _update_info()

    def ignite(event) -> None:
        cw, ch = state["cell_size"]
        x, y = int(event.x / cw), int(event.y / ch)
        if forest.ignite(x, y):
            canvas.itemconfigure(state["ids"][y][x], fill=_color(BURNING, x, y, state["frame"]))
            _update_info()

    def reset() -> None:
        forest.seed += 1
        forest.reset()
        state["frame"] = 0
        draw_all()

    run_button = tk.Button(bar, text="暂停", command=toggle, relief="flat", bg="#253d39", fg="#eff8f1",
                           padx=12, pady=5, cursor="hand2")
    run_button.pack(side="left", padx=5, pady=7)
    tk.Button(bar, text="单步  N", command=single, relief="flat", bg="#253d39", fg="#eff8f1",
              padx=12, pady=5, cursor="hand2").pack(side="left", padx=5, pady=7)
    tk.Button(bar, text="重播  R", command=reset, relief="flat", bg="#253d39", fg="#eff8f1",
              padx=12, pady=5, cursor="hand2").pack(side="left", padx=5, pady=7)
    tk.Scale(bar, from_=-1, to=1, resolution=.1, orient="horizontal", length=155,
             showvalue=True, label="风向", bg="#111d28", fg="#dcebe2", troughcolor="#304b43",
             highlightthickness=0, command=lambda value: state.__setitem__("wind", float(value))).pack(side="left")
    canvas.bind("<Button-1>", ignite)
    canvas.bind("<Configure>", lambda _event: draw_all() if not state.get("resizing") else None)
    state["resizing"] = True
    root.bind("<space>", lambda _e: toggle())
    root.bind("<n>", lambda _e: single())
    root.bind("<N>", lambda _e: single())
    root.bind("<r>", lambda _e: reset())
    root.bind("<R>", lambda _e: reset())
    root.bind("<Escape>", lambda _e: root.destroy())
    root.after(80, lambda: (state.__setitem__("resizing", False), draw_all(), tick()))
    root.mainloop()


def smoke() -> int:
    a, b = Forest(32, 24, 7), Forest(32, 24, 7)
    assert a.cells == b.cells
    assert a.counts()[TREE] > 300 and a.counts()[BURNING] > 0
    test = Forest(12, 12, 9)
    test.cells = [[TREE for _ in range(12)] for _ in range(12)]
    test.cells[6][6] = BURNING
    changed = test.step(wind=0, spread=1, lightning=0, regrowth=0)
    assert test.cells[6][6] == ASH and len(changed) == 9, len(changed)
    assert all(test.cells[y][x] == BURNING for x, y in changed if (x, y) != (6, 6))
    assert test.counts() == (0, 135, 8, 1), test.counts()
    print(f"smoke OK: deterministic forest; one spark ignited {len(changed)-1} neighbours")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wind-driven forest fire automaton (Tkinter)")
    parser.add_argument("--smoke", action="store_true", help="run headless model assertions")
    parser.add_argument("--preview", default="", help="write a static SVG preview")
    args = parser.parse_args(argv)
    if args.smoke:
        return smoke()
    if args.preview:
        render_preview(args.preview)
        print(f"preview saved: {args.preview}")
        return 0
    try:
        run_gui()
    except ImportError as exc:
        print(f"Tkinter is unavailable: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
