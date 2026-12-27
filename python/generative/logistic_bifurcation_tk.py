#!/usr/bin/env python3
"""逻辑斯蒂分岔图 —— 一个初中生都会写的公式，如何长出混沌（Tkinter）。

原理
----
最简单的种群模型：每年种群数量 x（0 到 1 之间）由上一年的数量决定
    x_{n+1} = r · x_n · (1 − x_n)
r 是「繁殖率」。看起来平平无奇，但随 r 变大，长期行为越来越离奇：
    r < 1        种群灭绝，x → 0
    1 < r < 3    x 稳定在不动点 1 − 1/r
    3 < r < 3.449  稳定解变成 2 周期（今年多、明年少）
    3.449 < r < 3.544  4 周期，随后 8 周期、16 周期……周期翻倍的间隔越来越短
    r ≈ 3.5699   周期无穷多，之后进入混沌区；其中还夹着周期 3、5、7 的「稳定窗口」
    r = 4        完全混沌，Lyapunov 指数等于 ln 2

程序对每一个 r 列算出一条轨道：先「预热」丢掉前几百个过渡点，再把随后若干个采样点
按高度堆进该列。点落得越多的地方越亮，于是 840 列拼出整张分岔图——右边那团雾就是混沌。
在画布上点一下可以放大到 (r, x) 的任意局部，看看放大的混沌里还藏着同样的结构。

操作
----
    python logistic_bifurcation_tk.py                  # 打开窗口（Tkinter）
    python logistic_bifurcation_tk.py --smoke          # 无头冒烟：只跑纯逻辑后退出
    python logistic_bifurcation_tk.py --preview out.png   # 离屏渲染代表图

窗口里：滑杆调「采样数 / 预热 / 速度 / 亮度」；按钮「暂停 / 放大 / 缩小 / 重置视图 / 重置」；
左键点击放大到该点，右键点击缩小；空格暂停，R 重置视图，+ / - 缩放，Esc 退出。
"""
from __future__ import annotations

import argparse
import math
import struct
import sys
import zlib
from pathlib import Path

MAX_CELLS = 420000          # 密度网格的格子总数上限（列 × 行）
MAX_POINTS = 480000         # 一次完整刷新最多迭代的采样点数（列 × 采样数）
MAX_SAMPLES = 420           # 每列采样数上限（预热后保留的轨道点数）
MAX_WARMUP = 1500           # 预热迭代上限
R_LIMIT = (-1.0, 4.4)       # 允许观察的 r 范围
X_LIMIT = (-0.2, 1.2)       # 允许观察的 x 范围


# ====================================================================
#  纯逻辑：轨道、Lyapunov 指数、周期
# ====================================================================
def step(x: float, r: float) -> float:
    return r * x * (1.0 - x)


def orbit(r: float, x0: float = 0.31, warmup: int = 300, samples: int = 64) -> list[float]:
    """迭代逻辑斯蒂映射：先预热 warmup 步，再返回随后 samples 个 x 值（逃逸时用最后的值补齐）。"""
    x = x0
    for _ in range(max(0, int(warmup))):
        x = step(x, r)
        if not (-1e6 < x < 1e6):              # r > 4 时会迅速发散到无穷
            break
    out = []
    for _ in range(max(1, int(samples))):
        if -1e6 < x < 1e6:
            x = step(x, r)
        out.append(x)
    return out


def lyapunov(r: float, x0: float = 0.31, warmup: int = 400, samples: int = 4000) -> float:
    """最大 Lyapunov 指数 λ = 平均 log|f'(x)|，f'(x) = r(1 − 2x)。λ>0 即混沌。"""
    x = x0
    for _ in range(max(0, int(warmup))):
        x = step(x, r)
    total, n = 0.0, 0
    tiny = 1e-300
    for _ in range(max(1, int(samples))):
        if not (-1e6 < x < 1e6):
            return float("inf")
        d = abs(r * (1.0 - 2.0 * x))
        total += math.log(d if d > tiny else tiny)
        x = step(x, r)
        n += 1
    return total / n


