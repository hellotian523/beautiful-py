#!/usr/bin/env python3
"""弹簧质点波动机 —— 一串由弹簧相连的小球如何传递波动（Tkinter）。

原理
----
把一根“弦”看成 N 个质量为 1 的质点，相邻质点用劲度系数 k 的弹簧相连、两端固定。对第 i 个质点：
    m·a_i = k·(y_{i-1} - y_i) + k·(y_{i+1} - y_i) - c·v_i
即     a_i = k·(y_{i-1} + y_{i+1} - 2y_i) - c·v_i
这就是一维离散波动方程（显式蛙跳积分）。一个局部的脉冲会向两边分裂成两列行波，撞到固定端后
反相反弹；波速约等于 √k（张力越大传得越快）。当 k 足够大且初值是一条正弦驻波时，
整条链会保持形状原地上下振动。

操作
----
    python spring_wave_tk.py                  # 打开窗口（Tkinter）
    python spring_wave_tk.py --smoke          # 无头冒烟：只跑纯逻辑后退出
    python spring_wave_tk.py --preview out.png     # 离屏渲染代表图

窗口里：滑杆调「张力 k / 阻尼 / 质点数」，按钮「脉冲 / 双脉冲对撞 / 驻波 / 暂停 / 重置」；
在画布上点击可按下垂高度“拨动”弦；空格暂停，R 重置，Esc 退出。
"""
from __future__ import annotations

import argparse
import math
import random
import struct
import sys
import zlib
from pathlib import Path

MAX_SPEED = 400.0          # 质点速度上限，极端参数下也不会数值爆炸


# ====================================================================
#  纯逻辑：弹簧质点链
# ====================================================================
class SpringString:
    """两端固定的质点-弹簧链（一维离散波动方程）。"""

    def __init__(self, n: int = 81, stiffness: float = 1.5, damping: float = 0.05):
        self.n = max(5, int(n))
        self.k = float(stiffness)
        self.c = float(damping)
        self.y = [0.0] * self.n
        self.v = [0.0] * self.n
        self.time = 0.0

    def reset(self) -> None:
        for i in range(self.n):
            self.y[i] = 0.0
            self.v[i] = 0.0
        self.time = 0.0

    def pulse(self, pos: float = 0.5, amp: float = 24.0, width: float = 0.045) -> None:
        """在相对位置 pos∈(0,1) 处加一个高斯形位移脉冲（两端保持固定）。"""
        for i in range(1, self.n - 1):
            u = i / (self.n - 1)
            self.y[i] += amp * math.exp(-((u - pos) / width) ** 2)

    def standing(self, amp: float = 22.0, lobes: int = 3) -> None:
        """驻波初值：y_i = amp·sin(lobes·π·u)，每个质点的初速度为 0。"""
        self.reset()
        for i in range(self.n):
            u = i / (self.n - 1)
            self.y[i] = amp * math.sin(lobes * math.pi * u)

    def step(self, dt: float) -> None:
        """推进 dt 秒（内部按稳定子步长细分）。"""
        if dt <= 0:
            return
        # 子步长取得比较保守：显式积分在 h·ω_max = 0.08×2 = 0.16 时能量振荡只有千分之几
        h_max = 0.08 / math.sqrt(max(self.k, 1e-6))
        n_sub = max(1, min(64, int(math.ceil(dt / h_max))))
        h = dt / n_sub
        n, k, c = self.n, self.k, self.c
        for _ in range(n_sub):
            y, v = self.y, self.v
            prev = y[:]                       # 用同一时刻的位移算加速度（避免原地更新导致能量漂移）
            for i in range(1, n - 1):
                a = k * (prev[i - 1] + prev[i + 1] - 2.0 * prev[i]) - c * v[i]
                nv = v[i] + a * h
                if nv > MAX_SPEED:
                    nv = MAX_SPEED
                elif nv < -MAX_SPEED:
                    nv = -MAX_SPEED
                v[i] = nv
                y[i] = prev[i] + nv * h
            y[0] = y[-1] = 0.0
            v[0] = v[-1] = 0.0
        self.time += dt

    def energy(self) -> tuple[float, float]:
        """返回 (动能, 势能)。"""
        kinetic = 0.5 * sum(v * v for v in self.v)
        potential = 0.5 * self.k * sum((self.y[i + 1] - self.y[i]) ** 2 for i in range(self.n - 1))
        return kinetic, potential

    def profile(self) -> list[float]:
        return list(self.y)


