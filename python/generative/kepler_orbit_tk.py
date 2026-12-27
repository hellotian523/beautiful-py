#!/usr/bin/env python3
"""开普勒行星轨道 —— 椭圆轨道 + 等面积定律的可视化（Tkinter）。

原理
----
行星绕恒星做椭圆运动，恒星位于椭圆的一个焦点上。开普勒方程把“平近点角” M（随时间匀速增长）
和“偏近点角” E 联系起来：
    M = E - e·sinE        （e 为离心率，0 ≤ e < 1）
给定 M 用牛顿迭代解出 E，就能得到轨道平面内的位置：
    x = a·(cosE - e)      y = a·√(1-e²)·sinE      （恒星在原点，近地点在 +x 方向）
把一整圈按时间等分成 K 份，每份时间里行星扫过的扇形面积都相同（开普勒第二定律）：
    ΔA = (a²√(1-e²)/2) · ΔM
所以行星在近日点跑得快、在远日点跑得慢，扇形“又短又胖”或“又长又细”，但面积始终相等。

操作
----
    python kepler_orbit_tk.py                  # 打开窗口（Tkinter）
    python kepler_orbit_tk.py --smoke          # 无头冒烟：只跑纯逻辑后退出
    python kepler_orbit_tk.py --preview out.png     # 离屏渲染代表图

窗口里：滑杆调「离心率 e / 速度」，按钮「暂停 / 重置 / 等面积扇形开关」，空格暂停，R 重置，Esc 退出。
"""
from __future__ import annotations

import argparse
import math
import struct
import sys
import zlib
from pathlib import Path

TAU = 2.0 * math.pi
SLICES = 28            # 一整圈按时间等分的份数（扇形数量）


# ====================================================================
#  纯逻辑
# ====================================================================
def solve_kepler(mean_anomaly: float, e: float, iters: int = 40) -> float:
    """牛顿迭代解 M = E - e·sinE，返回偏近点角 E。"""
    if not 0.0 <= e < 1.0:
        raise ValueError("离心率需满足 0 ≤ e < 1")
    m = mean_anomaly % TAU
    ecc = m + e * math.sin(m) + 0.5 * e * e * math.sin(2.0 * m)   # 三步起步，e→0.9 也收敛得很快
    for _ in range(iters):
        f = ecc - e * math.sin(ecc) - m
        fp = 1.0 - e * math.cos(ecc)
        delta = f / fp
        ecc -= delta
        if abs(delta) < 1e-13:
            break
    return ecc


def orbit_state(a: float, e: float, mean_anomaly: float) -> dict:
    """返回行星在给定平近点角处的状态：E、真近点角、极径、坐标与线速度大小。"""
    E = solve_kepler(mean_anomaly, e)
    b = a * math.sqrt(1.0 - e * e)
    x, y = a * (math.cos(E) - e), b * math.sin(E)
    r = a * (1.0 - e * math.cos(E))
    nu = math.atan2(math.sqrt(1.0 - e * e) * math.sin(E), math.cos(E) - e)
    speed = math.sqrt(2.0 / r - 1.0 / a)          # 活力公式（μ = 1）
    return {"E": E, "nu": nu, "r": r, "x": x, "y": y, "speed": speed}


def orbit_ellipse(a: float, e: float, samples: int = 240) -> list[tuple[float, float]]:
    b = a * math.sqrt(1.0 - e * e)
    return [(a * (math.cos(TAU * i / samples) - e), b * math.sin(TAU * i / samples)) for i in range(samples)]


def sector_polygon(a: float, e: float, m0: float, m1: float, steps: int = 48) -> list[tuple[float, float]]:
    """从平近点角 m0 到 m1 的扇形边界：原点 → 轨道弧 → 回到原点。"""
    pts = [(0.0, 0.0)]
    for i in range(steps + 1):
        st = orbit_state(a, e, m0 + (m1 - m0) * i / steps)
        pts.append((st["x"], st["y"]))
    return pts


def sector_area(a: float, e: float, d_m: float) -> float:
    """时间跨度对应平近点角增量 d_m 时扫过的精确面积：ΔA = a²√(1-e²)/2 · ΔM。"""
    return 0.5 * a * a * math.sqrt(1.0 - e * e) * abs(d_m)


def polygon_area(poly: list[tuple[float, float]]) -> float:
    """鞋带公式求多边形面积（用来数值验证等面积定律）。"""
    s = 0.0
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        s += x0 * y1 - x1 * y0
    return abs(s) * 0.5


def sweep_check(a: float, e: float, slices: int = 12) -> list[float]:
    """把一整圈（M ∈ [0, 2π]）等分 slices 份，返回每份的数值扇形面积。"""
    return [polygon_area(sector_polygon(a, e, TAU * i / slices, TAU * (i + 1) / slices)) for i in range(slices)]


