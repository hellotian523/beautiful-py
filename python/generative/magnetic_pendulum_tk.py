#!/usr/bin/env python3
"""磁摆混沌盆地 —— 甩出的摆锤最后停在哪块磁铁上？（Tkinter）

原理
----
一个摆锤悬在原点上方，同时被三块固定磁铁吸引：
    a = -ω²·r - c·v + Σ g_k·(m_k - r) / |m_k - r|³
第一项是重力恢复力（把摆锤拉回悬点正下方），第二项是空气阻尼，第三项是三块磁铁各自
按平方反比施加的磁力。气泵把摆锤甩出去以后，它最终会停在其中一块磁铁正上方——但停在哪一块，
对初始位置极其敏感：三块磁铁「势力范围」的边界是一条分形曲线，相邻两点的落点可能截然不同。

程序同时放出最多 64 个摆锤（初值只差一点点），用 RK4 积分并留下彩色轨迹；轨迹颜色就是
它最后归属的磁铁，于是许多条轨迹会把分形盆地「画」出来。点击画面可在任意位置撒下一批新摆锤。

操作
----
    python magnetic_pendulum_tk.py                  # 打开窗口（Tkinter）
    python magnetic_pendulum_tk.py --smoke          # 无头冒烟：只跑纯逻辑后退出
    python magnetic_pendulum_tk.py --preview out.png  # 离屏渲染代表图

窗口里：滑杆调「磁力强度 / 阻尼 / 每批摆数 / 速度」；按钮「暂停 / 重置 / 清空轨迹 / 换一批」；
点击画布在点击处撒下一批摆锤；空格暂停，R 重置，C 清空轨迹，Esc 退出。
"""
from __future__ import annotations

import argparse
import math
import random
import struct
import sys
import zlib
from pathlib import Path

MAX_PENDULUMS = 64          # 同时存在的摆锤上限（粒子上限）
MAX_HISTORY = 420           # 保留的历史轨迹条数上限
TRAIL_POINTS = 90           # 每条轨迹最多保留的点数（重采样后）
SUBSTEP = 0.004             # RK4 子步长上限（秒）
SOFT2 = 0.0036              # 磁力软化长度²（摆锤贴近磁铁时力不再发散，数值更稳）

# 三块磁铁：位置（数学坐标，y 向上）、强度、颜色
MAGNET_COLORS = ((96, 165, 250), (251, 146, 60), (244, 114, 182))


def default_magnets() -> list[tuple[float, float, float]]:
    """三块磁铁均匀分布在半径 0.95 的圆上，夹角 120°。"""
    out = []
    for k in range(3):
        a = math.pi / 2 + k * 2 * math.pi / 3
        out.append((0.95 * math.cos(a), 0.95 * math.sin(a), 0.62))
    return out


