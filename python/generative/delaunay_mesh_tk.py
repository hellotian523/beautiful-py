#!/usr/bin/env python3
"""德劳内星网 · 随机站点织成的薄面与光线（Tkinter）。

Bowyer–Watson 逐点插入：找出外接圆包含新点的三角形，删去这些三角形，
再用新点连接凹腔的边界。最终每个三角形的外接圆都不再包含其它站点。
局部点位决定网格，左键加点、右键移除最近点，R 可换一组可复现的种子。

运行
----
    python delaunay_mesh_tk.py
    python delaunay_mesh_tk.py --smoke
    python delaunay_mesh_tk.py --preview out.svg

空格切换节点，左键增加站点，右键删除最近站点，R 换种子，Esc 退出。
"""
from __future__ import annotations

import argparse
import math
import random
import sys
from pathlib import Path

MAX_POINTS = 320
Point = tuple[float, float]
Triangle = tuple[int, int, int]
PALETTE = ("#12364f", "#174a61", "#1d5067", "#273e67", "#3c3567", "#59385e", "#76405b")


def orientation(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def in_circumcircle(point: Point, tri: Triangle, vertices: list[Point], epsilon: float = 1e-12) -> bool:
    a, b, c = (vertices[index] for index in tri)
    ax, ay = a[0] - point[0], a[1] - point[1]
    bx, by = b[0] - point[0], b[1] - point[1]
    cx, cy = c[0] - point[0], c[1] - point[1]
    determinant = ((ax * ax + ay * ay) * (bx * cy - cx * by)
                   - (bx * bx + by * by) * (ax * cy - cx * ay)
                   + (cx * cx + cy * cy) * (ax * by - bx * ay))
    return determinant * orientation(a, b, c) > epsilon


def triangulate(points: list[Point]) -> list[Triangle]:
    """返回 CCW Delaunay 三角形索引；调用者负责提供不同且非 NaN 的点。"""
    if len(points) < 3:
        return []
    lo_x, hi_x = min(p[0] for p in points), max(p[0] for p in points)
    lo_y, hi_y = min(p[1] for p in points), max(p[1] for p in points)
    span = max(hi_x - lo_x, hi_y - lo_y, 1.0)
    cx, cy = (lo_x + hi_x) / 2, (lo_y + hi_y) / 2
    vertices = list(points) + [
        (cx - 32 * span, cy - 16 * span),
        (cx + 32 * span, cy - 16 * span),
        (cx, cy + 32 * span),
    ]
    count = len(points)
    triangles: list[Triangle] = [(count, count + 1, count + 2)]
    for index, point in enumerate(points):
        bad = [tri for tri in triangles if in_circumcircle(point, tri, vertices, 1e-12 * span ** 4)]
        boundary: dict[tuple[int, int], tuple[int, int, int]] = {}
        for tri in bad:
            for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
                key = (min(a, b), max(a, b))
                if key in boundary:
                    u, v, uses = boundary[key]
                    boundary[key] = (u, v, uses + 1)
                else:
                    boundary[key] = (a, b, 1)
        bad_set = set(bad)
        triangles = [tri for tri in triangles if tri not in bad_set]
        for a, b, uses in boundary.values():
            if uses != 1:
                continue
            tri = (a, b, index) if orientation(vertices[a], vertices[b], point) > 0 else (b, a, index)
            if abs(orientation(vertices[tri[0]], vertices[tri[1]], point)) > 1e-14 * span ** 2:
                triangles.append(tri)
    result = [tri for tri in triangles if all(index < count for index in tri)]
    return sorted(result, key=lambda tri: tuple(sorted(tri)))


def seed_points(seed: int = 2026, count: int = 112) -> list[Point]:
    if not 12 <= count <= MAX_POINTS:
        raise ValueError(f"站点数必须在 12–{MAX_POINTS} 之间")
    rng = random.Random(seed)
    points = []
    for i in range(32):
        angle = math.tau * i / 32 + rng.uniform(-0.035, 0.035)
        radius = rng.uniform(0.39, 0.45)
        points.append((0.5 + radius * math.cos(angle), 0.5 + radius * math.sin(angle)))
    while len(points) < count:
        angle = rng.random() * math.tau
        radius = 0.37 * math.sqrt(rng.random())
        points.append((0.5 + radius * math.cos(angle), 0.5 + radius * math.sin(angle)))
    return points


def render_preview(path: str | Path, width: int = 960, height: int = 600) -> None:
    points = seed_points(2026, 112)
    triangles = triangulate(points)
    edges = sorted({tuple(sorted((tri[i], tri[(i + 1) % 3]))) for tri in triangles for i in range(3)})
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<defs><radialGradient id="bg"><stop stop-color="#12253d"/><stop offset="1" stop-color="#070b17"/></radialGradient>'
        '<radialGradient id="node"><stop stop-color="#fff8d8"/><stop offset=".18" stop-color="#7df6ef"/>'
        '<stop offset="1" stop-color="#32b9df" stop-opacity="0"/></radialGradient></defs>',
        '<rect width="100%" height="100%" fill="url(#bg)"/>',
    ]
    for i, tri in enumerate(triangles):
        cx = sum(points[k][0] for k in tri) / 3
        cy = sum(points[k][1] for k in tri) / 3
        color = PALETTE[int((0.55 * cx + 0.8 * cy + (i % 9) * .031) * len(PALETTE)) % len(PALETTE)]
        coords = " ".join(f"{points[k][0]*width:.2f},{points[k][1]*height:.2f}" for k in tri)
        parts.append(f'<polygon points="{coords}" fill="{color}" fill-opacity=".83"/>')
    for a, b in edges:
        x1, y1 = points[a][0] * width, points[a][1] * height
        x2, y2 = points[b][0] * width, points[b][1] * height
        parts.append(f'<path d="M{x1:.2f},{y1:.2f}L{x2:.2f},{y2:.2f}" fill="none" stroke="#77d7df" stroke-opacity=".46" stroke-width="1"/>')
    for x, y in points:
        parts.append(f'<circle cx="{x*width:.2f}" cy="{y*height:.2f}" r="8" fill="url(#node)"/>')
        parts.append(f'<circle cx="{x*width:.2f}" cy="{y*height:.2f}" r="2.1" fill="#ecfbeb"/>')
    parts.append('</svg>')
    Path(path).write_text("\n".join(parts), encoding="utf-8")