def two_pulses(s: SpringString, amp: float = 24.0) -> None:
    """双脉冲对撞：左右各放一个等幅脉冲，相向传播、相遇后叠加再分开。"""
    s.pulse(0.22, amp, 0.04)
    s.pulse(0.78, amp, 0.04)


def random_pluck(s: SpringString, rng: random.Random | None = None, amp: float = 24.0) -> None:
    rng = rng or random.Random()
    for _ in range(3):
        s.pulse(rng.uniform(0.15, 0.85), rng.uniform(-amp, amp), rng.uniform(0.03, 0.06))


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
    def __init__(self, w: int, h: int, top=(8, 12, 34), bottom=(3, 4, 12)):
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

    def save_png(self, path: str | Path) -> None:
        Path(path).write_bytes(_png_bytes(self.w, self.h, self.buf))


def _vel_color(v: float) -> tuple[int, int, int]:
    """速度 → 颜色：向上（负方向）青蓝，向下暖橙，静止近白。"""
    s = max(-1.0, min(1.0, v / 60.0))
    if s >= 0:
        return (int(235 + 20 * s), int(235 - 80 * s), int(255 - 160 * s))
    return (int(235 + 20 * -s), int(235 - 30 * -s), int(255 - 220 * -s))


def render_preview(path: str | Path, w: int = 960, h: int = 600) -> None:
    """离屏渲染：在链的左段放一个高斯脉冲，演化约 9 秒后画出弹簧锯齿、彩色小球与残影。"""
    s = SpringString(n=81, stiffness=3.0, damping=0.012)
    s.pulse(0.2, 25.0, 0.045)
    img = Raster(w, h)
    margin, y0, amp_px = 56, h * 0.5, 3.25
    n, span = s.n, w - 2 * margin
    xs = [margin + span * i / (n - 1) for i in range(n)]

    def sample_ghosts(t_end: float, frames: int = 5) -> list[list[float]]:
        ghosts = []
        dt = t_end / frames
        for _ in range(frames):
            s.step(dt)
            ghosts.append(list(s.y))
        return ghosts

    ghosts = sample_ghosts(9.0, 6)
    s.step(0.55 * 9.0 / 6)                        # 让最终状态落在残影之间
    prof = s.profile()

    # 参考基线
    img.line(margin - 20, y0, w - margin + 20, y0, (60, 74, 128), 0.6)
    # 残影（越早越淡）
    for gi, g in enumerate(ghosts):
        a = 0.10 + 0.05 * gi
        for i, (px, py) in enumerate(zip(xs, g)):
            img.add(int(px), int(round(y0 + py * amp_px)), (110, 140, 230), a)
    # 弹簧：相邻小球之间的锯齿线
    for i in range(n - 1):
        x_a, y_a = xs[i], y0 + prof[i] * amp_px
        x_b, y_b = xs[i + 1], y0 + prof[i + 1] * amp_px
        dx, dy = x_b - x_a, y_b - y_a
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln, dx / ln
        segs = 10
        px, py = x_a, y_a
        for k in range(1, segs + 1):
            t = k / segs
            off = 0.0 if k == segs else (6.0 if k % 2 else -6.0)
            qx, qy = x_a + dx * t + nx * off, y_a + dy * t + ny * off
            img.line(px, py, qx, qy, (86, 104, 176), 0.6)
            px, py = qx, qy
    # 小球：按速度上色并带柔光
    for i in range(n):
        x, y = xs[i], y0 + prof[i] * amp_px
        col = _vel_color(s.v[i])
        img.glow(x, y, 15, col, 0.55)
        img.glow(x, y, 5.5, (255, 255, 255), 0.85)
    img.save_png(path)