# ====================================================================
#  纯逻辑：单个磁摆 + 摆锤群
# ====================================================================
class MagneticPendulum:
    """一个带阻尼的磁摆，状态 (x, y, vx, vy)，单位制下摆长与重力取 1。"""

    def __init__(self, x: float, y: float, magnets, strength: float = 1.0,
                 damping: float = 0.09, omega2: float = 0.32):
        self.x, self.y, self.vx, self.vy = x, y, 0.0, 0.0
        self.magnets = magnets            # [(mx, my, g), ...]
        self.strength = strength          # 磁力总强度倍率
        self.damping = damping            # 阻尼系数 c
        self.omega2 = omega2              # 重力恢复力 ω²
        self.time = 0.0
        self.calm = 0.0                   # 连续“停稳”累计时间
        self.settled = False
        self.basin = -1                   # 最终归属磁铁下标（未定 = -1）

    def accel(self, x: float, y: float, vx: float, vy: float) -> tuple[float, float]:
        ax = -self.omega2 * x - self.damping * vx
        ay = -self.omega2 * y - self.damping * vy
        s = self.strength
        for mx, my, g in self.magnets:
            dx, dy = mx - x, my - y
            d2 = dx * dx + dy * dy + SOFT2
            f = g * s / (d2 * math.sqrt(d2))
            ax += dx * f
            ay += dy * f
        return ax, ay

    def step(self, dt: float) -> None:
        """推进 dt 秒：内部按 SUBSTEP 细分，每个子步用经典 RK4。"""
        if dt <= 0.0 or self.settled:
            return
        n = max(1, min(40, int(math.ceil(dt / SUBSTEP))))
        h = dt / n
        for _ in range(n):
            x, y, vx, vy = self.x, self.y, self.vx, self.vy
            a1x, a1y = self.accel(x, y, vx, vy)
            a2x, a2y = self.accel(x + vx * h / 2, y + vy * h / 2, vx + a1x * h / 2, vy + a1y * h / 2)
            a3x, a3y = self.accel(x + (vx + a1x * h / 2) * h / 2, y + (vy + a1y * h / 2) * h / 2,
                                  vx + a2x * h / 2, vy + a2y * h / 2)
            a4x, a4y = self.accel(x + (vx + a2x * h) * h, y + (vy + a2y * h) * h,
                                  vx + a3x * h, vy + a3y * h)
            self.x = x + (vx + (a1x + a2x + a3x) / 6 * h) * h
            self.y = y + (vy + (a1y + a2y + a3y) / 6 * h) * h
            self.vx = vx + (a1x + 2 * a2x + 2 * a3x + a4x) / 6 * h
            self.vy = vy + (a1y + 2 * a2y + 2 * a3y + a4y) / 6 * h
            self.time += h
            # 数值保护：极端参数下把状态拉回有界区域
            sp = math.hypot(self.vx, self.vy)
            if sp > 24.0:
                self.vx *= 24.0 / sp
                self.vy *= 24.0 / sp
            r = math.hypot(self.x, self.y)
            if r > 6.0:
                self.x *= 6.0 / r
                self.y *= 6.0 / r
            # 停稳判据：已贴近某块磁铁且低速振荡，或几乎完全静止；连续满足 0.4 秒才算数，
            # 避免摆锤在大幅度摆动经过折返点时被误判
            speed = math.hypot(self.vx, self.vy)
            near = False
            for mx, my, _g in self.magnets:
                if (mx - self.x) ** 2 + (my - self.y) ** 2 < 0.25 * 0.25:
                    near = True
                    break
            if (near and speed < 0.9) or speed < 0.05:
                self.calm += h
            else:
                self.calm = 0.0
        self._check_settled()

    def _check_settled(self) -> None:
        if self.settled:
            return
        if (self.time > 0.8 and self.calm > 0.4) or self.time > 14.0:
            self.settled = True
            self.basin = self.nearest_magnet()

    def nearest_magnet(self) -> int:
        """用「磁力最大」判定归属：f ∝ g / d²，即比较 g / |m - r|²。"""
        best, bf = 0, -1.0
        for i, (mx, my, g) in enumerate(self.magnets):
            d2 = (mx - self.x) ** 2 + (my - self.y) ** 2 + SOFT2
            f = g / d2
            if f > bf:
                best, bf = i, f
        return best

    def kinetic(self) -> float:
        return 0.5 * (self.vx * self.vx + self.vy * self.vy)


def trail_color(basin: int, alpha: float = 1.0) -> str:
    r, g, b = MAGNET_COLORS[basin % 3]
    r = int(r * alpha)
    g = int(g * alpha)
    b = int(b * alpha)
    return f"#{r:02x}{g:02x}{b:02x}"


