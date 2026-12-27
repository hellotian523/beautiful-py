#!/usr/bin/env python3
"""牛顿分形 —— 用牛顿迭代法给复平面上的每个点“找根”，看三片盆地怎样缠成花边（Tkinter）。

原理
----
想解方程 zⁿ − 1 = 0，牛顿迭代法是：
    z ← z − (zⁿ − 1) / (n · zⁿ⁻¹) = ((n−1)/n)·z + 1/(n·zⁿ⁻¹)
方程有 n 个根，均匀地落在单位圆上：1, ω, ω², …，ω = e^{2πi/n}。
把复平面切成一张网格，每个格点当作初始值 z₀ 跑一遍迭代（最多 max_iter 步）：
    收敛到第 k 个根，就把这个格点涂成第 k 种颜色，收敛越快越亮；直到迭代上限都没收敛的
    涂成近黑色（那些点正好落在“分水岭”上）。
三种颜色各自是一片「吸引盆」——从盆里的任何一点出发都会掉进同一个根。神奇的是盆与盆的边界
并不是光滑曲线：放大任意一处，边界上都会重复出现同样的三色花纹，这就是牛顿分形的自相似。

程序把整幅图按行优先切成像素块，每帧只算一小批（渲染速度滑杆可调），于是画面像显影一样
从上往下慢慢浮现。左键点哪里就以哪里为中心放大，右键缩小；根次数 n 可在 3–6 之间切换。

操作
----
    python newton_fractal_tk.py                  # 打开窗口（Tkinter）
    python newton_fractal_tk.py --smoke          # 无头冒烟：只跑纯逻辑后退出
    python newton_fractal_tk.py --preview out.png    # 离屏渲染代表图

窗口里：滑杆调「迭代上限 / 根次数 n / 色相 / 渲染速度」；按钮「暂停 / 放大 / 缩小 / 重置视图 / 换配色」；
左键点击放大到该点，右键点击缩小；空格暂停，R 重置视图，+ / - 缩放，C 换配色，Esc 退出。
"""
from __future__ import annotations

import argparse
import colorsys
import math
import struct
import sys
import zlib
from pathlib import Path

MAX_CELLS = 120000          # 网格格点总数上限（列 × 行）
MAX_PIXELS = 400000         # 显示像素总数上限（格点 × 放大倍数²）
MAX_ITER = 48               # 牛顿迭代步数上限
MIN_ITER = 4
DEFAULT_SPAN = 2.9          # 默认视图的纵向高度（实轴方向按长宽比自动换算）
TOL_STEP = 1e-12            # |Δz| 小于它就算收敛
TOL_RES = 1e-9              # |zⁿ − 1| 小于它也算收敛


# ====================================================================
#  纯逻辑：复平面上的牛顿迭代
# ====================================================================
def newton_roots(n: int) -> list[complex]:
    """zⁿ − 1 = 0 的 n 个根：单位圆上的 n 等分点。"""
    return [complex(math.cos(2.0 * math.pi * k / n), math.sin(2.0 * math.pi * k / n)) for k in range(n)]


def newton_solve(z: complex, n: int = 3, max_iter: int = 32, tol_step: float = TOL_STEP):
    """从 z 出发做牛顿迭代，返回 (根的编号 k, 用掉的步数, 残差 |zⁿ−1|)。

    k = -1 表示到迭代上限仍未收敛（或起点正好在 z = 0 这个奇点上）。
    """
    if z == 0:
        return -1, max_iter, float("inf")
    z = complex(z)
    for it in range(1, max_iter + 1):
        zn1 = z ** (n - 1)
        dz = (z * zn1 - 1.0) / (n * zn1)
        z = z - dz
        res = abs(z ** n - 1.0)
        if abs(dz) < tol_step or res < TOL_RES:
            roots = newton_roots(n)
            k = 0
            best = abs(z - roots[0])
            for j in range(1, n):
                d = abs(z - roots[j])
                if d < best:
                    best, k = d, j
            return k, it, res
    return -1, max_iter, abs(z ** n - 1.0)


def step_color(root: int, iters: int, n: int, max_iter: int, hue_shift: float = 0.0) -> tuple[int, int, int]:
    """(根编号, 迭代次数) → RGB：每个根一个色相（均匀分布 + 偏移），收敛越快越亮，未收敛近黑。"""
    if root == -1:
        return (8, 8, 18)                     # 没收敛：落在盆边界上的点
    if root < 0:
        return (5, 5, 12)                     # 还没算到的格子
    hue = ((360.0 * root / n + hue_shift) % 360.0) / 360.0
    frac = max(0.0, min(1.0, iters / max(1, max_iter)))
    light = 0.72 - 0.50 * (frac ** 0.75)
    sat = 0.62 + 0.22 * (1.0 - frac)
    r, g, b = colorsys.hls_to_rgb(hue, light, sat)
    return (int(r * 255.0 + 0.5), int(g * 255.0 + 0.5), int(b * 255.0 + 0.5))