def detect_period(r: float, x0: float = 0.31, warmup: int = 3000, max_period: int = 64, tol: float = 1e-6) -> int:
    """返回轨道的周期长度；找不到 ≤ max_period 的周期（混沌或长周期）返回 0。"""
    x = x0
    for _ in range(warmup):
        x = step(x, r)
        if not (-1e6 < x < 1e6):
            return 0
    y = x
    for p in range(1, max_period + 1):
        y = step(y, r)
        if not (-1e6 < y < 1e6):
            return 0
        if abs(y - x) < tol:
            return p
    return 0


def is_chaotic(r: float) -> bool:
    return lyapunov(r) > 0.005


# ====================================================================
#  纯逻辑：分岔图的密度网格
# ====================================================================
class BifurcationMap:
    """cols 列（每列一个 r）× rows 行（x 的细分）的计数网格，逐列扫描、可随时中断。"""

    def __init__(self, cols: int = 840, rows: int = 480, r_range=(2.6, 4.0), x_range=(0.0, 1.0)):
        cols = max(32, int(cols))
        rows = max(24, int(rows))
        while cols * rows > MAX_CELLS:              # 超过格子上限就按比例缩小
            cols = max(32, int(cols * 0.9))
            rows = max(24, int(rows * 0.9))
        self.cols, self.rows = cols, rows
        self.set_view(*r_range, *x_range, keep=False)
        self.clear()

    # ---------- 视图 ----------
    def set_view(self, r0: float, r1: float, x0: float, x1: float, keep: bool = True) -> None:
        r0, r1 = sorted((float(r0), float(r1)))
        x0, x1 = sorted((float(x0), float(x1)))
        r0 = max(R_LIMIT[0], min(R_LIMIT[1] - 1e-6, r0))
        r1 = max(R_LIMIT[0] + 1e-6, min(R_LIMIT[1], r1))
        if r1 - r0 < 1e-4:
            r1 = min(R_LIMIT[1], r0 + 1e-4)
            r0 = r1 - 1e-4
        x0 = max(X_LIMIT[0], min(X_LIMIT[1] - 1e-6, x0))
        x1 = max(X_LIMIT[0] + 1e-6, min(X_LIMIT[1], x1))
        if x1 - x0 < 1e-4:
            x1 = min(X_LIMIT[1], x0 + 1e-4)
            x0 = x1 - 1e-4
        self.r0, self.r1, self.x0, self.x1 = r0, r1, x0, x1
        if keep:
            self.clear()

    def clear(self) -> None:
        n = self.cols * self.rows
        self.density = [0] * n
        self.col_max = [1] * self.cols        # 每列命中次数的峰值（用于归一化亮度）
        self.col_hits = [0] * self.cols
        self.cursor = 0                       # 下一列要扫描的下标

    @property
    def full_view(self) -> bool:
        return abs(self.r0 - R_LIMIT[0]) > 1e-9 or abs(self.x0 - X_LIMIT[0]) > 1e-9

    def column_r(self, c: int) -> float:
        return self.r0 + (self.r1 - self.r0) * c / max(1, self.cols - 1)

    def row_x(self, y: int) -> float:
        return self.x1 - (self.x1 - self.x0) * y / max(1, self.rows - 1)

    def x_to_row(self, x: float) -> int:
        return int((self.x1 - x) / (self.x1 - self.x0) * (self.rows - 1) + 0.5)

    def r_to_col(self, r: float) -> int:
        return int((r - self.r0) / (self.r1 - self.r0) * (self.cols - 1) + 0.5)

    # ---------- 扫描 ----------
    def scan_column(self, c: int, samples: int, warmup: int, x0: float = 0.5) -> None:
        """扫描第 c 列：迭代 r = column_r(c) 的轨道，把预热后的 samples 个采样点按高度计数。"""
        r = self.column_r(c)
        cols, rows = self.cols, self.rows
        x = x0
        for _ in range(warmup):
            x = r * x * (1.0 - x)
            if x < -1e-9 or x > 1.0 + 1e-9:       # r > 4：种群变负后发散，这一列没有落点
                return
        top = 0
        hits = 0
        h = self.x1 - self.x0
        base_row = self.x1 / h * (rows - 1) + 0.5
        for _ in range(samples):
            x = r * x * (1.0 - x)
            row = int(base_row - x / h * (rows - 1))
            if 0 <= row < rows:
                i = row * cols + c
                self.density[i] += 1
                hits += 1
        if hits:
            # 该列峰值：只看本列写入的格子
            for row in range(rows):
                v = self.density[row * cols + c]
                if v > top:
                    top = v
            self.col_max[c] = max(1, top)
            self.col_hits[c] = hits

    def advance(self, budget_cols: int, samples: int, warmup: int, x0: float = 0.5) -> int:
        """最多扫描 budget_cols 列，返回实际扫描的列数（到末尾提前停止）。"""
        samples = max(1, min(MAX_SAMPLES, int(samples)))
        warmup = max(0, min(MAX_WARMUP, int(warmup)))
        done = 0
        while done < budget_cols and self.cursor < self.cols:
            self.scan_column(self.cursor, samples, warmup, x0)
            self.cursor += 1
            done += 1
        return done

    def finished(self) -> bool:
        return self.cursor >= self.cols

    def level(self, x: int, y: int) -> float:
        """(列 x, 行 y) 的归一化亮度 0..1：按列内峰值归一化后取 0.55 次幂（弱化“亮点才亮”）。"""
        c = self.density[y * self.cols + x]
        if c <= 0:
            return 0.0
        lv = c / self.col_max[x]
        return lv ** 0.55 if lv < 1.0 else 1.0


