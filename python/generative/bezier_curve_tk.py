#!/usr/bin/env python3
"""贝塞尔曲线构造动画 —— de Casteljau 递推与可拖拽控制点（Tkinter）。

原理
----
给定 n+1 个控制点 P0…Pn 和参数 t∈[0,1]，de Casteljau 算法把相邻两点按比例 t 连成线段并取分点：
    第 1 层：Q_i = (1-t)·P_i + t·P_{i+1}      （n 个点）
    第 2 层：R_i = (1-t)·Q_i + t·Q_{i+1}      （n-1 个点）
    ……直到只剩 1 个点，它就是曲线在 t 处的点 B(t)。
t 从 0 扫到 1，这些点就描出整条贝塞尔曲线。它等价于伯恩斯坦多项式
    B(t) = Σ C(n,i) · t^i · (1-t)^(n-i) · P_i
但递推写法只需要反复做“线性插值”，几何意义一目了然。

操作
----
    python bezier_curve_tk.py                  # 打开窗口（Tkinter）
    python bezier_curve_tk.py --smoke          # 无头冒烟：跑纯逻辑后退出
    python bezier_curve_tk.py --preview out.png    # 离屏渲染代表图

窗口里：鼠标拖动任意控制点；滑杆调「控制点数（3–8）/ 速度」，空格暂停，R 重置，Esc 退出。
"""
from __future__ import annotations

import argparse
import math
import random
import struct
import sys
import zlib
from pathlib import Path

Point = tuple[float, float]
MIN_POINTS, MAX_POINTS = 3, 8


# ====================================================================
#  纯逻辑
# ====================================================================
def lerp(a: Point, b: Point, t: float) -> Point:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def de_casteljau(points: list[Point], t: float) -> list[list[Point]]:
    """返回每一层折线的点列：levels[0] 是控制点，levels[-1] 只有一个点（曲线上的 B(t)）。"""
    if not points:
        raise ValueError("至少需要一个控制点")
    levels: list[list[Point]] = [list(points)]
    while len(levels[-1]) > 1:
        prev = levels[-1]
        levels.append([lerp(prev[i], prev[i + 1], t) for i in range(len(prev) - 1)])
    return levels


def bezier_point(points: list[Point], t: float) -> Point:
    return de_casteljau(points, t)[-1][0]


def bernstein_point(points: list[Point], t: float) -> Point:
    """伯恩斯坦多项式定义（与 de Casteljau 等价，用于交叉验证）。"""
    n = len(points) - 1
    x = y = 0.0
    for i, (px, py) in enumerate(points):
        w = math.comb(n, i) * (t ** i) * ((1.0 - t) ** (n - i))
        x += w * px
        y += w * py
    return (x, y)


def sample_curve(points: list[Point], samples: int = 96) -> list[Point]:
    return [bezier_point(points, i / (samples - 1)) for i in range(samples)]


def curve_length(points: list[Point], samples: int = 96) -> float:
    pts = sample_curve(points, samples)
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def default_points(k: int, w: float = 1000.0, h: float = 550.0) -> list[Point]:
    """生成一条好看的默认控制点折线（上下起伏，左右铺开）。"""
    k = max(2, k)
    pts: list[Point] = []
    x0, x1 = w * 0.14, w * 0.86
    for i in range(k):
        u = i / (k - 1)
        x = x0 + (x1 - x0) * u
        wave = math.sin(u * math.pi * (1.5 + 0.25 * k)) * h * 0.22
        alt = (h * 0.26 if i % 2 else -h * 0.2) * (1.0 - 0.55 * u)
        pts.append((x + (18 if i % 2 else -18), h * 0.5 + wave * 0.55 + alt))
    return pts


def random_points(k: int, w: float, h: float, rng: random.Random | None = None) -> list[Point]:
    rng = rng or random.Random()
    margin_x, margin_y = w * 0.12, h * 0.14
    step = (w - 2 * margin_x) / (k - 1)
    return [(margin_x + i * step + rng.uniform(-step * 0.3, step * 0.3),
             rng.uniform(margin_y, h - margin_y)) for i in range(k)]