class PendulumSwarm:
    """管理一批摆锤与它们的轨迹，按批撒落、自动补新。"""

    def __init__(self, magnets=None, strength: float = 1.0, damping: float = 0.09, seed: int = 20260801):
        self.magnets = list(magnets or default_magnets())
        self.strength = strength
        self.damping = damping
        self.rng = random.Random(seed)
        self.batch = 24
        self.active: list[MagneticPendulum] = []
        self.trails: list[list[tuple[float, float]]] = []     # 与 active 一一对应
        self.history: list[tuple[int, list[tuple[float, float]]]] = []   # 已完成的轨迹 (basin, pts)
        self.born = 0
        self.batches = 0
        self.reset()

    # ---------- 撒落 ----------
    def spawn(self, n: int, cx: float = 0.0, cy: float = 1.15, spread: float = 0.55) -> None:
        room = MAX_PENDULUMS - len(self.active)
        if room <= 0:
            return                        # 已达粒子上限，不再撒落
        n = max(1, min(int(n), room))
        for _ in range(n):
            a = self.rng.uniform(0.0, math.tau)
            r = spread * math.sqrt(self.rng.random())
            p = MagneticPendulum(cx + r * math.cos(a), cy + r * math.sin(a) * 0.75,
                                 self.magnets, self.strength, self.damping)
            self.active.append(p)
            self.trails.append([])
            self.born += 1
        self.batches += 1

    def reset(self) -> None:
        self.active.clear()
        self.trails.clear()
        self.history.clear()
        self.born = 0
        self.batches = 0
        self.spawn(self.batch, 0.0, 0.0, 0.45)

    def clear_trails(self) -> None:
        self.history.clear()

    # ---------- 推进 ----------
    def step(self, dt: float) -> None:
        if dt <= 0.0:
            return
        for i, p in enumerate(self.active):
            p.step(dt)
            tr = self.trails[i]
            tr.append((p.x, p.y))
            if len(tr) > TRAIL_POINTS * 3:
                tr[:] = tr[::3]
        self._reap()

    def _reap(self) -> None:
        keep_a, keep_t = [], []
        for p, tr in zip(self.active, self.trails):
            if p.settled:
                pts = _decimate(tr, TRAIL_POINTS)
                if len(pts) >= 2:
                    self.history.append((p.basin, pts))
                if len(self.history) > MAX_HISTORY:
                    del self.history[:len(self.history) - MAX_HISTORY]
            else:
                keep_a.append(p)
                keep_t.append(tr)
        self.active, self.trails = keep_a, keep_t
        if not self.active:
            # 全部落定后自动换一批，轨迹继续累积成分形盆地
            self.spawn(self.batch, 0.0, 0.0, 0.45)


def _decimate(pts: list[tuple[float, float]], limit: int) -> list[tuple[float, float]]:
    if len(pts) <= limit:
        return list(pts)
    step = len(pts) / limit
    out = [pts[int(i * step)] for i in range(limit)]
    out[-1] = pts[-1]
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
    def __init__(self, w: int, h: int, top=(8, 10, 26), bottom=(3, 4, 12)):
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

    def line(self, x0: float, y0: float, x1: float, y1: float, col, a: float = 1.0) -> None:
        n = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
        for s in range(n + 1):
            t = s / n
            self.add(int(round(x0 + (x1 - x0) * t)), int(round(y0 + (y1 - y0) * t)), col, a)

    def save_png(self, path: str | Path) -> None:
        Path(path).write_bytes(_png_bytes(self.w, self.h, self.buf))


