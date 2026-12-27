#!/usr/bin/env python3
"""热传导成像板 —— 一块会被你“画热”的金属板（Tkinter）。

原理
----
把一块金属板切成 cols × rows 个小方格，每格记一个温度 T[i][j]。热量总是从高温流向低温，
每个格子按二维热方程更新（显式差分，FTCS）：
    T_new = T + r · (上 + 下 + 左 + 右 − 4T) − c · (T − 环境温度)
其中 r = 导热系数 × 时间步 / 格距²。只要 r ≤ 0.25 差分格式就稳定，这里固定 r = 0.2，
用「每帧做几次扩散」来表示导热快慢。−c·(T − 环境) 是向空气散热：c 越大，热点凉得越快。
边界按绝热（诺伊曼）处理：边缘格子复制内侧邻居的温度，所以热量不会从边上漏出去。

差分格式满足「极值原理」：没有热源时，板上的最高温不会超过初始最高温、最低温不会低于
初始最低温；且整块板的热量只会被散热项慢慢带走。程序把温度映射成热成像配色：
正温是橙红到亮白，负温（冷源）是青蓝，零度为深色，像一台红外热像仪。

操作
----
    python heat_field_tk.py                  # 打开窗口（Tkinter）
    python heat_field_tk.py --smoke          # 无头冒烟：只跑纯逻辑后退出
    python heat_field_tk.py --preview out.png    # 离屏渲染代表图

窗口里：滑杆调「扩散速度 / 散热 / 热源强度 / 热源半径」；按钮「暂停 / 重置 / 撒热源 / 撒冷源 / 换配色」；
在画布上按住左键加热、按住右键（或 Shift+左键）制冷；空格暂停，R 重置，H 撒热源，C 撒冷源，Esc 退出。
"""
from __future__ import annotations

import argparse
import math
import random
import struct
import sys
import zlib
from pathlib import Path

MAX_CELLS = 24000           # 温度网格的格子总数上限（相当于粒子上限）
STABLE_R = 0.2              # 显式差分的稳定系数 r = α·dt/h²，必须 ≤ 0.25
T_MIN, T_MAX = -1.0, 1.0    # 温度范围（归一化后）：-1 最冷，+1 最热
COLORWAYS = ("thermal", "icefire", "aurora")


# ====================================================================
#  调色板：把温度 [-1, 1] 映射成 RGB
# ====================================================================
def _lerp(a, b, k):
    return a + (b - a) * k


def _ramp(stops, k):
    """在一串 (位置, (r,g,b)) 色标之间线性插值。"""
    k = 0.0 if k < 0.0 else (1.0 if k > 1.0 else k)
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if k <= p1:
            f = (k - p0) / (p1 - p0) if p1 > p0 else 0.0
            return (int(_lerp(c0[0], c1[0], f)), int(_lerp(c0[1], c1[1], f)), int(_lerp(c0[2], c1[2], f)))
    return stops[-1][1]


_PALETTES = {
    # 热成像（ironbow）：零度近黑蓝，正温 紫红 → 橙 → 亮黄白，负温 深蓝 → 青
    "thermal": {
        "cold": [(0.0, (4, 10, 60)), (0.5, (30, 150, 235)), (1.0, (190, 245, 255))],
        "warm": [(0.0, (14, 8, 24)), (0.25, (110, 20, 90)), (0.5, (215, 62, 40)),
                 (0.78, (255, 170, 40)), (1.0, (255, 250, 220))],
    },
    # 冰火：冷端墨绿 → 冰青，热端 酒红 → 焰橙
    "icefire": {
        "cold": [(0.0, (2, 14, 22)), (0.5, (20, 120, 140)), (1.0, (170, 250, 240))],
        "warm": [(0.0, (16, 6, 10)), (0.3, (120, 20, 40)), (0.62, (226, 74, 40)),
                 (0.85, (255, 190, 70)), (1.0, (255, 248, 225))],
    },
    # 极光：冷端靛紫 → 品红，热端 墨绿 → 荧光绿
    "aurora": {
        "cold": [(0.0, (18, 6, 46)), (0.5, (120, 40, 190)), (1.0, (240, 170, 255))],
        "warm": [(0.0, (4, 16, 14)), (0.35, (10, 110, 96)), (0.7, (70, 220, 130)),
                 (1.0, (225, 255, 190))],
    },
}