def nearest_index(points: list[Point], pos: Point, radius: float) -> int:
    """返回距离 pos 最近且在 radius 以内的控制点下标，没有则返回 -1。"""
    best, best_d = -1, radius
    for i, p in enumerate(points):
        d = math.dist(p, pos)
        if d < best_d:
            best, best_d = i, d
    return best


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
    def __init__(self, w: int, h: int, top=(11, 13, 36), bottom=(4, 5, 14)):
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

    def line(self, x0: float, y0: float, x1: float, y1: float, col, a: float = 1.0, thick: float = 1.0) -> None:
        n = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
        for s in range(n + 1):
            t = s / n
            ix, iy = int(round(x0 + (x1 - x0) * t)), int(round(y0 + (y1 - y0) * t))
            self.add(ix, iy, col, a)
            if thick > 1.4:
                self.add(ix + 1, iy, col, a * 0.6)
                self.add(ix, iy + 1, col, a * 0.6)
            if thick > 2.6:
                self.add(ix - 1, iy, col, a * 0.45)
                self.add(ix, iy - 1, col, a * 0.45)
                self.add(ix + 1, iy + 1, col, a * 0.35)
                self.add(ix - 1, iy - 1, col, a * 0.35)

    def save_png(self, path: str | Path) -> None:
        Path(path).write_bytes(_png_bytes(self.w, self.h, self.buf))


def _mix(c0, c1, t: float):
    return tuple(int(c0[i] + (c1[i] - c0[i]) * t) for i in range(3))


# 每一层插值折线的颜色：控制多边形 → 青 → 紫 → 粉 → 金
LEVEL_COLORS = [(210, 220, 255), (125, 211, 252), (167, 139, 250), (244, 114, 182), (251, 191, 36),
                (52, 211, 153), (253, 224, 71), (248, 113, 113), (196, 181, 253)]


def render_preview(path: str | Path, w: int = 960, h: int = 600, n_points: int = 6, t: float = 0.38) -> None:
    """离屏渲染：6 个控制点的五次贝塞尔曲线，画出全部递推层与 t 处的构造点。"""
    pts = default_points(n_points, w, h)
    img = Raster(w, h)
    # 淡淡的点阵背景
    for gy in range(30, h, 40):
        for gx in range(20, w, 40):
            img.add(gx, gy, (70, 80, 130), 0.55)
    # 曲线：按 t 做青→粉渐变，并带柔光
    curve = sample_curve(pts, 260)
    for i, (a, b) in enumerate(zip(curve, curve[1:])):
        col = _mix((110, 220, 255), (255, 130, 190), i / (len(curve) - 2))
        img.line(a[0], a[1], b[0], b[1], col, 0.95, 3.2)
        img.glow(b[0], b[1], 7, col, 0.28)
    # 全部递推层
    levels = de_casteljau(pts, t)
    for depth in range(1, len(levels)):
        col = LEVEL_COLORS[depth % len(LEVEL_COLORS)]
        lv = levels[depth]
        for a, b in zip(lv, lv[1:]):
            img.line(a[0], a[1], b[0], b[1], col, 0.85, 2.0)
        for p in lv:
            img.glow(p[0], p[1], 11 if depth == len(levels) - 1 else 8, col, 0.9)
    # 控制多边形与控制点
    for a, b in zip(pts, pts[1:]):
        img.line(a[0], a[1], b[0], b[1], (120, 132, 180), 0.42)
    for i, p in enumerate(pts):
        col = (255, 255, 255) if i in (0, len(pts) - 1) else (165, 180, 252)
        img.glow(p[0], p[1], 15, col, 0.9)
        img.glow(p[0], p[1], 6, (12, 16, 40), 1.0)
    bx, by = levels[-1][0]
    img.glow(bx, by, 22, (255, 240, 170), 0.95)
    img.save_png(path)