def density_color(level: float, gain: float = 1.0) -> tuple[int, int, int]:
    """0..1 的密度亮度 → 分岔图配色（深蓝 → 紫 → 品红 → 橙 → 淡黄）。"""
    k = level * gain
    k = 0.0 if k < 0.0 else (1.0 if k > 1.0 else k)
    stops = ((0.0, (5, 7, 22)), (0.22, (38, 18, 96)), (0.45, (132, 34, 128)),
             (0.68, (224, 70, 96)), (0.86, (255, 160, 56)), (1.0, (255, 246, 200)))
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if k <= p1:
            f = (k - p0) / (p1 - p0) if p1 > p0 else 0.0
            return (int(c0[0] + (c1[0] - c0[0]) * f), int(c0[1] + (c1[1] - c0[1]) * f), int(c0[2] + (c1[2] - c0[2]) * f))
    return stops[-1][1]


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


def render_preview(path: str | Path, w: int = 960, h: int = 600) -> None:
    """离屏海报：r ∈ [2.6, 4.0]、x 方向取 [−0.05, 1.05]，整幅扫完再按 1.25 倍放大。"""
    bm = BifurcationMap(768, 480, r_range=(2.6, 4.0), x_range=(-0.06, 1.06))
    while not bm.finished():
        bm.advance(96, samples=380, warmup=320)
    buf = bytearray(w * h * 3)
    cols, rows = bm.cols, bm.rows
    # 先把密度网格转成 RGB 小图，再按最近邻放大到 960×600
    small = bytearray(cols * rows * 3)
    for y in range(rows):
        for x in range(cols):
            lv = bm.level(x, y)
            r, g, b = density_color(lv, 1.25) if lv > 0.0 else (5, 7, 22)
            i = (y * cols + x) * 3
            small[i], small[i + 1], small[i + 2] = r, g, b
    for py in range(h):
        sy = min(rows - 1, int(py * rows / h))
        for px in range(w):
            sx = min(cols - 1, int(px * cols / w))
            si = (sy * cols + sx) * 3
            di = (py * w + px) * 3
            buf[di], buf[di + 1], buf[di + 2] = small[si], small[si + 1], small[si + 2]
        # 底部画出 r 轴的刻度提示线（2.6 / 3.0 / 3.449 / 3.57 / 4.0）
        if py == h - 1:
            for tick, rr in (("", 3.0), ("", 3.449), ("", 3.5699)):
                tx = int((rr - bm.r0) / (bm.r1 - bm.r0) * (w - 1))
                for k in range(3):
                    if 0 <= tx + k < w:
                        di = (py * w + tx + k) * 3
                        buf[di], buf[di + 1], buf[di + 2] = 120, 140, 200
    Path(path).write_bytes(_png_bytes(w, h, buf))