# ====================================================================
#  Tkinter 界面
# ====================================================================
def run_gui() -> None:
    import tkinter as tk
    import time

    BG, PANEL, TXT, MUTED, ACCENT = "#060916", "#0e1330", "#e8ecff", "#8d97c4", "#7dd3fc"
    W, H, BAR = 1000, 640, 66
    rng = random.Random()
    root = tk.Tk()
    root.title("弹簧质点波动机 · Spring Wave Machine")
    root.configure(bg=BG)
    root.resizable(False, False)
    cw, ch = W, H - BAR
    canvas = tk.Canvas(root, width=cw, height=ch, bg=BG, highlightthickness=0)
    canvas.pack(side="top")

    st = {"n": 81, "k": 1.5, "c": 0.05, "rate": 1.0, "paused": False, "last": 0.0,
          "restart": 0.0, "pattern": "pulse"}
    string = SpringString(st["n"], st["k"], st["c"])

    def preset(kind: str) -> None:
        st["pattern"] = kind
        string.reset()
        if kind == "pulse":
            string.pulse(0.28, 24.0, 0.045)
        elif kind == "collide":
            two_pulses(string)
        elif kind == "standing":
            string.standing(22.0, 3)
        elif kind == "random":
            random_pluck(string)
        elif kind == "clear":
            pass

    # ---------------- 底部控制条 ----------------
    bar = tk.Frame(root, bg=PANEL)
    bar.place(x=0, y=ch, width=W, height=BAR)
    bs = dict(relief="flat", cursor="hand2", bg="#1b2350", fg=TXT, activebackground=ACCENT, padx=8, pady=4)
    run_btn = tk.Button(bar, text="暂停", command=lambda: toggle_run(), **bs)
    run_btn.pack(side="right", padx=(4, 10), pady=12)
    tk.Button(bar, text="重置", command=lambda: string.reset(), **bs).pack(side="right", padx=3, pady=12)
    for kind, label in (("pulse", "脉冲"), ("collide", "对撞"), ("standing", "驻波"), ("random", "乱拨")):
        tk.Button(bar, text=label, command=lambda k=kind: preset(k), **bs).pack(side="right", padx=3, pady=12)

    def toggle_run() -> None:
        st["paused"] = not st["paused"]
        run_btn.configure(text="继续" if st["paused"] else "暂停")

    def add_scale(label: str, lo: float, hi: float, init: float, res: float, fmt, setter) -> None:
        tk.Label(bar, text=label, bg=PANEL, fg=MUTED, font=("TkDefaultFont", 9)).pack(side="left", padx=(10, 2))
        val = tk.Label(bar, text=fmt(init), bg=PANEL, fg=TXT, width=4, font=("TkFixedFont", 9))
        val.pack(side="left")
        s = tk.Scale(bar, from_=lo, to=hi, resolution=res, orient="horizontal", showvalue=0, length=86,
                     bg=PANEL, troughcolor="#1b2350", highlightthickness=0, activebackground=ACCENT,
                     command=lambda v, st_=setter, lb=val, f=fmt: (st_(float(v)), lb.configure(text=f(float(v)))))
        s.set(init)
        s.pack(side="left", padx=(2, 0))

    def set_k(v: float) -> None:
        st["k"] = v
        string.k = v

    def set_c(v: float) -> None:
        st["c"] = v
        string.c = v

    def set_n(v: float) -> None:
        st["n"] = int(v)
        nonlocal string
        string = SpringString(st["n"], st["k"], st["c"])
        preset(st["pattern"] if st["pattern"] != "clear" else "pulse")

    add_scale("张力 k", 0.3, 4.0, 1.5, 0.1, lambda v: f"{v:.1f}", set_k)
    add_scale("阻尼", 0.0, 0.5, 0.05, 0.01, lambda v: f"{v:.2f}", set_c)
    add_scale("质点数", 31, 121, 81, 10, lambda v: f"{int(v)}", set_n)

    # ---------------- 画布交互：点击拨弦 ----------------
    margin, ampx = 56.0, 3.2

    def to_profile(e) -> tuple[float, float]:
        x0, x1 = margin, cw - margin
        pos = (e.x - x0) / (x1 - x0)
        # 鼠标在基线上方 → 向下拉（正位移），下方 → 向上推
        amp = max(-30.0, min(30.0, (e.y - ch * 0.5) / ampx))
        return pos, amp

    def on_click(e) -> None:
        pos, amp = to_profile(e)
        if 0.02 < pos < 0.98:
            string.pulse(pos, amp, 0.045)

    canvas.bind("<Button-1>", on_click)

    # ---------------- 绘制 ----------------
    def draw() -> None:
        n = string.n
        y0 = ch * 0.5
        xs = [margin + (cw - 2 * margin) * i / (n - 1) for i in range(n)]
        canvas.delete("all")
        canvas.create_rectangle(0, 0, cw, ch, fill=BG, outline="")
        # 固定端支柱
        canvas.create_line(margin, y0 - 90, margin, y0 + 90, fill="#55639a", width=3)
        canvas.create_line(cw - margin, y0 - 90, cw - margin, y0 + 90, fill="#55639a", width=3)
        canvas.create_line(margin - 16, y0, cw - margin + 16, y0, fill="#243056")
        # 弹簧锯齿
        for i in range(n - 1):
            xa, ya = xs[i], y0 + string.y[i] * ampx
            xb, yb = xs[i + 1], y0 + string.y[i + 1] * ampx
            dx, dy = xb - xa, yb - ya
            ln = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / ln, dx / ln
            segs = 8
            flat = [xa, ya]
            for k in range(1, segs):
                t = k / segs
                off = 5.0 if k % 2 else -5.0
                flat += [xa + dx * t + nx * off, ya + dy * t + ny * off]
            flat += [xb, yb]
            canvas.create_line(*flat, fill="#4c5ca0", width=1)
        # 小球（按速度上色，越快越亮）
        for i in range(n):
            x, y = xs[i], y0 + string.y[i] * ampx
            col = _vel_color(string.v[i])
            r = 4.0 if n > 61 else 5.5
            canvas.create_oval(x - r, y - r, x + r, y + r, fill=f"#{col[0]:02x}{col[1]:02x}{col[2]:02x}", outline="")
        ke, pe = string.energy()
        canvas.create_text(14, 14, anchor="nw", fill=TXT, font=("TkDefaultFont", 13, "bold"), text="弹簧质点波动机")
        canvas.create_text(cw - 14, 14, anchor="ne", fill=MUTED, font=("TkFixedFont", 10),
                           text=f"t = {string.time:5.1f}s · 波速 ≈ √k = {math.sqrt(string.k):.2f} 格/秒 · 质点数 {n}")
        canvas.create_text(cw - 14, 36, anchor="ne", fill=MUTED, font=("TkFixedFont", 10),
                           text=f"动能 {ke:8.1f} · 势能 {pe:8.1f} · 总能量 {ke + pe:8.1f}")
        canvas.create_text(14, ch - 12, anchor="sw", fill=MUTED, font=("TkDefaultFont", 9),
                           text="点击画布拨动弦：基线上方=向下拉，下方=向上推")

    def tick() -> None:
        now = time.perf_counter()
        dt = min(0.05, now - st["last"]) if st["last"] else 0.0
        st["last"] = now
        if not st["paused"]:
            string.step(dt * 3.2 * st["rate"])      # 模拟时间约为真实时间的 3.2 倍，波动更直观
        draw()
        root.after(16, tick)

    def on_key(event) -> None:
        if event.keysym == "space":
            toggle_run()
        elif event.keysym.lower() == "r":
            string.reset()
            preset(st["pattern"] if st["pattern"] != "clear" else "pulse")

    root.bind("<space>", on_key)
    root.bind("r", on_key)
    root.bind("R", on_key)
    root.bind("<Escape>", lambda _e: root.quit())
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    preset("pulse")
    tick()
    root.mainloop()