# ====================================================================
#  Tkinter 界面
# ====================================================================
def run_gui() -> None:
    import tkinter as tk
    import time

    BG, PANEL, TXT, MUTED, ACCENT = "#070916", "#0e1330", "#e8ecff", "#8d97c4", "#7dd3fc"
    W, H, BAR = 1000, 640, 66
    rng = random.Random()
    root = tk.Tk()
    root.title("贝塞尔曲线构造 · de Casteljau")
    root.configure(bg=BG)
    root.resizable(False, False)
    cw, ch = W, H - BAR
    canvas = tk.Canvas(root, width=cw, height=ch, bg=BG, highlightthickness=0)
    canvas.pack(side="top")

    st = {"n": 6, "t": 0.0, "dir": 1, "speed": 0.35, "paused": False,
          "points": default_points(6, cw, ch), "drag": -1, "last": 0.0}

    def set_count(n: int) -> None:
        st["n"] = n
        st["points"] = default_points(n, cw, ch)
        st["drag"] = -1

    # ---------------- 底部控制条 ----------------
    bar = tk.Frame(root, bg=PANEL)
    bar.place(x=0, y=ch, width=W, height=BAR)
    bs = dict(relief="flat", cursor="hand2", bg="#1b2350", fg=TXT, activebackground=ACCENT, padx=10, pady=4)
    run_btn = tk.Button(bar, text="暂停", command=lambda: toggle_run(), **bs)
    run_btn.pack(side="right", padx=(4, 12), pady=12)
    tk.Button(bar, text="重置", command=lambda: (set_count(st["n"]), st.update(t=0.0, dir=1)), **bs).pack(side="right", padx=4, pady=12)
    tk.Button(bar, text="随机控制点", command=lambda: st.update(points=random_points(st["n"], cw, ch, rng)), **bs).pack(side="right", padx=4, pady=12)

    def toggle_run() -> None:
        st["paused"] = not st["paused"]
        run_btn.configure(text="继续" if st["paused"] else "暂停")

    def add_scale(label: str, lo: float, hi: float, init: float, res: float, fmt, setter) -> None:
        tk.Label(bar, text=label, bg=PANEL, fg=MUTED, font=("TkDefaultFont", 9)).pack(side="left", padx=(12, 2))
        val = tk.Label(bar, text=fmt(init), bg=PANEL, fg=TXT, width=4, font=("TkFixedFont", 9))
        val.pack(side="left")
        s = tk.Scale(bar, from_=lo, to=hi, resolution=res, orient="horizontal", showvalue=0, length=110,
                     bg=PANEL, troughcolor="#1b2350", highlightthickness=0, activebackground=ACCENT,
                     command=lambda v, st_=setter, lb=val, f=fmt: (st_(float(v)), lb.configure(text=f(float(v)))))
        s.set(init)
        s.pack(side="left", padx=(2, 0))

    add_scale("控制点", MIN_POINTS, MAX_POINTS, 6, 1, lambda v: f"{int(v)} 个", lambda v: set_count(int(v)))
    add_scale("速度", 0.1, 1.5, 0.35, 0.05, lambda v: f"{v:.2f}", lambda v: st.__setitem__("speed", v))
    add_scale("t", 0.0, 1.0, 0.0, 0.01, lambda v: f"{v:.2f}", lambda v: (st.update(t=v, paused=True), run_btn.configure(text="继续")))

    # ---------------- 鼠标拖拽控制点 ----------------
    def on_down(e) -> None:
        i = nearest_index(st["points"], (e.x, e.y), 24)
        if i >= 0:
            st["drag"] = i

    def on_move(e) -> None:
        if st["drag"] >= 0:
            st["points"][st["drag"]] = (min(max(e.x, 20), cw - 20), min(max(e.y, 20), ch - 20))

    canvas.bind("<Button-1>", on_down)
    canvas.bind("<B1-Motion>", on_move)
    canvas.bind("<ButtonRelease-1>", lambda _e: st.__setitem__("drag", -1))

    # ---------------- 绘制 ----------------
    def draw() -> None:
        pts, t = st["points"], st["t"]
        canvas.delete("all")
        canvas.create_rectangle(0, 0, cw, ch, fill=BG, outline="")
        for gy in range(30, ch, 40):
            for gx in range(20, cw, 40):
                canvas.create_rectangle(gx, gy, gx + 1, gy + 1, fill="#2a3158", outline="")
        # 曲线
        curve = sample_curve(pts, 120)
        for i, (a, b) in enumerate(zip(curve, curve[1:])):
            u = i / max(1, len(curve) - 2)
            r, g, bl = _mix((110, 220, 255), (255, 130, 190), u)
            canvas.create_line(a[0], a[1], b[0], b[1], fill=f"#{r:02x}{g:02x}{bl:02x}", width=3, capstyle="round")
        # 递推层
        levels = de_casteljau(pts, t)
        for depth in range(1, len(levels)):
            col = LEVEL_COLORS[depth % len(LEVEL_COLORS)]
            hexcol = f"#{col[0]:02x}{col[1]:02x}{col[2]:02x}"
            lv = levels[depth]
            if len(lv) > 1:
                flat: list[float] = []
                for p in lv:
                    flat += [p[0], p[1]]
                canvas.create_line(*flat, fill=hexcol, width=max(1, 3 - depth // 2))
            r = 7 if depth == len(levels) - 1 else 4
            for p in lv:
                canvas.create_oval(p[0] - r, p[1] - r, p[0] + r, p[1] + r, fill=hexcol, outline="")
        # 控制多边形与控制点
        flat = []
        for p in pts:
            flat += [p[0], p[1]]
        canvas.create_line(*flat, fill="#55608f", dash=(5, 4))
        for i, p in enumerate(pts):
            r = 8 if i == st["drag"] else 6
            fill = "#ffffff" if i in (0, len(pts) - 1) else "#a5b4fc"
            canvas.create_oval(p[0] - r, p[1] - r, p[0] + r, p[1] + r, fill=fill, outline="#0b1024", width=2)
        canvas.create_text(14, 14, anchor="nw", fill=TXT, font=("TkDefaultFont", 13, "bold"), text="贝塞尔曲线构造 · de Casteljau")
        canvas.create_text(cw - 14, 14, anchor="ne", fill=MUTED, font=("TkFixedFont", 10),
                           text=f"{st['n']} 个控制点（{st['n'] - 1} 次曲线）· t = {t:.2f} · 拖动圆点改形状")
        canvas.create_text(14, ch - 12, anchor="sw", fill=MUTED, font=("TkDefaultFont", 9),
                           text="每一层都是上一层的相邻点按 t 做线性插值；最下面的点就是曲线上的 B(t)")

    def tick() -> None:
        now = time.perf_counter()
        dt = min(0.05, now - st["last"]) if st["last"] else 0.0
        st["last"] = now
        if not st["paused"]:
            st["t"] += st["dir"] * st["speed"] * dt
            if st["t"] >= 1.0:
                st["t"], st["dir"] = 1.0, -1
            elif st["t"] <= 0.0:
                st["t"], st["dir"] = 0.0, 1
        draw()
        root.after(16, tick)

    def on_key(event) -> None:
        if event.keysym == "space":
            toggle_run()
        elif event.keysym.lower() == "r":
            set_count(st["n"])
            st.update(t=0.0, dir=1)

    root.bind("<space>", on_key)
    root.bind("r", on_key)
    root.bind("R", on_key)
    root.bind("<Escape>", lambda _e: root.quit())
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    tick()
    root.mainloop()


# ====================================================================
#  命令行入口
# ====================================================================
def smoke(samples: int = 40) -> int:
    """无头冒烟：验证 de Casteljau 与伯恩斯坦公式一致、端点插值、凸包性与层数。"""
    rng = random.Random(1234)
    for n in range(MIN_POINTS, MAX_POINTS + 1):
        pts = random_points(n, 900.0, 520.0, rng)
        for i in range(samples + 1):
            t = i / samples
            levels = de_casteljau(pts, t)
            assert len(levels) == n and all(len(lv) == n - d for d, lv in enumerate(levels)), "层数/每层点数不对"
            p = levels[-1][0]
            q = bernstein_point(pts, t)
            assert math.dist(p, q) < 1e-6, (n, t, p, q)
            xs, ys = [c[0] for c in pts], [c[1] for c in pts]
            assert min(xs) - 1e-6 <= p[0] <= max(xs) + 1e-6 and min(ys) - 1e-6 <= p[1] <= max(ys) + 1e-6, "贝塞尔曲线应落在控制点凸包内"
        assert math.dist(bezier_point(pts, 0.0), pts[0]) < 1e-9 and math.dist(bezier_point(pts, 1.0), pts[-1]) < 1e-9, "端点应插值控制点"
    # 共线等距控制点 → 退化为直线，中点应正好在正中
    line = [(0.0, 0.0), (50.0, 50.0), (100.0, 100.0), (150.0, 150.0)]
    assert math.dist(bezier_point(line, 0.5), (75.0, 75.0)) < 1e-9
    pts6 = default_points(6)
    print(f"smoke OK: {MAX_POINTS - MIN_POINTS + 1} 种阶数 × {samples + 1} 个 t，de Casteljau 与伯恩斯坦公式一致；"
          f"6 点曲线长度 {curve_length(pts6):.1f}px")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="贝塞尔曲线构造动画（Tkinter）")
    ap.add_argument("--smoke", action="store_true", help="无头冒烟：跑纯逻辑后退出")
    ap.add_argument("--samples", type=int, default=40, help="冒烟时 t 的采样数")
    ap.add_argument("--preview", default="", help="离屏渲染代表图到指定 PNG 路径后退出")
    args = ap.parse_args(argv)
    if args.smoke:
        return smoke(args.samples)
    if args.preview:
        render_preview(args.preview)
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