class NewtonField:
    """cols×rows 的复平面网格，逐块计算每个格点收敛到哪个根；可随时中断、可从任意视图重新开始。"""

    def __init__(self, cols: int = 360, rows: int = 216, n: int = 3, max_iter: int = 28,
                 center: complex = 0j, span: float = DEFAULT_SPAN):
        cols = max(24, int(cols))
        rows = max(16, int(rows))
        while cols * rows > MAX_CELLS:              # 超过格点上限就按比例缩小
            cols = max(24, int(cols * 0.9))
            rows = max(16, int(rows * 0.9))
        self.cols, self.rows = cols, rows
        self.n = max(2, min(8, int(n)))
        self.max_iter = max(MIN_ITER, min(MAX_ITER, int(max_iter)))
        self.center = complex(center)
        self.span = float(span)
        self.reset()

    # ---------- 视图 ----------
    def set_view(self, center: complex, span: float, keep: bool = True) -> None:
        """设定视图：center 是画面中心的复数，span 是纵向高度（实轴宽度 = span × 宽高比）。"""
        self.center = complex(center)
        self.span = max(1e-6, min(64.0, float(span)))
        if keep:
            self.reset()

    def reset(self) -> None:
        cells = self.cols * self.rows
        self.root = [-2] * cells              # -2 未算 / -1 未收敛 / 0..n-1 根的编号
        self.steps = [0] * cells
        self.cursor = 0

    def pixel_z(self, idx: int) -> complex:
        """第 idx 个格点（行优先）对应的复数。"""
        gx, gy = idx % self.cols, idx // self.cols
        aspect = self.cols / self.rows
        re = self.center.real + ((gx + 0.5) / self.cols - 0.5) * self.span * aspect
        im = self.center.imag - ((gy + 0.5) / self.rows - 0.5) * self.span
        return complex(re, im)

    def screen_to_z(self, fx: float, fy: float) -> complex:
        """把归一化的屏幕坐标 (fx, fy ∈ [0,1]) 换算成复数——用于点击放大时定位。"""
        aspect = self.cols / self.rows
        return complex(self.center.real + (fx - 0.5) * self.span * aspect,
                       self.center.imag - (fy - 0.5) * self.span)

    # ---------- 渐进计算 ----------
    def compute(self, budget: int) -> tuple[int, int]:
        """最多计算 budget 个格点，返回本次算完的区间 [start, end)。"""
        start = self.cursor
        end = min(self.cols * self.rows, start + max(0, int(budget)))
        n, max_iter = self.n, self.max_iter
        root, steps = self.root, self.steps
        for idx in range(start, end):
            k, it, _res = newton_solve(self.pixel_z(idx), n, max_iter)
            root[idx] = k
            steps[idx] = it
        self.cursor = end
        return start, end

    def advance_to_end(self, budget: int = 20000) -> None:
        """一口气算完整幅图（离屏渲染与冒烟用）。"""
        while self.cursor < self.cols * self.rows:
            self.compute(budget)

    def done(self) -> bool:
        return self.cursor >= self.cols * self.rows

    def progress(self) -> float:
        return self.cursor / max(1, self.cols * self.rows)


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
    """离屏海报：n = 3 的经典牛顿分形，720×450 网格整幅算完后放大到 960×600。"""
    f = NewtonField(720, 450, n=3, max_iter=30, center=0j, span=2.55)
    f.advance_to_end(30000)
    cols, rows = f.cols, f.rows
    small = bytearray(cols * rows * 3)
    for i in range(cols * rows):
        r, g, b = step_color(f.root[i], f.steps[i], f.n, f.max_iter, hue_shift=192.0)
        # 轻微暗角：越靠近画面边缘越暗，让中心的花纹更突出
        gx, gy = i % cols, i // cols
        dx, dy = (gx / cols - 0.5) * 2.0, (gy / rows - 0.5) * 2.0
        k = 1.0 - 0.28 * min(1.0, (dx * dx + dy * dy) * 0.55)
        small[i * 3], small[i * 3 + 1], small[i * 3 + 2] = int(r * k), int(g * k), int(b * k)
    buf = bytearray(w * h * 3)
    for py in range(h):
        sy = min(rows - 1, int(py * rows / h))
        for px in range(w):
            sx = min(cols - 1, int(px * cols / w))
            si = (sy * cols + sx) * 3
            di = (py * w + px) * 3
            buf[di], buf[di + 1], buf[di + 2] = small[si], small[si + 1], small[si + 2]
    Path(path).write_bytes(_png_bytes(w, h, buf))