def render_preview(path: str | Path, w: int = 960, h: int = 600) -> None:
    """离屏海报：沿半径 1.2 的圆弧放出 21 个摆锤（强度略高、阻尼略低），画出各自的轨迹与落点。"""
    magnets = default_magnets()
    rng = random.Random(7)
    sw = PendulumSwarm(magnets, strength=1.15, damping=0.055, seed=20260801)
    sw.active.clear()
    sw.trails.clear()
    for i in range(21):
        a = math.radians(8 + i * (360.0 / 21))
        rr = 1.28 if i % 2 else 1.12
        p = MagneticPendulum(rr * math.cos(a) + rng.uniform(-0.04, 0.04), rr * math.sin(a) + rng.uniform(-0.04, 0.04),
                             magnets, 1.15, 0.055)
        sw.active.append(p)
        sw.trails.append([(p.x, p.y)])
    for _ in range(1500):
        sw.step(0.01)
        if not sw.active:
            break
    img = Raster(w, h)
    cx, cy, sc = w * 0.5, h * 0.5 + 6, min(w, h) * 0.255

    def sx(x: float) -> float:
        return cx + x * sc

    def sy(y: float) -> float:
        return cy - y * sc

    # 悬点支杆
    img.line(cx, 26, cx, cy, (46, 54, 96), 0.6)
    img.glow(cx, cy, 16, (150, 170, 230), 0.5)
    # 轨迹
    for basin, pts in sw.history:
        col = MAGNET_COLORS[basin % 3]
        scr = [(sx(x), sy(y)) for x, y in pts]
        for (x0, y0), (x1, y1) in zip(scr, scr[1:]):
            img.line(x0, y0, x1, y1, col, 0.34)
        ex, ey = scr[-1]
        img.glow(ex, ey, 9, col, 0.9)
        img.glow(ex, ey, 3.2, (255, 255, 255), 0.8)
    # 磁铁
    for i, (mx, my, _g) in enumerate(magnets):
        col = MAGNET_COLORS[i]
        img.glow(sx(mx), sy(my), 44, col, 0.55)
        img.glow(sx(mx), sy(my), 13, (255, 255, 255), 0.95)
    # 淡圈
    for rr in (0.45, 0.9, 1.35):
        for k in range(240):
            a0, a1 = k / 240 * math.tau, (k + 1) / 240 * math.tau
            img.add(int(sx(rr * math.cos(a0))), int(sy(rr * math.sin(a0))), (60, 72, 130), 0.35)
            img.add(int(sx(rr * math.cos(a1))), int(sy(rr * math.sin(a1))), (60, 72, 130), 0.35)
    img.save_png(path)