def run_gui() -> None:
    import tkinter as tk

    root = tk.Tk()
    root.title("德劳内星网 · Delaunay Mesh")
    root.geometry("1000x700")
    root.minsize(680, 500)
    root.configure(bg="#080d18")
    canvas = tk.Canvas(root, bg="#080d18", highlightthickness=0)
    canvas.pack(fill="both", expand=True, padx=10, pady=(8, 0))
    bar = tk.Frame(root, bg="#10182a")
    bar.pack(fill="x", padx=10, pady=10)
    state = {"seed": 2026, "points": seed_points(), "show_points": True}
    info = tk.Label(bar, text="", bg="#10182a", fg="#b4c4d8", font=("TkDefaultFont", 10))
    info.pack(side="right", padx=12)

    def redraw(_event=None) -> None:
        w, h = max(1, canvas.winfo_width()), max(1, canvas.winfo_height())
        canvas.delete("all")
        pts = state["points"]
        tris = triangulate(pts)
        edges = sorted({tuple(sorted((tri[i], tri[(i + 1) % 3]))) for tri in tris for i in range(3)})
        for i, tri in enumerate(tris):
            cx = sum(pts[k][0] for k in tri) / 3
            cy = sum(pts[k][1] for k in tri) / 3
            color = PALETTE[int((0.55 * cx + 0.8 * cy + (i % 9) * .031) * len(PALETTE)) % len(PALETTE)]
            canvas.create_polygon(*[coord for k in tri for coord in (pts[k][0] * w, pts[k][1] * h)],
                                  fill=color, outline="")
        for a, b in edges:
            canvas.create_line(pts[a][0] * w, pts[a][1] * h, pts[b][0] * w, pts[b][1] * h,
                               fill="#65c7d3", width=1)
        if state["show_points"]:
            for x, y in pts:
                px, py = x * w, y * h
                canvas.create_oval(px - 7, py - 7, px + 7, py + 7, fill="#16465a", outline="")
                canvas.create_oval(px - 2.4, py - 2.4, px + 2.4, py + 2.4, fill="#fff2c7", outline="")
        canvas.create_text(20, 18, anchor="nw", text="DELAUNAY  /  LOCAL MESH",
                           fill="#e1edf6", font=("TkDefaultFont", 11, "bold"))
        canvas.create_text(20, 42, anchor="nw", text="每个三角形的外接圆避开其它站点",
                           fill="#96aabe", font=("TkDefaultFont", 9))
        info.config(text=f"{len(pts)} 个站点 · {len(tris)} 个三角形")

    def reseed() -> None:
        state["seed"] += 29
        state["points"] = seed_points(state["seed"])
        redraw()

    def toggle_points() -> None:
        state["show_points"] = not state["show_points"]
        redraw()

    def add_point(event) -> None:
        w, h = max(1, canvas.winfo_width()), max(1, canvas.winfo_height())
        point = (min(.97, max(.03, event.x / w)), min(.97, max(.03, event.y / h)))
        if len(state["points"]) < MAX_POINTS and min(
                math.dist(point, old) for old in state["points"]) > .018:
            state["points"].append(point)
            redraw()

    def remove_point(event) -> None:
        if not state["points"]:
            return
        w, h = max(1, canvas.winfo_width()), max(1, canvas.winfo_height())
        point = (event.x / w, event.y / h)
        index = min(range(len(state["points"])), key=lambda i: math.dist(point, state["points"][i]))
        if math.dist(point, state["points"][index]) < .06 and len(state["points"]) > 12:
            state["points"].pop(index)
            redraw()

    tk.Button(bar, text="换种子  R", command=reseed, relief="flat", bg="#25344a", fg="#eef4fa",
              padx=12, pady=5, cursor="hand2").pack(side="left", padx=7, pady=7)
    tk.Button(bar, text="节点  Space", command=toggle_points, relief="flat", bg="#25344a", fg="#eef4fa",
              padx=12, pady=5, cursor="hand2").pack(side="left", padx=7, pady=7)
    canvas.bind("<Button-1>", add_point)
    canvas.bind("<Button-3>", remove_point)
    root.bind("<space>", lambda _e: toggle_points())
    root.bind("<r>", lambda _e: reseed())
    root.bind("<R>", lambda _e: reseed())
    root.bind("<Escape>", lambda _e: root.destroy())
    canvas.bind("<Configure>", redraw)
    root.after(80, redraw)
    root.mainloop()


def smoke() -> int:
    square = [(0., 0.), (1., 0.), (1., 1.), (0., 1.)]
    square_mesh = triangulate(square)
    assert len(square_mesh) == 2, square_mesh
    points = seed_points(2026, 112)
    mesh = triangulate(points)
    assert 180 < len(mesh) < 240, len(mesh)
    assert len({tuple(sorted(tri)) for tri in mesh}) == len(mesh)
    assert all(orientation(*(points[i] for i in tri)) > 0 for tri in mesh)
    assert not any(in_circumcircle(point, tri, points, 1e-10)
                   for tri in mesh for i, point in enumerate(points) if i not in tri)
    print(f"smoke OK: square={len(square_mesh)} triangles; seeded mesh={len(mesh)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Delaunay point mesh (Tkinter)")
    parser.add_argument("--smoke", action="store_true", help="run headless triangulation assertions")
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