def temp_color(t: float, colorway: str = "thermal") -> tuple[int, int, int]:
    """温度 → RGB：t>0 走 warm 色标，t<0 走 cold 色标。"""
    pal = _PALETTES[colorway] if colorway in _PALETTES else _PALETTES["thermal"]
    if t >= 0.0:
        return _ramp(pal["warm"], t)
    return _ramp(pal["cold"], -t)


# ====================================================================
#  纯逻辑：热传导网格
# ====================================================================
class HeatPlate:
    """一块 cols×rows 的金属板，温度场存在一维列表里（行优先）。"""

    def __init__(self, cols: int = 192, rows: int = 108, cooling: float = 0.002):
        cols = max(16, int(cols))
        rows = max(16, int(rows))
        while cols * rows > MAX_CELLS:            # 超过格子上限就按比例缩小分辨率
            cols = max(16, int(cols * 0.9))
            rows = max(16, int(rows * 0.9))
        self.cols, self.rows = cols, rows
        self.cooling = float(cooling)
        self.t = [0.0] * (cols * rows)
        self.steps = 0

    # ---------- 清空 / 初始 ----------
    def reset(self) -> None:
        self.t = [0.0] * (self.cols * self.rows)
        self.steps = 0

    def fill(self, value: float) -> None:
        v = max(T_MIN, min(T_MAX, float(value)))
        self.t = [v] * (self.cols * self.rows)

    def add_source(self, cx: float, cy: float, radius: float, power: float) -> None:
        """在 (cx, cy) 周围 radius 格内加一个「帽子形」热源：power>0 加热，power<0 制冷。"""
        radius = max(1.0, float(radius))
        power = max(-0.5, min(0.5, float(power)))
        cols, rows, t = self.cols, self.rows, self.t
        x0 = max(0, int(cx - radius))
        x1 = min(cols - 1, int(cx + radius) + 1)
        y0 = max(0, int(cy - radius))
        y1 = min(rows - 1, int(cy + radius) + 1)
        r2 = radius * radius
        for y in range(y0, y1 + 1):
            dy = y - cy
            base = y * cols
            for x in range(x0, x1 + 1):
                d2 = (x - cx) ** 2 + dy * dy
                if d2 < r2:
                    w = 0.5 + 0.5 * math.cos(math.pi * math.sqrt(d2) / radius)
                    v = t[base + x] + power * w
                    t[base + x] = T_MIN if v < T_MIN else (T_MAX if v > T_MAX else v)

    # ---------- 推进 ----------
    def step(self, n: int = 1) -> None:
        """做 n 次显式扩散：T += r·∇²T − c·T，边界绝热（复制内侧邻居）。"""
        cols, rows, t = self.cols, self.rows, self.t
        r = STABLE_R
        keep = 1.0 - self.cooling
        for _ in range(max(1, int(n))):
            nxt = t[:]                             # 先复制一份，边界格保持原位再叠加
            for y in range(1, rows - 1):
                base = y * cols
                up = base - cols
                dn = base + cols
                for x in range(1, cols - 1):
                    i = base + x
                    c = t[i]
                    nxt[i] = c + r * (t[up + x] + t[dn + x] + t[i - 1] + t[i + 1] - 4.0 * c)
            # 四条边与四个角：绝热边界 → 板外的“虚拟邻居”温度取格子自身温度（梯度为零），
            # 于是边界格只和真实相邻的格子交换热量，总热量严格守恒
            for x in range(1, cols - 1):                    # 上边、下边
                c = t[x]
                nxt[x] = c + r * (t[x - 1] + t[x + 1] + t[cols + x] - 3.0 * c)
                j = (rows - 1) * cols + x
                c = t[j]
                nxt[j] = c + r * (t[j - 1] + t[j + 1] + t[j - cols] - 3.0 * c)
            for y in range(1, rows - 1):                    # 左边、右边
                i = y * cols
                c = t[i]
                nxt[i] = c + r * (t[i + 1] + t[i - cols] + t[i + cols] - 3.0 * c)
                j = i + cols - 1
                c = t[j]
                nxt[j] = c + r * (t[j - 1] + t[j - cols] + t[j + cols] - 3.0 * c)
            # 四个角：只有两个真实邻居
            for i, a, b in ((0, 1, cols), (cols - 1, cols - 2, 2 * cols - 1),
                            ((rows - 1) * cols, (rows - 1) * cols + 1, (rows - 2) * cols),
                            (rows * cols - 1, rows * cols - 2, (rows - 1) * cols - 1)):
                c = t[i]
                nxt[i] = c + r * (t[a] + t[b] - 2.0 * c)
            if self.cooling > 0.0:
                for i in range(len(nxt)):
                    nxt[i] *= keep
            t = nxt
            self.steps += 1
        self.t = t

    # ---------- 诊断 ----------
    def stats(self) -> tuple[float, float, float]:
        """返回 (最低温, 平均温, 最高温)。"""
        t = self.t
        return min(t), sum(t) / len(t), max(t)