# ====================================================================
#  Tkinter 界面
# ====================================================================
def run_gui() -> None:
    import time
    import tkinter as tk

    BG, PANEL, TXT, MUTED, ACCENT = "#060814", "#10142e", "#e9edff", "#8d97c4", "#7dd3fc"
    W, H, BAR = 1000, 640, 70
    cw, ch = W, H - BAR
    sc = min(cw, ch) * 0.255
    cx, cy = cw * 0.5, ch * 0.5 + 6
    to_x = lambda x: cx + x * sc
    to_y = lambda y: cy - y * sc
    from_x = lambda px: (px - cx) / sc
    from_y = lambda py: (cy - py) / sc

    root = tk.Tk()
    root.title("磁摆混沌盆地 · Magnetic Pendulum")
    root.configure(bg=BG)
    root.resizable(False, False)
    canvas = tk.Canvas(root, width=cw, height=ch, bg=BG, highlightthickness=0)
    canvas.pack(side="top")

    st = {"strength": 1.0, "damping": 0.09, "batch": 24, "speed": 1.0, "paused": False,
          "last": 0.0, "fps": 0.0, "spawn_cx": 0.0, "spawn_cy": 0.0}
    swarm = PendulumSwarm(strength=st["strength"], damping=st["damping"])
    swarm.batch = st["batch"]

    def apply_params() -> None:
        swarm.strength = st["strength"]
        swarm.damping = st["damping"]
        swarm.batch = st["batch"]
        for p in swarm.active:
            p.strength = st["strength"]
            p.damping = st["damping"]

    def respawn() -> None:
        swarm.active.clear()
        swarm.trails.clear()
        swarm.spawn(st["batch"], st["spawn_cx"], st["spawn_cy"], 0.45)

    # ---------------- 底部控制条 ----------------
    bar = tk.Frame(root, bg=PANEL)
    bar.place(x=0, y=ch, width=W, height=BAR)
    bs = dict(relief="flat", cursor="hand2", bg="#1c2452", fg=TXT, activebackground=ACCENT, padx=7, pady=4)
    run_btn = tk.Button(bar, text="暂停", command=lambda: toggle_run(), **bs)
    run_btn.pack(side="right", padx=(4, 10), pady=14)
    def reset_all() -> None:
        st["spawn_cx"], st["spawn_cy"] = 0.0, 0.0
        apply_params()
        swarm.reset()

    tk.Button(bar, text="重置", command=reset_all, **bs).pack(side="right", padx=3, pady=14)
    tk.Button(bar, text="清空轨迹", command=lambda: swarm.clear_trails(), **bs).pack(side="right", padx=3, pady=14)
    tk.Button(bar, text="换一批", command=lambda: respawn(), **bs).pack(side="right", padx=3, pady=14)

    def toggle_run() -> None:
        st["paused"] = not st["paused"]
        run_btn.configure(text="继续" if st["paused"] else "暂停")

    def add_scale(label: str, lo: float, hi: float, init: float, res: float, fmt, setter) -> None:
        tk.Label(bar, text=label, bg=PANEL, fg=MUTED, font=("TkDefaultFont", 9)).pack(side="left", padx=(8, 2))
        val = tk.Label(bar, text=fmt(init), bg=PANEL, fg=TXT, width=4, font=("TkFixedFont", 9))
        val.pack(side="left")
        s = tk.Scale(bar, from_=lo, to=hi, resolution=res, orient="horizontal", showvalue=0, length=74,
                     bg=PANEL, troughcolor="#1c2452", highlightthickness=0, activebackground=ACCENT,
                     command=lambda v, st_=setter, lb=val, f=fmt: (st_(float(v)), lb.configure(text=f(float(v)))))
        s.set(init)
        s.pack(side="left", padx=(2, 0))

    add_scale("磁力", 0.5, 2.5, 1.0, 0.05, lambda v: f"{v:.2f}", lambda v: (st.__setitem__("strength", v), apply_params()))
    add_scale("阻尼", 0.02, 0.4, 0.09, 0.01, lambda v: f"{v:.2f}", lambda v: (st.__setitem__("damping", v), apply_params()))
    add_scale("每批", 6, 64, 24, 2, lambda v: f"{int(v)}", lambda v: (st.__setitem__("batch", int(v)), apply_params()))
    add_scale("速度", 0.25, 3.0, 1.0, 0.05, lambda v: f"{v:.2f}", lambda v: st.__setitem__("speed", v))

    # ---------------- 画布交互：点击处撒落摆锤 ----------------
    def on_click(e) -> None:
        st["spawn_cx"], st["spawn_cy"] = from_x(e.x), from_y(e.y)
        swarm.active.clear()
        swarm.trails.clear()
        swarm.spawn(st["batch"], st["spawn_cx"], st["spawn_cy"], 0.45)

    canvas.bind("<Button-1>", on_click)
    canvas.bind("<Button-3>", lambda _e: swarm.clear_trails())      # 右键清空历史轨迹

    # ---------------- 绘制 ----------------
    def draw() -> None:
        canvas.delete("all")
        canvas.create_rectangle(0, 0, cw, ch, fill=BG, outline="")
        # 淡圈与悬点支杆
        for rr in (0.45, 0.9, 1.35):
            canvas.create_oval(to_x(-rr), to_y(rr), to_x(rr), to_y(-rr), outline="#1b2244")
        canvas.create_line(cx, 22, cx, cy, fill="#2c3664")
        canvas.create_oval(cx - 5, cy - 5, cx + 5, cy + 5, fill="#93a3d8", outline="")
        # 磁铁辉光
        for i, (mx, my, _g) in enumerate(swarm.magnets):
            r, gg, b = MAGNET_COLORS[i]
            for rad, frac in ((46, 0.10), (30, 0.16), (18, 0.28)):
                col = f"#{int(r * frac + 6):02x}{int(gg * frac + 8):02x}{int(b * frac + 16):02x}"
                canvas.create_oval(to_x(mx) - rad, to_y(my) - rad, to_x(mx) + rad, to_y(my) + rad, fill=col, outline="")
            canvas.create_oval(to_x(mx) - 6, to_y(my) - 6, to_x(mx) + 6, to_y(my) + 6, fill="#ffffff", outline="")
            canvas.create_text(to_x(mx), to_y(my) + 34, text="ABC"[i], fill=trail_color(i, 0.95), font=("TkDefaultFont", 11, "bold"))
        # 历史轨迹（越旧越淡）
        hist = swarm.history
        n_hist = len(hist)
        for idx, (basin, pts) in enumerate(hist):
            age = (idx + 1) / max(1, n_hist)
            col = trail_color(basin, 0.28 + 0.5 * age)
            flat = []
            for x, y in pts:
                flat.extend((to_x(x), to_y(y)))
            if len(flat) >= 4:
                canvas.create_line(*flat, fill=col, width=1)
            ex, ey = to_x(pts[-1][0]), to_y(pts[-1][1])
            canvas.create_oval(ex - 2.5, ey - 2.5, ex + 2.5, ey + 2.5, fill=col, outline="")
        # 当前摆锤与它们的轨迹
        for p, tr in zip(swarm.active, swarm.trails):
            basin = p.nearest_magnet()
            col = trail_color(basin, 0.9)
            flat = []
            for x, y in tr[-TRAIL_POINTS:]:
                flat.extend((to_x(x), to_y(y)))
            if len(flat) >= 4:
                canvas.create_line(*flat, fill=col, width=2)
            px, py = to_x(p.x), to_y(p.y)
            canvas.create_oval(px - 4, py - 4, px + 4, py + 4, fill="#ffffff", outline=col, width=2)
        # HUD
        canvas.create_text(14, 12, anchor="nw", fill=TXT, font=("TkDefaultFont", 13, "bold"), text="磁摆混沌盆地")
        canvas.create_text(cw - 14, 12, anchor="ne", fill=MUTED, font=("TkFixedFont", 10),
                           text=f"摆锤 {len(swarm.active):2d}/{MAX_PENDULUMS} · 历史轨迹 {len(swarm.history):3d}/{MAX_HISTORY} · FPS {st['fps']:4.1f}")
        canvas.create_text(cw - 14, 34, anchor="ne", fill=MUTED, font=("TkFixedFont", 10),
                           text=f"磁力 {st['strength']:.2f} · 阻尼 {st['damping']:.2f} · 第 {swarm.batches} 批 · 已释放 {swarm.born}")
        canvas.create_text(14, ch - 12, anchor="sw", fill=MUTED, font=("TkDefaultFont", 9),
                           text="轨迹颜色 = 最终停靠的磁铁；左键点击在该处撒下一批新摆锤，右键清空历史轨迹（空格暂停 / R 重置 / C 清空轨迹）")

    def tick() -> None:
        now = time.perf_counter()
        dt = min(0.05, now - st["last"]) if st["last"] else 0.0
        if st["last"]:
            fps = 1.0 / max(1e-3, now - st["last"])
            st["fps"] = st["fps"] * 0.9 + fps * 0.1 if st["fps"] else fps
        st["last"] = now
        if not st["paused"]:
            swarm.step(dt * 1.8 * st["speed"])
        draw()
        root.after(16, tick)

    def on_key(event) -> None:
        k = event.keysym.lower()
        if k == "space":
            toggle_run()
        elif k == "r":
            st["spawn_cx"], st["spawn_cy"] = 0.0, 0.0
            swarm.reset()
        elif k == "c":
            swarm.clear_trails()

    root.bind("<space>", on_key)
    root.bind("r", on_key)
    root.bind("R", on_key)
    root.bind("c", on_key)
    root.bind("C", on_key)
    root.bind("<Escape>", lambda _e: root.quit())
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    tick()
    root.mainloop()


