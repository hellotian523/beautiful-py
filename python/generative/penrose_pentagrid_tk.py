#!/usr/bin/env python3
"""彭罗斯五向网格 · 两种菱形拼出的非周期纹样（Tkinter）。

五组平行线的法向彼此相差 72°。把每个网格格子的五个整数编号投影到
五条同向单位矢量上，两族网线的每次交叉便给出一块厚菱形或薄菱形。
相位和取整数时满足菱形匹配规则，得到非周期的五向菱形拼法。

运行
----
    python penrose_pentagrid_tk.py
    python penrose_pentagrid_tk.py --smoke
    python penrose_pentagrid_tk.py --preview out.svg

点击「换相位」重排网格；滑杆调整菱形边长；空格显示或隐藏精细边线，
左右方向键改变尺度，R 换相位，Esc 退出。
"""
from __future__ import annotations

import argparse
import math
import random
import sys
from pathlib import Path

MAX_TILES = 6000
COLORS = {
    "thick": ("#163958", "#1a4260", "#204b67", "#285775", "#35627d"),
    "thin": ("#33244c", "#3a2b57", "#433163", "#4b3970", "#584279"),
}


def pentagrid_phases(seed: int) -> tuple[float, float, float, float, float]:
    rng = random.Random(seed)
    phases = [rng.uniform(-.5, .5) for _ in range(4)]
    phases.append(-sum(phases))
    return tuple(phases)


def pentagrid_tiles(width: int, height: int, edge: float = 30.0,
                    seed: int = 17) -> list[tuple[str, int, tuple[tuple[float, float], ...]]]:
    """由五组一般位置的平行线生成屏幕内 P3 厚、薄菱形。"""
    if width < 1 or height < 1 or edge <= 0:
        raise ValueError("画布尺寸与菱形边长必须为正数")
    vec = [(math.cos(2 * math.pi * i / 5), math.sin(2 * math.pi * i / 5)) for i in range(5)]
    # 相位和为零满足 Penrose 匹配条件；连续随机偏移避免多族网线共点。
    phases = pentagrid_phases(seed)
    radius = max(width, height) / (5 * edge) + 2.2
    extent = math.ceil(radius + 1)
    cx, cy = width / 2, height / 2
    seen: set[tuple[tuple[int, int], ...]] = set()
    tiles = []
    for i in range(5):
        for j in range(i + 1, 5):
            det = vec[i][0] * vec[j][1] - vec[i][1] * vec[j][0]
            for ki in range(-extent, extent + 1):
                ai = ki - phases[i]
                for kj in range(-extent, extent + 1):
                    bj = kj - phases[j]
                    gx = (ai * vec[j][1] - vec[i][1] * bj) / det
                    gy = (vec[i][0] * bj - ai * vec[j][0]) / det
                    if abs(gx) > radius or abs(gy) > radius:
                        continue
                    points = []
                    for si, sj in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                        sx = gx + 1e-5 * (si * vec[i][0] + sj * vec[j][0])
                        sy = gy + 1e-5 * (si * vec[i][1] + sj * vec[j][1])
                        labels = [math.floor(sx * vx + sy * vy + phase)
                                  for (vx, vy), phase in zip(vec, phases)]
                        px = cx + edge * sum(label * v[0] for label, v in zip(labels, vec))
                        py = cy + edge * sum(label * v[1] for label, v in zip(labels, vec))
                        points.append((px, py))
                    if (max(x for x, _ in points) < 0 or min(x for x, _ in points) > width
                            or max(y for _, y in points) < 0 or min(y for _, y in points) > height):
                        continue
                    key = tuple(sorted((round(x * 10000), round(y * 10000)) for x, y in points))
                    if key in seen:
                        continue
                    seen.add(key)
                    family_gap = min(j - i, 5 - (j - i))
                    kind = "thick" if family_gap == 1 else "thin"
                    tiles.append((kind, (i + j) % 5, tuple(points)))
                    if len(tiles) >= MAX_TILES:
                        return tiles
    return tiles


def render_preview(path: str | Path, width: int = 960, height: int = 600) -> None:
    edge, seed = 31.0, 17
    tiles = pentagrid_tiles(width, height, edge, seed)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<defs><radialGradient id="bg"><stop stop-color="#172b46"/><stop offset="1" stop-color="#070b17"/></radialGradient></defs>',
        '<rect width="100%" height="100%" fill="url(#bg)"/>',
    ]
    rng = random.Random(seed * 31)
    for _ in range(100):
        x, y, r = rng.randrange(width), rng.randrange(height), rng.choice((.7, 1, 1.3))
        parts.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#b7d5e3" opacity=".48"/>')
    for kind, orientation, pts in tiles:
        color = COLORS[kind][orientation]
        corners = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
        parts.append(f'<polygon points="{corners}" fill="{color}" stroke="#91bed0" stroke-opacity=".72" stroke-width=".8"/>')
        mx = sum(x for x, _ in pts) / 4
        my = sum(y for _, y in pts) / 4
        inner = " ".join(f"{mx + (x - mx) * .48:.2f},{my + (y - my) * .48:.2f}" for x, y in pts)
        parts.append(f'<polygon points="{inner}" fill="none" stroke="#efd48b" stroke-opacity=".72" stroke-width=".8"/>')
    parts.append('</svg>')
    Path(path).write_text("\n".join(parts), encoding="utf-8")