# ====================================================================
#  命令行入口
# ====================================================================
def smoke(seconds: float = 4.0) -> int:
    """无头冒烟：能量守恒（无阻尼）、阻尼耗散、对称传播、驻波形状与数值稳定。"""
    # 1) 无阻尼时总能量近似守恒（显式积分有微小振荡，允许 2% 漂移）
    s = SpringString(61, 2.0, 0.0)
    s.pulse(0.3, 20.0, 0.05)
    e0 = sum(s.energy())
    peak = 0.0
    steps = 400
    for _ in range(steps):
        s.step(seconds / steps)
        e = sum(s.energy())
        peak = max(peak, abs(e - e0))
    assert peak / e0 < 0.02, ("能量漂移过大", peak / e0)
    # 2) 有阻尼时能量单调衰减
    s2 = SpringString(61, 2.0, 0.3)
    s2.pulse(0.3, 20.0, 0.05)
    es = [sum(s2.energy())]
    for _ in range(120):
        s2.step(seconds / 120)
        es.append(sum(s2.energy()))
    assert es[-1] < es[0] * 0.35 and all(b <= a + 1e-9 for a, b in zip(es, es[1:])), ("阻尼应使能量单调下降", es[0], es[-1])
    # 3) 对称初值 → 保持左右对称；两端固定
    s3 = SpringString(81, 1.5, 0.0)
    s3.pulse(0.5, 24.0, 0.05)
    for _ in range(200):
        s3.step(seconds / 200)
        for i in range(s3.n):
            assert abs(s3.y[i] - s3.y[s3.n - 1 - i]) < 1e-9, "对称初值应保持对称"
        assert s3.y[0] == 0.0 and s3.y[-1] == 0.0
    # 4) 驻波：每个质点的位移始终不超过初值振幅（同相振动）
    s4 = SpringString(81, 3.0, 0.0)
    s4.standing(22.0, 3)
    base = s4.profile()
    for _ in range(200):
        s4.step(seconds / 200)
        for i in range(1, s4.n - 1):
            assert abs(s4.y[i] / (base[i] or 1e-9)) <= 1.02 or abs(base[i]) < 1e-6
    # 5) 波前传播：左段脉冲（第 36 个质点）在 4.5 秒后应传到 10 格以外（k=6.25 → 波速 2.5 格/秒）
    s5 = SpringString(81, 6.25, 0.0)
    s5.pulse(0.45, 24.0, 0.04)
    far0 = max(abs(v) for v in s5.y[46:52])
    s5.step(4.5)
    far1 = max(abs(v) for v in s5.y[46:52])
    assert far0 < 0.01 and far1 > 0.3, ("波应沿链传播", far0, far1)
    print(f"smoke OK: 无阻尼能量漂移 {peak / e0 * 100:.3f}% · 阻尼后能量 {es[0]:.1f}→{es[-1]:.1f} · 对称/驻波/行波检查通过"
          f"（n=61, k=2.0, {seconds}s）")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="弹簧质点波动机（Tkinter）")
    ap.add_argument("--smoke", action="store_true", help="无头冒烟：跑纯逻辑后退出")
    ap.add_argument("--seconds", type=float, default=4.0, help="冒烟模拟时长（秒）")
    ap.add_argument("--preview", default="", help="离屏渲染代表图到指定 PNG 路径后退出")
    args = ap.parse_args(argv)
    if args.smoke:
        return smoke(args.seconds)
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