def preset_spots(plate: HeatPlate, seed: int = 7) -> None:
    """预设图案：撒上 3 个热源 + 2 个冷源。"""
    rng = random.Random(seed)
    cols, rows = plate.cols, plate.rows
    rad = min(cols, rows) * 0.11
    for k in range(3):
        plate.add_source(cols * (0.22 + 0.28 * k) + rng.uniform(-6, 6), rows * (0.32 + 0.30 * (k % 2)) + rng.uniform(-5, 5), rad, 0.9)
    for k in range(2):
        plate.add_source(cols * (0.36 + 0.28 * k), rows * (0.72 - 0.42 * k), rad * 0.85, -0.85)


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
    """离屏海报：先撒热源/冷源让它扩散 40 步成柔和光斑，再在几个位置续撒新热源，最后按热成像上色。"""
    plate = HeatPlate(240, 150, cooling=0.004)
    cols, rows = plate.cols, plate.rows          # 实际网格（受格子上限约束后的尺寸）
    rad = min(cols, rows) * 0.11
    plate.add_source(cols * 0.20, rows * 0.32, rad, 0.95)
    plate.add_source(cols * 0.52, rows * 0.24, rad * 0.9, 0.95)
    plate.add_source(cols * 0.82, rows * 0.40, rad, 0.95)
    plate.add_source(cols * 0.30, rows * 0.74, rad * 0.85, -0.9)
    plate.add_source(cols * 0.66, rows * 0.76, rad * 0.9, -0.9)
    plate.step(24)
    # 再点几处新鲜热源，形成“扩散开的光晕 + 中心亮核”的层次
    plate.add_source(cols * 0.20 - 8, rows * 0.32 + 5, rad * 0.42, 0.5)
    plate.add_source(cols * 0.52 + 7, rows * 0.24 - 4, rad * 0.40, 0.5)
    plate.add_source(cols * 0.82 - 5, rows * 0.40 + 6, rad * 0.42, 0.5)
    plate.add_source(cols * 0.30 + 4, rows * 0.74 - 3, rad * 0.40, -0.5)
    plate.add_source(cols * 0.66 - 6, rows * 0.76 + 2, rad * 0.40, -0.5)
    plate.step(10)
    # 上色并放大到整张海报（网格可能因格子上限被缩小，用实际尺寸换算）
    buf = bytearray(w * h * 3)
    t = plate.t
    gc, gr = plate.cols, plate.rows
    for py in range(h):
        gy = min(gr - 1, int(py * gr / h))
        for px in range(w):
            gx = min(gc - 1, int(px * gc / w))
            v = t[gy * gc + gx]
            # 海报里把温度对比放大 2.2 倍，让热核呈现亮橙黄、冷核呈现冰青
            r, g, b = temp_color(max(-1.0, min(1.0, v * 2.2)), "thermal")
            # 细网格线让画面像一块拼接金属板
            if px % 40 == 0 or py % 40 == 0:
                r, g, b = int(r * 0.72 + 6), int(g * 0.72 + 8), int(b * 0.72 + 14)
            i = (py * w + px) * 3
            buf[i], buf[i + 1], buf[i + 2] = r, g, b
    Path(path).write_bytes(_png_bytes(w, h, buf))