# ====================================================================
#  无头冒烟
# ====================================================================
def smoke(seconds: float = 6.0) -> int:
    """无头冒烟：单磁铁归属、阻尼耗散、有界性、确定性复现与粒子上限。"""
    mags = default_magnets()
    # 1) 从每块磁铁正上方（半径 0.95 外侧一点）静止释放，应落回同一块磁铁
    for k, (mx, my, _g) in enumerate(mags):
        p = MagneticPendulum(mx * 1.05, my * 1.05, mags, 1.0, 0.3)
        for _ in range(1200):
            p.step(0.01)
            if p.settled:
                break
        assert p.settled and p.basin == k, ("应停在最近的磁铁上", k, p.basin, p.x, p.y)
    # 2) 有阻尼时总能量（动能 + 重力势能 + 软化磁势能）持续耗散；无阻尼时总能量近似守恒
    def total(qq: MagneticPendulum) -> float:
        return qq.kinetic() + 0.5 * qq.omega2 * (qq.x ** 2 + qq.y ** 2) - sum(
            g * qq.strength / math.sqrt((mx - qq.x) ** 2 + (my - qq.y) ** 2 + SOFT2) for mx, my, g in mags)
    p = MagneticPendulum(0.2, 1.3, mags, 1.0, 0.25)
    es = []
    for _ in range(60):
        p.step(0.05)
        es.append(total(p))
    assert es[-1] < es[0] - 1.0 and all(b <= a + 1e-6 for a, b in zip(es, es[1:])), ("阻尼应持续耗散能量", es[0], es[-1])
    q = MagneticPendulum(0.2, 1.3, mags, 1.0, 0.0)
    e0 = total(q)
    drift = 0.0
    for _ in range(200):
        q.step(0.02)
        drift = max(drift, abs(total(q) - e0) / max(1.0, abs(e0)))
    assert drift < 5e-3, ("无阻尼时总能量应近似守恒", drift)
    # 3) 有界性 + 极限速度
    swarm = PendulumSwarm(mags, strength=2.5, damping=0.02, seed=5)
    swarm.batch = 64
    swarm.reset()
    assert len(swarm.active) <= MAX_PENDULUMS
    for _ in range(400):
        swarm.step(0.03)
        for pp in swarm.active:
            assert math.hypot(pp.x, pp.y) <= 6.01 and math.hypot(pp.vx, pp.vy) <= 24.01
    # 4) 同一种子两次运行轨迹完全一致（可复现）
    a = PendulumSwarm(mags, seed=99)
    b = PendulumSwarm(mags, seed=99)
    for s in (a, b):
        s.batch = 12
        s.reset()
        for _ in range(80):
            s.step(0.02)
    assert all(abs(pa.x - pb.x) < 1e-12 and abs(pa.y - pb.y) < 1e-12 for pa, pb in zip(a.active, b.active)), "同种子结果应一致"
    # 5) 历史轨迹受上限约束，批量撒落不超过粒子上限
    sw = PendulumSwarm(mags, seed=3)
    for _ in range(50):
        sw.spawn(80, 0.0, 1.2, 0.5)
        for _ in range(30):
            sw.step(0.05)
        assert len(sw.active) <= MAX_PENDULUMS and len(sw.history) <= MAX_HISTORY
    # 6) 混沌敏感性：两个相距 0.002 的初值，模拟后位置明显分开或落点不同
    p1 = MagneticPendulum(0.31, 0.83, mags, 1.0, 0.03)
    p2 = MagneticPendulum(0.312, 0.83, mags, 1.0, 0.03)
    for _ in range(1200):
        p1.step(0.01)
        p2.step(0.01)
    sep = math.hypot(p1.x - p2.x, p1.y - p2.y)
    assert sep > 0.05 or p1.basin != p2.basin, ("微小初值差应被放大", sep)
    print(f"smoke OK: 三块磁铁归属正确 · 阻尼总能量 {es[0]:.2f}→{es[-1]:.2f} · 无阻尼能量漂移 {drift * 100:.3f}% · "
          f"64 摆有界且历史≤{MAX_HISTORY} · 同种子可复现 · 初值敏感（间距放大到 {sep:.4f}）")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="磁摆混沌盆地（Tkinter）")
    ap.add_argument("--smoke", action="store_true", help="无头冒烟：跑纯逻辑后退出")
    ap.add_argument("--seconds", type=float, default=6.0, help="冒烟模拟时长（秒）")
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