def run_gui() -> None:
    import tkinter as tk

    root = tk.Tk()
    root.title("彭罗斯五向网格 · Penrose Pentagrid")
    root.geometry("1000x720")
    root.minsize(720, 520)
    root.configure(bg="#080d1a")
    canvas = tk.Canvas(root, bg="#080d1a", highlightthickness=0)
    canvas.pack(fill="both", expand=True, padx=10, pady=(8, 0))
    bar = tk.Frame(root, bg="#10182a")
    bar.pack(fill="x", padx=10, pady=10)
    state = {"seed": 17, "edge": 31.0, "outline": True}
    status = tk.Label(bar, text="", bg="#10182a", fg="#b3c3d7", font=("TkDefaultFont", 10))
    status.pack(side="right", padx=12)

    def redraw(_value=None) -> None:
        w, h = max(1, canvas.winfo_width()), max(1, canvas.winfo_height())
        canvas.delete("all")
        rng = random.Random(state["seed"] * 31)
        for _ in range(85):
            x, y = rng.randrange(w), rng.randrange(h)
            canvas.create_oval(x, y, x + 1.4, y + 1.4, fill="#7892ae", outline="")
        tiles = pentagrid_tiles(w, h, state["edge"], state["seed"])
        for kind, orientation, points in tiles:
            flat = [v for xy in points for v in xy]
            canvas.create_polygon(*flat, fill=COLORS[kind][orientation],
                                  outline="#91bed0" if state["outline"] else "",
                                  width=.8 if state["outline"] else 0)
            if state["outline"]:
                mx = sum(x for x, _ in points) / 4
                my = sum(y for _, y in points) / 4
                inner = [v for x, y in points for v in (mx + (x - mx) * .48, my + (y - my) * .48)]
                canvas.create_polygon(*inner, fill="", outline="#efd48b", width=.75)
        canvas.create_text(22, 18, anchor="nw", text="PENROSE  /  PENTAGRID",
                           fill="#dce9f4", font=("TkDefaultFont", 11, "bold"))
        canvas.create_text(22, 42, anchor="nw", text="五组平行线的交点投影为厚、薄菱形",
                           fill="#90a7be", font=("TkDefaultFont", 9))
        status.config(text=f"{sum(t[0] == 'thick' for t in tiles)} 厚 · {sum(t[0] == 'thin' for t in tiles)} 薄")

    def shuffle() -> None:
        state["seed"] += 1
        redraw()

    def toggle() -> None:
        state["outline"] = not state["outline"]
        redraw()

    tk.Button(bar, text="换相位  R", command=shuffle, relief="flat", bg="#25344a", fg="#eef4fa",
              padx=12, pady=5, cursor="hand2").pack(side="left", padx=7, pady=7)
    tk.Button(bar, text="边线  Space", command=toggle, relief="flat", bg="#25344a", fg="#eef4fa",
              padx=12, pady=5, cursor="hand2").pack(side="left", padx=7, pady=7)
    tk.Label(bar, text="边长", bg="#10182a", fg="#b3c3d7").pack(side="left", padx=(12, 2))
    scale = tk.Scale(bar, from_=20, to=42, orient="horizontal", showvalue=True, length=150,
                     bg="#10182a", fg="#edf2f8", troughcolor="#273b50", highlightthickness=0,
                     command=lambda value: (state.__setitem__("edge", float(value)), redraw()))
    scale.set(state["edge"])
    scale.pack(side="left")
    canvas.bind("<Configure>", redraw)
    root.bind("<space>", lambda _e: toggle())
    root.bind("<r>", lambda _e: shuffle())
    root.bind("<R>", lambda _e: shuffle())
    root.bind("<Escape>", lambda _e: root.destroy())

    def resize_key(event) -> None:
        state["edge"] = min(42, max(20, state["edge"] + (2 if event.keysym == "plus" else -2)))
        scale.set(state["edge"])
        redraw()
    root.bind("<plus>", resize_key)
    root.bind("<minus>", resize_key)
    root.after(80, redraw)
    root.mainloop()


def smoke() -> int:
    tiles = pentagrid_tiles(720, 480, 30, 7)
    assert abs(sum(pentagrid_phases(7))) < 1e-12
    assert len(tiles) > 150, len(tiles)
    assert {kind for kind, _, _ in tiles} == {"thick", "thin"}
    for _kind, _orientation, points in tiles[:100]:
        assert len(points) == 4
        for index, point in enumerate(points):
            nxt = points[(index + 1) % 4]
            assert abs(math.dist(point, nxt) - 30) < 1e-6
    assert tiles != pentagrid_tiles(720, 480, 30, 8)
    rng = random.Random(812)
    for _ in range(40):
        x, y = rng.uniform(20, 700), rng.uniform(20, 460)
        covering = 0
        for _kind, _orientation, points in tiles:
            if not (min(px for px, _ in points) <= x <= max(px for px, _ in points)
                    and min(py for _, py in points) <= y <= max(py for _, py in points)):
                continue
            inside = False
            for i in range(4):
                x1, y1 = points[i]
                x2, y2 = points[(i + 1) % 4]
                if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                    inside = not inside
            covering += inside
        assert covering == 1, f"screen point {(x, y)} has {covering} rhombs"
    print(f"smoke OK: {len(tiles)} Penrose rhombs; all sampled edge lengths are 30 px")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Penrose pentagrid rhomb tiling (Tkinter)")
    parser.add_argument("--smoke", action="store_true", help="run headless geometry assertions")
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