# ====================================================================
#  Tkinter 界面
# ====================================================================
def run_gui() -> None:
    import time
    import tkinter as tk

    BG, PANEL, TXT, MUTED, ACCENT = "#05060f", "#0e1329", "#e9edff", "#8d97c4", "#f0abfc"
    W, H, BAR = 1000, 640, 70
    cw, ch = W, H - BAR
    root = tk.Tk()
    root.title("逻辑斯蒂分岔图 · Logistic Bifurcation")
    root.configure(bg=BG)
    root.resizable(False, False)
    canvas = tk.Canvas(root, width=cw, height=ch, bg=BG, highlightthickness=0)
    canvas.pack(side="top")

    bm = BifurcationMap(840, 480, r_range=(2.5, 4.0), x_range=(-0.04, 1.04))
    ox, oy = (cw - bm.cols) // 2, (ch - bm.rows) // 2 + 6
    photo = tk.PhotoImage(width=bm.cols, height=bm.rows)
    bg_hex = "#050716"
    photo.put("{" + " ".join([bg_hex] * bm.cols) + "}", to=(0, 0))
    st = {"samples": 200, "warmup": 260, "speed": 14, "gain": 1.15, "paused": False,
          "last": 0.0, "fps": 0.0, "dirty": True, "shown": 0}

    def to_map(e) -> tuple[float, float]:
        """画布坐标 → (r, x)。"""
        fx = (e.x - ox) / max(1, bm.cols - 1)
        fy = (e.y - oy) / max(1, bm.rows - 1)
        return bm.r0 + (bm.r1 - bm.r0) * fx, bm.x1 - (bm.x1 - bm.x0) * fy

    def repaint_columns(c0: int, c1: int) -> None:
        """把 [c0, c1) 这几列按当前密度重画进照片。"""
        if c1 <= c0:
            return
        cols, rows, gain = bm.cols, bm.rows, st["gain"]
        for y in range(rows):
            base = y * cols
            parts = []
            for c in range(c0, c1):
                n = bm.density[base + c]
                if n:
                    r, g, b = density_color((n / bm.col_max[c]) ** 0.55, gain)
                    parts.append(f"#{r:02x}{g:02x}{b:02x}")
                else:
                    parts.append(bg_hex)
            photo.put("{" + " ".join(parts) + "}", to=(c0, y))

    def repaint_all() -> None:
        for y in range(bm.rows):
            photo.put("{" + " ".join([bg_hex] * bm.cols) + "}", to=(0, y))
        repaint_columns(0, bm.cols)

    def restart() -> None:
        """视图或采样参数变了：清空密度、从头扫描。"""
        bm.clear()
        st["shown"] = 0
        st["dirty"] = True
        repaint_all()

    def zoom_at(cr: float, cx: float, factor: float) -> None:
        """以 (cr, cx) 为中心缩放视图：factor<1 放大，factor>1 缩小。"""
        hr = (bm.r1 - bm.r0) * 0.5 * factor
        hx = (bm.x1 - bm.x0) * 0.5 * factor
        cr0, cr1 = max(R_LIMIT[0], cr - hr), min(R_LIMIT[1], cr + hr)
        cx0, cx1 = max(X_LIMIT[0], cx - hx), min(X_LIMIT[1], cx + hx)
        bm.set_view(cr0, cr1, cx0, cx1)
        restart()

    def reset_view() -> None:
        bm.set_view(2.5, 4.0, -0.04, 1.04)
        restart()

    # ---------------- 底部控制条 ----------------
    bar = tk.Frame(root, bg=PANEL)
    bar.place(x=0, y=ch, width=W, height=BAR)
    bs = dict(relief="flat", cursor="hand2", bg="#1c2452", fg=TXT, activebackground=ACCENT, padx=7, pady=4)
    run_btn = tk.Button(bar, text="暂停", command=lambda: toggle_run(), **bs)
    run_btn.pack(side="right", padx=(4, 10), pady=14)
    tk.Button(bar, text="重置", command=lambda: reset_view(), **bs).pack(side="right", padx=3, pady=14)
    tk.Button(bar, text="缩小", command=lambda: zoom_at((bm.r0 + bm.r1) * 0.5, (bm.x0 + bm.x1) * 0.5, 2.0), **bs).pack(side="right", padx=3, pady=14)
    tk.Button(bar, text="放大", command=lambda: zoom_at((bm.r0 + bm.r1) * 0.5, (bm.x0 + bm.x1) * 0.5, 0.5), **bs).pack(side="right", padx=3, pady=14)

    def toggle_run() -> None:
        st["paused"] = not st["paused"]
        run_btn.configure(text="继续" if st["paused"] else "暂停")

    def add_scale(label: str, lo: float, hi: float, init: float, res: float, fmt, setter) -> None:
        tk.Label(bar, text=label, bg=PANEL, fg=MUTED, font=("TkDefaultFont", 9)).pack(side="left", padx=(8, 2))
        val = tk.Label(bar, text=fmt(init), bg=PANEL, fg=TXT, width=4, font=("TkFixedFont", 9))
        val.pack(side="left")
        s = tk.Scale(bar, from_=lo, to=hi, resolution=res, orient="horizontal", showvalue=0, length=70,
                     bg=PANEL, troughcolor="#1c2452", highlightthickness=0, activebackground=ACCENT,
                     command=lambda v, st_=setter, lb=val, f=fmt: (st_(float(v)), lb.configure(text=f(float(v)))))
        s.set(init)
        s.pack(side="left", padx=(2, 0))

    def set_samples(v: float) -> None:
        st["samples"] = min(MAX_SAMPLES, int(v))
        st["dirty"] = True                       # 采样点数变了，已扫的列作废

    def set_warmup(v: float) -> None:
        st["warmup"] = min(MAX_WARMUP, int(v))
        st["dirty"] = True

    def set_gain(v: float) -> None:
        st["gain"] = v
        repaint_columns(0, bm.cursor)

    add_scale("采样", 40, 400, 200, 20, lambda v: f"{int(v)}", set_samples)
    add_scale("预热", 0, 1200, 260, 20, lambda v: f"{int(v)}", set_warmup)
    add_scale("速度", 2, 60, 14, 2, lambda v: f"{int(v)}", lambda v: st.__setitem__("speed", int(v)))
    add_scale("亮度", 0.5, 2.5, 1.15, 0.05, lambda v: f"{v:.2f}", set_gain)

    # ---------------- 画布交互：左键放大到点击处，右键缩小 ----------------
    def on_left(e) -> None:
        cr, cx = to_map(e)
        zoom_at(cr, cx, 0.42)

    def on_right(e) -> None:
        cr, cx = to_map(e)
        zoom_at(cr, cx, 2.2)

    canvas.bind("<Button-1>", on_left)
    canvas.bind("<Button-3>", on_right)

    canvas.create_image(ox, oy, anchor="nw", image=photo)
    hud_top = tk.Label(root, bg=BG, fg=TXT, font=("TkDefaultFont", 12, "bold"), anchor="w")
    hud_top.place(x=14, y=8)
    hud_bot = tk.Label(root, bg=BG, fg=MUTED, font=("TkFixedFont", 9), anchor="e")
    hud_bot.place(x=cw - 560, y=12, width=548)
    tk.Label(root, text="左键点击放大到该点 · 右键点击缩小 · 空格暂停 · R 重置视图 · +/- 缩放",
             bg=BG, fg=MUTED, font=("TkDefaultFont", 9)).place(x=ox + 4, y=ch - 22)

    # 网格边框与几个特征 r 值的刻度线
    canvas.create_rectangle(ox - 1, oy - 1, ox + bm.cols, oy + bm.rows, outline="#1c2452")

    def tick() -> None:
        now = time.perf_counter()
        if st["last"]:
            fps = 1.0 / max(1e-3, now - st["last"])
            st["fps"] = st["fps"] * 0.9 + fps * 0.1 if st["fps"] else fps
        st["last"] = now
        if not st["paused"]:
            if st["dirty"]:
                bm.clear()
                st["shown"] = 0
                st["dirty"] = False
                repaint_all()
            if not bm.finished():
                c0 = bm.cursor
                bm.advance(st["speed"], st["samples"], st["warmup"])
                repaint_columns(c0, bm.cursor)
                st["shown"] = bm.cursor
                pct = 100.0 * bm.cursor / bm.cols
                hud_top.configure(text=f"逻辑斯蒂分岔图   x→r·x·(1−x)   扫描 {bm.cursor}/{bm.cols} 列（{pct:5.1f}%）   "
                                       f"每列 {st['samples']} 点 · 预热 {st['warmup']} · {st['speed']} 列/帧")
                hud_bot.configure(text=f"视图 r∈[{bm.r0:.4f}, {bm.r1:.4f}] · x∈[{bm.x0:.3f}, {bm.x1:.3f}] · "
                                       f"采样点 {bm.cols}×{st['samples']}={bm.cols * st['samples']}/{MAX_POINTS} · FPS {st['fps']:4.1f}")
        root.after(16, tick)

    def on_key(event) -> None:
        k = event.keysym.lower()
        cr, cx = (bm.r0 + bm.r1) * 0.5, (bm.x0 + bm.x1) * 0.5
        if k == "space":
            toggle_run()
        elif k == "r":
            reset_view()
        elif k in ("plus", "equal", "kp_add"):
            zoom_at(cr, cx, 0.5)
        elif k in ("minus", "kp_subtract"):
            zoom_at(cr, cx, 2.0)

    root.bind("<space>", on_key)
    root.bind("r", on_key)
    root.bind("R", on_key)
    root.bind("plus", on_key)
    root.bind("equal", on_key)
    root.bind("minus", on_key)
    root.bind("KP_Add", on_key)
    root.bind("KP_Subtract", on_key)
    root.bind("<Escape>", lambda _e: root.quit())
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    tick()
    root.mainloop()