def orbital_period(a: float) -> float:
    return TAU * math.sqrt(a ** 3)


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
    def __init__(self, w: int, h: int, top=(9, 12, 32), bottom=(3, 4, 12)):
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
                self.add(ix - 1, iy, col, a * 0.4)
                self.add(ix, iy - 1, col, a * 0.4)

    def fill_poly(self, poly: list[tuple[float, float]], col, a: float = 0.3) -> None:
        """扫描线填充多边形（奇偶规则）。"""
        if len(poly) < 3:
            return
        ys = [p[1] for p in poly]
        y0, y1 = max(0, int(min(ys))), min(self.h - 1, int(max(ys)) + 1)
        n = len(poly)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            xs: list[float] = []
            for i in range(n):
                xa, ya = poly[i]
                xb, yb = poly[(i + 1) % n]
                if (ya <= yc < yb) or (yb <= yc < ya):
                    xs.append(xa + (yc - ya) * (xb - xa) / (yb - ya))
            xs.sort()
            for j in range(0, len(xs) - 1, 2):
                for x in range(max(0, int(math.ceil(xs[j]))), min(self.w - 1, int(xs[j + 1])) + 1):
                    self.add(x, y, col, a)

    def save_png(self, path: str | Path) -> None:
        Path(path).write_bytes(_png_bytes(self.w, self.h, self.buf))


def render_preview(path: str | Path, w: int = 960, h: int = 600, e: float = 0.62,
                   a: float = 1.0, upto: float = 4.35) -> None:
    """离屏渲染：e=0.62 的椭圆轨道，28 个等时扇形交替着色，行星拖着轨迹停在 M=upto 处。"""
    img = Raster(w, h)
    # 星点背景
    for i in range(140):
        fx = (math.sin(i * 127.1) * 43758.5) % 1.0
        fy = (math.sin(i * 311.7) * 12345.678) % 1.0
        img.add(int(fx * w), int(fy * h), (150, 165, 230), 0.35 + 0.3 * ((i % 4) / 3))
    s = min(w * 0.86 / (2.0 * a * (1.0 + e) + 0.25), h * 0.86 / (2.0 * a * math.sqrt(1 - e * e) + 0.25))
    cx, cy = w * 0.5 - a * e * s, h * 0.5

    def to_px(p: tuple[float, float]) -> tuple[float, float]:
        return (cx + p[0] * s, cy - p[1] * s)

    # 等时扇形
    for i in range(SLICES):
        m0, m1 = TAU * i / SLICES, TAU * (i + 1) / SLICES
        poly = [to_px(p) for p in sector_polygon(a, e, m0, m1, 16)]
        col = (80, 190, 255) if i % 2 == 0 else (255, 170, 90)
        swept = m0 < upto
        img.fill_poly(poly, col, 0.42 if swept else 0.16)
    # 轨道
    ell = [to_px(p) for p in orbit_ellipse(a, e, 360)]
    for p, q in zip(ell, ell[1:] + ell[:1]):
        img.line(p[0], p[1], q[0], q[1], (190, 205, 255), 0.8, 2.0)
    # 行星轨迹
    trail: list[tuple[float, float]] = []
    for i in range(91):
        st_i = orbit_state(a, e, upto * i / 90)
        trail.append(to_px((st_i["x"], st_i["y"])))
    for i, (p, q) in enumerate(zip(trail, trail[1:])):
        u = i / 89
        img.line(p[0], p[1], q[0], q[1], (int(255), int(190 - 80 * u), int(120 + 80 * u)), 0.85, 3.0)
        img.glow(q[0], q[1], 6, (255, 200, 140), 0.25)
    # 恒星与行星
    img.glow(cx, cy, 95, (255, 150, 40), 0.42)
    img.glow(cx, cy, 46, (255, 190, 70), 0.8)
    img.glow(cx, cy, 22, (255, 245, 210), 1.0)
    st = orbit_state(a, e, upto)
    px, py = to_px((st["x"], st["y"]))
    img.glow(px, py, 34, (120, 210, 255), 0.75)
    img.glow(px, py, 12, (235, 250, 255), 1.0)
    img.save_png(path)