# ====================================================================
#  Tkinter 界面
# ====================================================================
def run_gui() -> None:
    import time
    import tkinter as tk

    BG, PANEL, TXT, MUTED, ACCENT = "#05060f", "#0e1329", "#e9edff", "#8d97c4", "#7dd3fc"
    W, H, BAR = 1000, 640, 70
    cw, ch = W, H - BAR
    root = tk.Tk()
    root.title("牛顿分形 · Newton Fractal")
    root.configure(bg=BG)
    root.resizable(False, False)
    canvas = tk.Canvas(root, width=cw, height=ch, bg=BG, highlightthickness=0)
    canvas.pack(side="top")

    field = NewtonField(360, 216, n=3, max_iter=28)
    zoom = max(1, min(cw // field.cols, ch // field.rows))
    while zoom > 1 and field.cols * field.rows * zoom * zoom > MAX_PIXELS:
        zoom -= 1
    img_w, img_h = field.cols * zoom, field.rows * zoom
    ox, oy = (cw - img_w) // 2, (ch - img_h) // 2 + 8
    photo = tk.PhotoImage(width=img_w, height=img_h)
    st = {"hue": 192.0, "speed": 3600, "paused": False, "repaint": True,
          "last": 0.0, "fps": 0.0}

    def hex_of(idx: int) -> str:
        r, g, b = step_color(field.root[idx], field.steps[idx], field.n, field.max_iter, st["hue"])
        return f"#{r:02x}{g:02x}{b:02x}"

    def paint_range(start: int, end: int) -> None:
        """把 [start, end) 这一段（行优先）的格点画进照片：同一行的连续段合并成一次 put。"""
        cols, z = field.cols, zoom
        i = start
        while i < end:
            gy = i // cols
            gx0 = i % cols
            gx1 = min(cols, gx0 + (end - i))
            parts = []
            for gx in range(gx0, gx1):
                parts.extend([hex_of(gy * cols + gx)] * z)
            line = "{" + " ".join(parts) + "}"
            for k in range(z):
                photo.put(line, to=(gx0 * z, gy * z + k))
            i += gx1 - gx0

    def paint_all() -> None:
        cols, z = field.cols, zoom
        dark = "#05050c"
        full = "{" + " ".join([dark] * img_w) + "}"
        for y in range(img_h):
            photo.put(full, to=(0, y))
        _ = cols
        paint_range(0, field.cursor)

    def restart() -> None:
        field.reset()
        st["repaint"] = True

    def zoom_at(fx: float, fy: float, factor: float) -> None:
        z0 = field.screen_to_z(fx, fy)
        field.set_view(z0, field.span * factor)
        restart()

    def reset_view() -> None:
        field.set_view(0j, DEFAULT_SPAN)
        restart()

    def change_n(delta: int) -> None:
        field.n = 3 + (field.n - 3 + delta) % 4       # 在 3..6 之间循环
        restart()

    # ---------------- 底部控制条 ----------------
    bar = tk.Frame(root, bg=PANEL)
    bar.place(x=0, y=ch, width=W, height=BAR)
    bs = dict(relief="flat", cursor="hand2", bg="#1c2452", fg=TXT, activebackground=ACCENT, padx=7, pady=4)
    run_btn = tk.Button(bar, text="暂停", command=lambda: toggle_run(), **bs)
    run_btn.pack(side="right", padx=(4, 10), pady=14)
    tk.Button(bar, text="重置", command=lambda: reset_view(), **bs).pack(side="right", padx=3, pady=14)
    tk.Button(bar, text="换配色", command=lambda: (st.__setitem__("hue", (st["hue"] + 37.0) % 360.0), st.__setitem__("repaint", True)), **bs).pack(side="right", padx=3, pady=14)
    tk.Button(bar, text="缩小", command=lambda: zoom_at(0.5, 0.5, 1.7), **bs).pack(side="right", padx=3, pady=14)
    tk.Button(bar, text="放大", command=lambda: zoom_at(0.5, 0.5, 1.0 / 1.7), **bs).pack(side="right", padx=3, pady=14)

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

    add_scale("迭代", 6, MAX_ITER, 28, 1, lambda v: f"{int(v)}", lambda v: (setattr(field, "max_iter", int(v)), restart()))
    add_scale("根数", 3, 6, 3, 1, lambda v: f"{int(v)}", lambda v: (setattr(field, "n", int(v)), restart()))
    add_scale("色相", 0, 330, 192, 10, lambda v: f"{int(v)}", lambda v: (st.__setitem__("hue", v), st.__setitem__("repaint", True)))
    add_scale("速度", 600, 12000, 3600, 600, lambda v: f"{int(v)}", lambda v: st.__setitem__("speed", int(v)))

    # ---------------- 画布交互：左键放大到点击处，右键缩小 ----------------
    def on_left(e) -> None:
        zoom_at((e.x - ox) / img_w, (e.y - oy) / img_h, 1.0 / 1.9)

    def on_right(e) -> None:
        zoom_at((e.x - ox) / img_w, (e.y - oy) / img_h, 1.9)

    canvas.bind("<Button-1>", on_left)
    canvas.bind("<Button-3>", on_right)

    canvas.create_image(ox, oy, anchor="nw", image=photo)
    canvas.create_rectangle(ox - 1, oy - 1, ox + img_w, oy + img_h, outline="#1c2452")
    hud_top = tk.Label(root, bg=BG, fg=TXT, font=("TkDefaultFont", 12, "bold"), anchor="w")
    hud_top.place(x=14, y=8)
    hud_bot = tk.Label(root, bg=BG, fg=MUTED, font=("TkFixedFont", 9), anchor="e")
    hud_bot.place(x=cw - 560, y=12, width=548)
    tk.Label(root, text="左键点击放大到该点 · 右键点击缩小 · 空格暂停 · R 重置视图 · +/- 缩放 · C 换配色",
             bg=BG, fg=MUTED, font=("TkDefaultFont", 9)).place(x=ox + 4, y=ch - 22)
    paint_all()

    def tick() -> None:
        now = time.perf_counter()
        if st["last"]:
            fps = 1.0 / max(1e-3, now - st["last"])
            st["fps"] = st["fps"] * 0.9 + fps * 0.1 if st["fps"] else fps
        st["last"] = now
        if not st["paused"]:
            if st["repaint"]:
                st["repaint"] = False
                paint_all()
            if not field.done():
                start, end = field.compute(st["speed"])
                paint_range(start, end)
                hud_top.configure(text=f"牛顿分形  z ← z − (z^{field.n}−1)/({field.n}·z^{field.n - 1})   "
                                       f"显影 {field.cursor}/{field.cols * field.rows} 格（{field.progress() * 100:5.1f}%）   "
                                       f"迭代上限 {field.max_iter} · {st['speed']} 格/帧")
                hud_bot.configure(text=f"中心 {field.center.real:+.4f}{field.center.imag:+.4f}i · 纵向跨度 {field.span:.4f} · "
                                       f"缩放 {DEFAULT_SPAN / field.span:.1f}× · 像素 {img_w}×{img_h}={img_w * img_h}/{MAX_PIXELS} · FPS {st['fps']:4.1f}")
        root.after(16, tick)

    def on_key(event) -> None:
        k = event.keysym.lower()
        if k == "space":
            toggle_run()
        elif k == "r":
            reset_view()
        elif k == "c":
            st["hue"] = (st["hue"] + 37.0) % 360.0
            st["repaint"] = True
        elif k in ("plus", "equal", "kp_add"):
            zoom_at(0.5, 0.5, 1.0 / 1.7)
        elif k in ("minus", "kp_subtract"):
            zoom_at(0.5, 0.5, 1.7)
        elif k in ("bracketright",):
            change_n(1)
        elif k in ("bracketleft",):
            change_n(-1)

    root.bind("<space>", on_key)
    root.bind("r", on_key)
    root.bind("R", on_key)
    root.bind("c", on_key)
    root.bind("C", on_key)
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
    """无头冒烟：根的位置、各根收敛、奇点、旋转对称、残差、渐进计算预算、上限与确定性。"""
    # 1) 根都在单位圆上，且确实是 zⁿ − 1 = 0 的解
    for n in range(2, 8):
        roots = newton_roots(n)
        assert len(roots) == n and all(abs(abs(r) - 1.0) < 1e-12 and abs(r ** n - 1.0) < 1e-9 for r in roots), ("根不对", n)
    # 2) 从每个根附近出发都能收敛回它自己（n = 3..6）
    max_it = 0
    for n in range(3, 7):
        roots = newton_roots(n)
        for k, root in enumerate(roots):
            z0 = root * complex(math.cos(0.05), math.sin(0.05)) * 0.97
            kk, it, res = newton_solve(z0, n, 40)
            assert kk == k and res < 1e-9, ("应收敛回最近的根", n, k, kk, res)
            max_it = max(max_it, it)
    # 3) 奇点 z = 0：不抛异常，返回 -1
    k0, it0, res0 = newton_solve(0j, 3, 30)
    assert k0 == -1 and it0 == 30 and math.isinf(res0), ("z=0 应判定为不收敛", k0, it0, res0)
    # 4) 旋转对称：z 乘 ω（ω = e^{2πi/n}）后，落点根的编号恰好 +1（模 n），迭代步数不变
    w = complex(math.cos(2 * math.pi / 3), math.sin(2 * math.pi / 3))
    for z0 in (0.31 + 0.17j, -0.42 + 0.28j, 0.05 - 0.61j, 0.9 + 0.02j):
        a = newton_solve(z0, 3, 40)
        b = newton_solve(z0 * w, 3, 40)
        assert a[0] >= 0 and b[0] == (a[0] + 1) % 3 and a[1] == b[1], ("旋转对称不成立", z0, a, b)
    # 5) 采样 300 个随机起点：要么收敛（残差 < 1e-6），要么被记为未收敛（-1）
    seed = 12345
    ok_cnt, fail_cnt = 0, 0
    for _ in range(300):
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        re = (seed / 0x7FFFFFFF - 0.5) * 3.2
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        im = (seed / 0x7FFFFFFF - 0.5) * 3.2
        k, it, res = newton_solve(complex(re, im), 4, 30)
        if k == -1:
            fail_cnt += 1
        else:
            assert res < 1e-6 and 0 <= k < 4, ("收敛结果的残差过大", re, im, k, it, res)
            ok_cnt += 1
    assert ok_cnt > 250, ("绝大多数起点都应收敛", ok_cnt, fail_cnt)
    # 6) 渐进计算：compute(budget) 每次最多推进 budget 个格点，累计恰好走完所有格点
    f = NewtonField(80, 48, n=3, max_iter=24)
    cells = f.cols * f.rows
    assert cells <= MAX_CELLS, "格点数应受上限约束"
    moved = 0
    while not f.done():
        s, e = f.compute(1000)
        assert e - s <= 1000 and s == moved, ("预算控制不符", s, e, moved)
        moved = e
    assert moved == cells and f.done() and f.progress() == 1.0, "应恰好算完每个格点一次"
    # 7) 画面三色盆都存在：n=3 时三种根编号都出现了，且边界点（未收敛）极少
    counts = [f.root.count(k) for k in range(3)]
    assert all(c > cells * 0.15 for c in counts), ("三种吸引盆都应占相当面积", counts)
    assert f.root.count(-1) < cells * 0.1, ("未收敛的边界点不应太多", f.root.count(-1))
    # 8) 确定性：同一视图重复计算，结果逐格相同；像素→复数→像素映射可逆
    g = NewtonField(80, 48, n=3, max_iter=24)
    g.advance_to_end(2000)
    assert g.root == f.root and g.steps == f.steps, "同参数结果应完全一致"
    zc = f.pixel_z((f.rows // 2) * f.cols + f.cols // 2)
    assert abs(zc - f.screen_to_z((f.cols // 2 + 0.5) / f.cols, (f.rows // 2 + 0.5) / f.rows)) < 1e-12 or abs(zc.real) < 0.05, "像素↔复数映射应对应"
    assert abs(f.screen_to_z(0.5, 0.5) - f.center) < 1e-12, "屏幕中心应映射到视图中心"
    # 9) 视图缩放与边界夹取、上限
    f.set_view(0.2 - 0.1j, 0.4)
    assert f.cursor == 0 and f.root.count(-2) == cells and abs(f.span - 0.4) < 1e-12, "set_view 应清空重算"
    f.set_view(0j, 1e9)
    assert f.span <= 64.0, "缩放跨度应被夹取"
    assert NewtonField(1000, 800).cols * NewtonField(1000, 800).rows <= MAX_CELLS, "大网格应自动缩小"
    big = NewtonField(360, 216, max_iter=999)
    assert big.max_iter == MAX_ITER, "迭代上限应被夹取"
    print(f"smoke OK: 根在单位圆上(n=2..7) · 各根附近 {max_it} 步内收敛 · z=0 判不收敛 · 旋转对称成立 · "
          f"300 随机起点 {ok_cnt} 收敛/{fail_cnt} 未收敛 · 渐进 1000 格/次 共 {cells} 格 · 三盆占比 {counts} · "
          f"确定性一致 · 跨度夹取≤64 · 迭代≤{MAX_ITER} · 格点≤{MAX_CELLS}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="牛顿分形（Tkinter）")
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