# ====================================================================
#  无头冒烟
# ====================================================================
def smoke(seconds: float = 6.0) -> int:
    """无头冒烟：不动点、倍周期序列、Lyapunov 指数、逃逸、密度网格与确定性。"""
    # 1) 不动点：r=2 → x*=0.5；r=0.5 → 灭绝；r=2.5 → x*=0.6
    tail = orbit(2.0, x0=0.1, warmup=200, samples=5)
    assert all(abs(v - 0.5) < 1e-12 for v in tail), ("r=2 应收敛到 0.5", tail)
    assert abs(orbit(0.5, x0=0.9, warmup=100, samples=1)[0]) < 1e-12, "r=0.5 应灭绝"
    assert abs(orbit(2.5, x0=0.2, warmup=200, samples=1)[0] - 0.6) < 1e-9, "r=2.5 应停在 0.6"
    # 2) 倍周期级联：周期 1 → 2 → 4 → 8 → 3（混沌区里的周期 3 窗口）
    periods = {2.9: 1, 3.05: 2, 3.3: 2, 3.5: 4, 3.555: 8, 3.83: 3, 3.74: 5}
    got = {}
    for r, want in periods.items():
        p = detect_period(r, warmup=6000, max_period=16, tol=1e-7)
        got[r] = p
        assert p == want, ("周期不符", r, p, want)
    # 3) Lyapunov 指数：r=4 等于 ln2；周期点处为负；混沌区 r=3.7 为正
    lam4 = lyapunov(4.0, x0=0.123456, warmup=500, samples=20000)
    assert abs(lam4 - math.log(2.0)) < 0.02, ("r=4 的 Lyapunov 应约为 ln2", lam4)
    lam2 = lyapunov(2.9, x0=0.3)
    lam_chaos = lyapunov(3.7, x0=0.3)
    assert lam2 < 0.0 < lam_chaos, ("Lyapunov 符号不符", lam2, lam_chaos)
    # 4) 不变区间与逃逸：0 ≤ r ≤ 4 时 x 永不离开 [0, 1]；r=4.1 会发散
    for r in (1.5, 3.2, 3.7, 4.0):
        xs = orbit(r, x0=0.37, warmup=50, samples=400)
        assert all(0.0 <= v <= 1.0 for v in xs), ("r≤4 时轨道应留在 [0,1]", r, min(xs), max(xs))
    assert any(v < 0.0 or v > 1.0 for v in orbit(4.1, x0=0.6, warmup=10, samples=60)), "r>4 时应逃逸"
    # 5) 密度网格：列映射、行映射、边界与扫描预算
    bm = BifurcationMap(120, 60, r_range=(2.5, 4.0), x_range=(0.0, 1.0))
    assert abs(bm.column_r(0) - 2.5) < 1e-12 and abs(bm.column_r(bm.cols - 1) - 4.0) < 1e-12, "列→r 映射不符"
    assert bm.x_to_row(1.0) == 0 and bm.x_to_row(0.0) == bm.rows - 1, "x→行 映射不符"
    done = bm.advance(7, samples=80, warmup=100)
    assert done == 7 and bm.cursor == 7 and not bm.finished(), ("扫描预算不符", done, bm.cursor)
    k = 0
    while not bm.finished():
        k += bm.advance(25, samples=80, warmup=100)
    assert bm.cursor == bm.cols and bm.finished() and k == bm.cols - 7, "应恰好每列扫一次"
    assert all(0.0 <= bm.level(x, y) <= 1.0 for y in range(bm.rows) for x in range(bm.cols)), "亮度应落在 [0,1]"
    # 周期 1 区（r≈2.6）只在 x*=1−1/r 那一行附近有落点
    c = bm.r_to_col(2.6)
    lit = [bm.row_x(y) for y in range(bm.rows) if bm.density[y * bm.cols + c] > 0]
    assert len(lit) >= 1 and abs(sum(lit) / len(lit) - (1.0 - 1.0 / bm.column_r(c))) < 0.03, ("周期 1 区落点位置不符", lit[:5])
    # 混沌区（r≈3.9）落点应铺开很多行
    c2 = bm.r_to_col(3.9)
    spread = sum(1 for y in range(bm.rows) if bm.density[y * bm.cols + c2] > 0)
    assert spread > bm.rows * 0.4, ("混沌区应铺开", spread)
    # 6) 视图缩放与边界夹取
    bm.set_view(3.5, 3.6, 0.4, 0.6)
    assert abs(bm.column_r(0) - 3.5) < 1e-12 and bm.cursor == 0 and sum(bm.density) == 0, "set_view 应清空并重扫"
    bm.set_view(-99, 99, -99, 99)
    assert (bm.r0, bm.r1, bm.x0, bm.x1) == (R_LIMIT[0], R_LIMIT[1], X_LIMIT[0], X_LIMIT[1]), "视图应被夹在允许范围内"
    # 7) 格子上限与确定性
    big = BifurcationMap(3000, 2000)
    assert big.cols * big.rows <= MAX_CELLS, ("应受格子上限约束", big.cols, big.rows)
    a = BifurcationMap(40, 24)
    b = BifurcationMap(40, 24)
    a.advance(40, samples=120, warmup=150)
    b.advance(40, samples=120, warmup=150)
    assert a.density == b.density and a.col_hits == b.col_hits, "同参数扫描应完全一致"
    assert sum(a.col_hits) <= MAX_POINTS, "采样点总数应受上限约束"
    print(f"smoke OK: 不动点 0.5/0.6 · 周期 {got} · Lyapunov(r=4)={lam4:.4f}≈ln2 · 周期点 λ={lam2:.3f} · 混沌 λ={lam_chaos:.3f} · "
          f"r≤4 留在 [0,1]、r=4.1 逃逸 · 网格 {bm.cols}×{bm.rows}≤{MAX_CELLS} · 周期区落点均值偏差<0.03、混沌区铺开 {spread} 行 · 同参数一致")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="逻辑斯蒂分岔图（Tkinter）")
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