# ====================================================================
#  Tkinter 界面
# ====================================================================
def run_gui() -> None:
    import tkinter as tk
    import time

    BG, PANEL, TXT, MUTED, ACCENT = "#060917", "#0e1330", "#e8ecff", "#8d97c4", "#7dd3fc"
    W, H, BAR = 1000, 640, 66
    root = tk.Tk()
    root.title("开普勒行星轨道 · Kepler Orbit")
    root.configure(bg=BG)
    root.resizable(False, False)
    cw, ch = W, H - BAR
    canvas = tk.Canvas(root, width=cw, height=ch, bg=BG, highlightthickness=0)
    canvas.pack(side="top")

    A = 1.0
    st = {"e": 0.55, "speed": 0.22, "M": 0.0, "paused": False, "wedges": True, "last": 0.0, "trail": [], "last_rev": -1}

    # ---------------- 底部控制条 ----------------
    bar = tk.Frame(root, bg=PANEL)
    bar.place(x=0, y=ch, width=W, height=BAR)
    bs = dict(relief="flat", cursor="hand2", bg="#1b2350", fg=TXT, activebackground=ACCENT, padx=10, pady=4)
    run_btn = tk.Button(bar, text="暂停", command=lambda: toggle_run(), **bs)
    run_btn.pack(side="right", padx=(4, 12), pady=12)
    tk.Button(bar, text="重置", command=lambda: reset(), **bs).pack(side="right", padx=4, pady=12)
    wedge_btn = tk.Button(bar, text="等面积扇形：开", command=lambda: toggle_wedges(), **bs)
    wedge_btn.pack(side="right", padx=4, pady=12)

    def reset() -> None:
        st.update(M=0.0, trail=[], last_rev=-1)

    def toggle_run() -> None:
        st["paused"] = not st["paused"]
        run_btn.configure(text="继续" if st["paused"] else "暂停")

    def toggle_wedges() -> None:
        st["wedges"] = not st["wedges"]
        wedge_btn.configure(text=f"等面积扇形：{'开' if st['wedges'] else '关'}")

    def add_scale(label: str, lo: float, hi: float, init: float, res: float, fmt, setter) -> None:
        tk.Label(bar, text=label, bg=PANEL, fg=MUTED, font=("TkDefaultFont", 9)).pack(side="left", padx=(12, 2))
        val = tk.Label(bar, text=fmt(init), bg=PANEL, fg=TXT, width=5, font=("TkFixedFont", 9))
        val.pack(side="left")
        s = tk.Scale(bar, from_=lo, to=hi, resolution=res, orient="horizontal", showvalue=0, length=120,
                     bg=PANEL, troughcolor="#1b2350", highlightthickness=0, activebackground=ACCENT,
                     command=lambda v, st_=setter, lb=val, f=fmt: (st_(float(v)), lb.configure(text=f(float(v)))))
        s.set(init)
        s.pack(side="left", padx=(2, 0))

    add_scale("离心率 e", 0.0, 0.88, 0.55, 0.01, lambda v: f"{v:.2f}", lambda v: (st.__setitem__("e", v), reset()))
    add_scale("速度", 0.03, 0.8, 0.22, 0.01, lambda v: f"{v:.2f}", lambda v: st.__setitem__("speed", v))

    def view(e: float) -> tuple[float, float, float]:
        s = min((cw - 60) / (2.0 * A * (1.0 + e) + 0.15), (ch - 50) / (2.0 * A * math.sqrt(1.0 - e * e) + 0.15))
        cx = cw * 0.5 - A * e * s          # 让椭圆的“外接框”居中：恒星（焦点）偏左
        return s, cx, ch * 0.5

    def to_px(p: tuple[float, float], s: float, cx: float, cy: float) -> tuple[float, float]:
        return (cx + p[0] * s, cy - p[1] * s)

    def draw() -> None:
        e, M = st["e"], st["M"]
        s, cx, cy = view(e)
        canvas.delete("all")
        canvas.create_rectangle(0, 0, cw, ch, fill=BG, outline="")
        canvas.create_text(14, 14, anchor="nw", fill=TXT, font=("TkDefaultFont", 13, "bold"), text="开普勒行星轨道")
        # 等时扇形
        if st["wedges"]:
            rev = M % TAU
            for i in range(SLICES):
                m0, m1 = TAU * i / SLICES, TAU * (i + 1) / SLICES
                poly = sector_polygon(A, e, m0, m1, 12)
                flat: list[float] = []
                for p in poly:
                    flat += list(to_px(p, s, cx, cy))
                swept = m0 < rev
                fill = ("#0e5f8a" if i % 2 == 0 else "#8a5a1e") if swept else ("#0a1a30" if i % 2 == 0 else "#1c1712")
                canvas.create_polygon(*flat, fill=fill, outline="", stipple="gray25" if not swept else "")
        # 轨道椭圆
        ell = orbit_ellipse(A, e, 180)
        flat = []
        for p in ell:
            flat += list(to_px(p, s, cx, cy))
        flat += flat[:2]
        canvas.create_line(*flat, fill="#b8c6ff", width=2)
        # 轨迹
        if len(st["trail"]) > 1:
            tf: list[float] = []
            for p in st["trail"]:
                tf += list(to_px(p, s, cx, cy))
            canvas.create_line(*tf, fill="#ffb45e", width=3, capstyle="round")
        # 恒星（焦点）
        sx, sy = to_px((0.0, 0.0), s, cx, cy)
        canvas.create_oval(sx - 34, sy - 34, sx + 34, sy + 34, fill="", outline="#7a3b06")
        canvas.create_oval(sx - 18, sy - 18, sx + 18, sy + 18, fill="#fb923c", outline="#fde68a", width=2)
        canvas.create_oval(sx - 9, sy - 9, sx + 9, sy + 9, fill="#fff7d6", outline="")
        # 行星
        now = orbit_state(A, e, M)
        px, py = to_px((now["x"], now["y"]), s, cx, cy)
        canvas.create_oval(px - 12, py - 12, px + 12, py + 12, fill="#0ea5e9", outline="#e0f2fe", width=2)
        canvas.create_oval(px - 5, py - 6, px + 2, py + 1, fill="#bae6fd", outline="")
        canvas.create_line(sx, sy, px, py, fill="#3b4a80", dash=(3, 5))
        # 读数
        peri = A * (1 - e)
        canvas.create_text(cw - 14, 14, anchor="ne", fill=ACCENT, font=("TkFixedFont", 10),
                           text=f"e = {e:.2f} · 周期 T = {orbital_period(A):.2f}（a = 1）")
        canvas.create_text(cw - 14, 36, anchor="ne", fill=MUTED, font=("TkFixedFont", 10),
                           text=f"极径 r = {now['r']:.3f} · 速度 v = {now['speed']:.3f}（近日点 {peri:.2f} / 远日点 {A * (1 + e):.2f}）")
        canvas.create_text(cw - 14, 58, anchor="ne", fill=MUTED, font=("TkFixedFont", 10),
                           text=f"每格扇形：ΔM = 2π/{SLICES} → ΔA = {sector_area(A, e, TAU / SLICES):.4f}（处处相等）")

    def tick() -> None:
        now_t = time.perf_counter()
        dt = min(0.05, now_t - st["last"]) if st["last"] else 0.0
        st["last"] = now_t
        if not st["paused"]:
            st["M"] += TAU * st["speed"] * dt
            rev = int(st["M"] // TAU)
            if rev != st["last_rev"]:
                st["last_rev"] = rev
                st["trail"] = []                    # 每绕完一圈清一次轨迹
            st_now = orbit_state(A, st["e"], st["M"])
            st["trail"].append((st_now["x"], st_now["y"]))
            if len(st["trail"]) > 260:
                del st["trail"][:-260]
        draw()
        root.after(16, tick)

    def on_key(event) -> None:
        if event.keysym == "space":
            toggle_run()
        elif event.keysym.lower() == "r":
            reset()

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
def smoke(slices: int = 12) -> int:
    """无头冒烟：验证开普勒方程求解精度、等面积定律与活力公式。"""
    for e in (0.0, 0.2, 0.55, 0.8, 0.9):
        for k in range(24):
            M = TAU * k / 24
            E = solve_kepler(M, e)
            assert abs(E - e * math.sin(E) - M) < 1e-10, (e, M, E)
        st = orbit_state(1.0, e, 0.7)
        assert abs(math.hypot(st["x"], st["y"]) - st["r"]) < 1e-9
        assert abs(st["r"] - (1.0 - e * math.cos(st["E"]))) < 1e-9
        # 等面积定律：数值扇形面积应一致，且与解析值一致（相对误差 < 0.5%）
        areas = sweep_check(1.0, e, slices)
        exact = sector_area(1.0, e, TAU / slices)
        rel = [abs(x - exact) / exact for x in areas]
        assert max(rel) < 5e-3, (e, rel)
        assert (max(areas) - min(areas)) / exact < 5e-3, (e, areas)
    # 近日点比远日点快：v_peri / v_aph = (1+e)/(1-e)
    e = 0.6
    v_peri = orbit_state(1.0, e, 0.0)["speed"]
    v_aph = orbit_state(1.0, e, math.pi)["speed"]
    assert abs(v_peri / v_aph - (1 + e) / (1 - e)) < 1e-9
    print(f"smoke OK: 5 种离心率 × 24 个平近点角，开普勒方程残差 < 1e-10；e=0.6 时 {slices} 份等时扇形面积一致"
          f"（ΔA≈{sector_area(1.0, e, TAU / slices):.4f}），近日点/远日点速度比 = {v_peri / v_aph:.2f}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="开普勒行星轨道（Tkinter）")
    ap.add_argument("--smoke", action="store_true", help="无头冒烟：跑纯逻辑后退出")
    ap.add_argument("--slices", type=int, default=12, help="冒烟时等分的份数")
    ap.add_argument("--preview", default="", help="离屏渲染代表图到指定 PNG 路径后退出")
    args = ap.parse_args(argv)
    if args.smoke:
        return smoke(args.slices)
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