# ====================================================================
#  Tkinter 界面
# ====================================================================
def run_gui() -> None:
    import time
    import tkinter as tk

    BG, PANEL, TXT, MUTED, ACCENT = "#04060f", "#0e1329", "#e9edff", "#8d97c4", "#7dd3fc"
    W, H, BAR = 1000, 640, 70
    cw, ch = W, H - BAR
    root = tk.Tk()
    root.title("热传导成像板 · Heat Field")
    root.configure(bg=BG)
    root.resizable(False, False)
    canvas = tk.Canvas(root, width=cw, height=ch, bg=BG, highlightthickness=0)
    canvas.pack(side="top")

    plate = HeatPlate(192, 108, cooling=0.002)
    preset_spots(plate)
    plate.step(30)

    zoom = max(1, min(cw // plate.cols, ch // plate.rows))
    img_w, img_h = plate.cols * zoom, plate.rows * zoom
    ox, oy = (cw - img_w) // 2, (ch - img_h) // 2
    photo = tk.PhotoImage(width=img_w, height=img_h)

    st = {"spread": 2, "cooling": 0.002, "power": 0.35, "radius": 9.0, "colorway": 0, "paused": False,
          "last": 0.0, "fps": 0.0, "need_paint": True}

    def to_grid(e) -> tuple[float, float]:
        return (e.x - ox) / zoom, (e.y - oy) / zoom

    def paint_pixel(x: int, y: int, col) -> None:
        """把第 (x, y) 个格子的颜色写进缩放后的照片（zoom×zoom 块）。"""
        hexc = f"#{col[0]:02x}{col[1]:02x}{col[2]:02x}"
        row = "{" + " ".join([hexc] * zoom) + "}"
        for k in range(zoom):
            photo.put(row, to=(x * zoom, y * zoom + k))

    def paint_all() -> None:
        cw_name = COLORWAYS[st["colorway"]]
        t = plate.t
        cols = plate.cols
        for y in range(plate.rows):
            base = y * cols
            hexes = []
            for x in range(cols):
                r, g, b = temp_color(t[base + x], cw_name)
                hexes.append(f"#{r:02x}{g:02x}{b:02x}")
            line = "{" + " ".join(hexes) + "}"
            for k in range(zoom):
                photo.put(line, to=(0, y * zoom + k))

    def repaint_region(gx0: float, gy0: float, gx1: float, gy1: float) -> None:
        cw_name = COLORWAYS[st["colorway"]]
        t, cols = plate.t, plate.cols
        for y in range(max(0, int(gy0)), min(plate.rows, int(gy1) + 1)):
            base = y * cols
            for x in range(max(0, int(gx0)), min(cols, int(gx1) + 1)):
                paint_pixel(x, y, temp_color(t[base + x], cw_name))

    # ---------------- 底部控制条 ----------------
    bar = tk.Frame(root, bg=PANEL)
    bar.place(x=0, y=ch, width=W, height=BAR)
    bs = dict(relief="flat", cursor="hand2", bg="#1c2452", fg=TXT, activebackground=ACCENT, padx=7, pady=4)
    run_btn = tk.Button(bar, text="暂停", command=lambda: toggle_run(), **bs)
    run_btn.pack(side="right", padx=(4, 10), pady=14)
    tk.Button(bar, text="重置", command=lambda: (plate.reset(), preset_spots(plate), plate.step(30), set_paint()), **bs).pack(side="right", padx=3, pady=14)
    tk.Button(bar, text="换配色", command=lambda: (st.__setitem__("colorway", (st["colorway"] + 1) % len(COLORWAYS)), set_paint()), **bs).pack(side="right", padx=3, pady=14)
    tk.Button(bar, text="撒冷源", command=lambda: scatter(-1.0), **bs).pack(side="right", padx=3, pady=14)
    tk.Button(bar, text="撒热源", command=lambda: scatter(1.0), **bs).pack(side="right", padx=3, pady=14)

    def set_paint() -> None:
        st["need_paint"] = True

    def toggle_run() -> None:
        st["paused"] = not st["paused"]
        run_btn.configure(text="继续" if st["paused"] else "暂停")

    def scatter(sign: float) -> None:
        """在随机位置撒一个热源（sign=+1）或冷源（sign=-1）。"""
        import random
        rng = random.Random(plate.steps * 7919 + int(sign * 31))
        cols, rows = plate.cols, plate.rows
        cx, cy = rng.uniform(cols * 0.15, cols * 0.85), rng.uniform(rows * 0.15, rows * 0.85)
        plate.add_source(cx, cy, st["radius"], sign * st["power"])
        repaint_region(cx - st["radius"], cy - st["radius"], cx + st["radius"], cy + st["radius"])

    def add_scale(label: str, lo: float, hi: float, init: float, res: float, fmt, setter) -> None:
        tk.Label(bar, text=label, bg=PANEL, fg=MUTED, font=("TkDefaultFont", 9)).pack(side="left", padx=(8, 2))
        val = tk.Label(bar, text=fmt(init), bg=PANEL, fg=TXT, width=4, font=("TkFixedFont", 9))
        val.pack(side="left")
        s = tk.Scale(bar, from_=lo, to=hi, resolution=res, orient="horizontal", showvalue=0, length=70,
                     bg=PANEL, troughcolor="#1c2452", highlightthickness=0, activebackground=ACCENT,
                     command=lambda v, st_=setter, lb=val, f=fmt: (st_(float(v)), lb.configure(text=f(float(v)))))
        s.set(init)
        s.pack(side="left", padx=(2, 0))

    add_scale("扩散", 1, 6, 2, 1, lambda v: f"{int(v)}", lambda v: st.__setitem__("spread", int(v)))
    add_scale("散热", 0.0, 0.02, 0.002, 0.001, lambda v: f"{v:.3f}", lambda v: setattr(plate, "cooling", v))
    add_scale("热源", 0.05, 0.5, 0.35, 0.05, lambda v: f"{v:.2f}", lambda v: st.__setitem__("power", v))
    add_scale("半径", 3, 24, 9, 1, lambda v: f"{int(v)}", lambda v: st.__setitem__("radius", v))

    # ---------------- 画布交互：左键加热、右键（或 Shift+左键）制冷 ----------------
    def apply_brush(e, sign: float) -> None:
        gx, gy = to_grid(e)
        rad = st["radius"]
        plate.add_source(gx, gy, rad, sign * st["power"] * 0.35)
        repaint_region(gx - rad, gy - rad, gx + rad, gy + rad)

    def on_left(e) -> None:
        apply_brush(e, -1.0 if (e.state & 0x0001) else 1.0)

    def on_right(e) -> None:
        apply_brush(e, -1.0)

    def on_drag(e) -> None:
        apply_brush(e, -1.0 if (e.state & 0x0001) else 1.0)

    canvas.bind("<Button-1>", on_left)
    canvas.bind("<B1-Motion>", on_drag)
    canvas.bind("<Button-3>", on_right)
    canvas.bind("<B3-Motion>", on_right)

    # ---------------- 每帧：推进 + 重绘 ----------------
    def tick() -> None:
        now = time.perf_counter()
        if st["last"]:
            fps = 1.0 / max(1e-3, now - st["last"])
            st["fps"] = st["fps"] * 0.9 + fps * 0.1 if st["fps"] else fps
        st["last"] = now
        if not st["paused"]:
            plate.step(st["spread"])
            st["need_paint"] = True
        if st["need_paint"]:
            paint_all()
            st["need_paint"] = False
            lo, mean, hi = plate.stats()
            hud_top.configure(text=f"热传导成像板   扩散 {st['spread']} 次/帧 · 散热 {plate.cooling:.3f} · 热源 {st['power']:.2f} · 半径 {int(st['radius'])}")
            hud_bot.configure(text=f"格子 {plate.cols}×{plate.rows} = {len(plate.t)}/{MAX_CELLS} · 步数 {plate.steps} · 温度 {lo:+.2f}…{hi:+.2f} · 均值 {mean:+.4f} · FPS {st['fps']:4.1f}")
        root.after(16, tick)

    def on_key(event) -> None:
        k = event.keysym.lower()
        if k == "space":
            toggle_run()
        elif k == "r":
            plate.reset()
            preset_spots(plate)
            plate.step(30)
            set_paint()
        elif k == "h":
            scatter(1.0)
        elif k == "c":
            scatter(-1.0)

    root.bind("<space>", on_key)
    root.bind("r", on_key)
    root.bind("R", on_key)
    root.bind("h", on_key)
    root.bind("H", on_key)
    root.bind("c", on_key)
    root.bind("C", on_key)
    root.bind("<Escape>", lambda _e: root.quit())
    root.protocol("WM_DELETE_WINDOW", root.destroy)

    canvas.create_image(ox, oy, anchor="nw", image=photo)
    hud_top = tk.Label(root, bg=BG, fg=TXT, font=("TkDefaultFont", 12, "bold"), anchor="w")
    hud_top.place(x=14, y=8)
    hud_bot = tk.Label(root, bg=BG, fg=MUTED, font=("TkFixedFont", 9), anchor="e")
    hud_bot.place(x=cw - 470, y=12, width=458)
    tk.Label(root, text="左键/拖动 = 加热   右键或 Shift+左键 = 制冷   （空格暂停 · R 重置 · H 撒热源 · C 撒冷源）",
             bg=BG, fg=MUTED, font=("TkDefaultFont", 9)).place(x=14, y=ch - 24)
    paint_all()
    tick()
    root.mainloop()


# ====================================================================
#  无头冒烟
# ====================================================================
def smoke(seconds: float = 6.0) -> int:
    """无头冒烟：极值原理、热量守恒、散热指数衰减、对称性、格子上限与确定性。"""
    # 1) 极值原理：无热源、无散热时，全场温度永远落在初始 [min, max] 内
    plate = HeatPlate(64, 40, cooling=0.0)
    rng = random.Random(11)
    plate.t = [rng.uniform(-0.8, 0.9) for _ in range(plate.cols * plate.rows)]
    lo0, mean0, hi0 = plate.stats()
    plate.step(150)
    lo1, mean1, hi1 = plate.stats()
    assert lo1 >= lo0 - 1e-12 and hi1 <= hi0 + 1e-12, ("极值原理被破坏", lo0, lo1, hi0, hi1)
    # 2) 绝热边界 + 无散热：总热量守恒
    assert abs(mean1 - mean0) < 1e-9, ("总热量应守恒", mean0, mean1)
    # 3) 散热项：均匀温度按 (1 - c)^n 指数衰减
    plate2 = HeatPlate(32, 24, cooling=0.01)
    plate2.fill(0.8)
    plate2.step(50)
    expect = 0.8 * (1.0 - 0.01) ** 50
    assert abs(plate2.t[0] - expect) < 1e-9 and abs(plate2.t[-1] - expect) < 1e-9, ("散热应指数衰减", plate2.t[0], expect)
    # 4) 左右镜像对称的初值，扩散后仍然左右对称
    plate3 = HeatPlate(48, 32, cooling=0.0)
    cols, rows = plate3.cols, plate3.rows
    for y in range(rows):
        for x in range(cols // 2):
            v = 0.9 * math.exp(-((x - 14) ** 2 + (y - 16) ** 2) / 22.0)
            plate3.t[y * cols + x] = v
            plate3.t[y * cols + (cols - 1 - x)] = v
    plate3.step(60)
    err = max(abs(plate3.t[y * cols + x] - plate3.t[y * cols + (cols - 1 - x)]) for y in range(rows) for x in range(cols))
    assert err < 1e-12, ("对称初值应保持对称", err)
    # 5) 单个热源：峰值单调下降、热量向四周扩散（邻格升温），且温度被夹在 [-1, 1]
    plate4 = HeatPlate(60, 40, cooling=0.0)
    plate4.add_source(30, 20, 8, 0.5)
    peak = max(plate4.t)
    nb = plate4.t[20 * 60 + 30 + 8]
    plate4.step(1)
    nxt_peak = max(plate4.t)
    assert min(plate4.t) >= T_MIN - 1e-12 and nxt_peak <= T_MAX + 1e-12, "温度应被夹在 [-1, 1]"
    assert nxt_peak <= peak + 1e-12 and plate4.t[20 * 60 + 30 + 8] > nb, ("热应向外扩散、峰值应下降", peak, nxt_peak, nb)
    plate4.add_source(30, 20, 8, 5.0)
    assert max(plate4.t) <= T_MAX + 1e-12, "热源强度应被限幅"
    # 6) 格子上限：请求超大网格时自动缩小
    big = HeatPlate(600, 400)
    assert len(big.t) <= MAX_CELLS and big.cols * big.rows == len(big.t), ("应受格子上限约束", big.cols, big.rows)
    # 7) 确定性：同一种子撒落的预设热源 + 扩散，两次结果完全一致
    a = HeatPlate(80, 48, cooling=0.003)
    b = HeatPlate(80, 48, cooling=0.003)
    preset_spots(a, seed=5)
    preset_spots(b, seed=5)
    a.step(40)
    b.step(40)
    assert all(abs(x - y) < 1e-15 for x, y in zip(a.t, b.t)), "同参数结果应完全一致"
    # 8) 色彩映射边界
    assert temp_color(0.0) == (14, 8, 24) and temp_color(-1.0, "thermal") == (190, 245, 255), "调色板端点不符"
    print(f"smoke OK: 极值原理 {lo0:+.2f}/{hi0:+.2f}→{lo1:+.2f}/{hi1:+.2f} · 绝热守恒误差 {abs(mean1 - mean0):.1e} · "
          f"散热衰减 {plate2.t[0]:.4f}≈{expect:.4f} · 镜像对称误差 {err:.1e} · 单热源峰值 {peak:.3f}→{nxt_peak:.3f} · "
          f"格子 {big.cols}×{big.rows}={len(big.t)}≤{MAX_CELLS} · 同种子一致 · 极值 {T_MIN}…{T_MAX}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="热传导成像板（Tkinter）")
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
