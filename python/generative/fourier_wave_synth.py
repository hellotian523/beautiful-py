#!/usr/bin/env python3
"""傅里叶波形合成器 —— 用旋转圆（本轮）把方波 / 锯齿波 / 三角波一项项“拼”出来。

原理
----
任何周期为 1 的波形都可以写成一系列正弦波之和：
    f(x) = Σ  a_n · sin(2π·n·x + φ_n)
  · 方波：   a_n = 4/(πn)，只取奇数 n
  · 锯齿波： a_n = 2/(πn) · (-1)^(n+1)，取全部 n
  · 三角波： a_n = 8/(π²n²) · (±1)，只取奇数 n（收敛最快）
每个谐波画成一个半径 a_n、角速度 n 的旋转向量，首尾相接（均轮 + 本轮）；
向量链末端的轨迹正是这些正弦波叠加后的结果。

操作
----
    python fourier_wave_synth.py                # 打开窗口（Tkinter）
    python fourier_wave_synth.py --smoke        # 无头冒烟：只跑纯逻辑后退出
    python fourier_wave_synth.py --preview out.png   # 离屏渲染一张代表图

窗口里：顶部按钮切换波形，滑杆调「谐波数量 / 播放速度 / 缩放」，空格暂停，R 重置。
"""
from __future__ import annotations

import argparse
import math
import struct
import sys
import zlib
from pathlib import Path

WAVE_KINDS = ("square", "sawtooth", "triangle")
KIND_NAMES = {"square": "方波", "sawtooth": "锯齿波", "triangle": "三角波"}
MAX_TERMS = 31


# ====================================================================
#  纯逻辑（不依赖任何界面库，--smoke 与单元测试只跑这一部分）
# ====================================================================
def target_wave(kind: str, x: float) -> float:
    """理想波形在相位 x（单位：周期）处的值，取值范围 [-1, 1]。"""
    u = x % 1.0
    if kind == "square":
        return 1.0 if u < 0.5 else -1.0
    if kind == "sawtooth":
        # 与级数 Σ 2/(πn)·(-1)^(n+1)·sin(2πnx) 对应的锯齿波：x=0 处过零、上坡，x=0.5 处跳变
        return 2.0 * u if u < 0.5 else 2.0 * u - 2.0
    if kind == "triangle":
        # 与正弦级数同相位的三角波：x=0 过零上坡，x=0.25 到 +1，x=0.75 到 -1
        if u < 0.25:
            return 4.0 * u
        if u < 0.75:
            return 2.0 - 4.0 * u
        return 4.0 * u - 4.0
    raise ValueError(f"未知波形: {kind}")


def harmonic_terms(kind: str, n_terms: int) -> list[tuple[float, int, float]]:
    """前 n_terms 个谐波：[(振幅 a, 频率倍数 m, 初相位 φ)]，按频率从低到高。"""
    n_terms = max(1, int(n_terms))
    terms: list[tuple[float, int, float]] = []
    if kind == "square":
        for k in range(n_terms):
            m = 2 * k + 1
            terms.append((4.0 / (math.pi * m), m, 0.0))
    elif kind == "sawtooth":
        for m in range(1, n_terms + 1):
            terms.append((2.0 / math.pi * (1.0 if m % 2 else -1.0) / m, m, 0.0))
    elif kind == "triangle":
        for k in range(n_terms):
            m = 2 * k + 1
            sign = 1.0 if k % 2 == 0 else -1.0
            terms.append((8.0 / (math.pi ** 2) * sign / (m * m), m, 0.0))
    else:
        raise ValueError(f"未知波形: {kind}")
    return terms


def wave_value(kind: str, n_terms: int, x: float) -> float:
    """合成波在相位 x 处的值。"""
    return sum(a * math.sin(2.0 * math.pi * m * x + ph) for a, m, ph in harmonic_terms(kind, n_terms))


def epicycle_chain(kind: str, n_terms: int, x: float, scale: float = 1.0,
                   origin: tuple[float, float] = (0.0, 0.0)) -> list[tuple[float, float]]:
    """相位 x 时，旋转向量链的各级节点坐标（屏幕坐标：y 向下）。

    约定：第 k 个向量从上一节点出发，长度 a_k·scale，角度 -2π·m_k·x，
    因此末端节点的 y 坐标 = -scale · wave_value(kind, n_terms, x)。
    """
    px, py = origin
    pts = [(px, py)]
    ang = 2.0 * math.pi * x
    for a, m, ph in harmonic_terms(kind, n_terms):
        theta = -(m * ang + ph)
        px += a * scale * math.cos(theta)
        py += a * scale * math.sin(theta)
        pts.append((px, py))
    return pts


def sampled_wave(kind: str, n_terms: int, x0: float, periods: float = 2.0, samples: int = 240) -> list[float]:
    """从相位 x0 起、连续 periods 个周期的合成波采样值。"""
    return [wave_value(kind, n_terms, x0 + periods * i / (samples - 1)) for i in range(samples)]


def rms_error(kind: str, n_terms: int, samples: int = 400) -> float:
    """合成波与理想波形之间的均方根误差（收敛性指标，随谐波数增加而减小）。"""
    acc = 0.0
    for i in range(samples):
        x = (i + 0.5) / samples
        d = wave_value(kind, n_terms, x) - target_wave(kind, x)
        acc += d * d
    return math.sqrt(acc / samples)


# ====================================================================
#  离屏绘制（纯 Python 写 PNG，--preview 用，与 Tkinter 无关）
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
    """极简 RGB 光栅画布：垂直渐变背景 + 加色柔光点 + 线段。"""

    def __init__(self, w: int, h: int, top=(12, 16, 40), bottom=(3, 4, 12)):
        self.w, self.h = w, h
        self.buf = bytearray(w * h * 3)
        for y in range(h):
            t = y / max(1, h - 1)
            row = bytes(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)) * w
            self.buf[y * w * 3:(y + 1) * w * 3] = row

    def add(self, x: int, y: int, col, a: float = 1.0) -> None:
        """加色混合一个像素。"""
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
                    k = (1.0 - math.sqrt(d2) / rad) ** 2 * a
                    self.add(x, y, col, k)

    def line(self, x0: float, y0: float, x1: float, y1: float, col, a: float = 1.0, thick: float = 1.0) -> None:
        n = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
        for s in range(n + 1):
            t = s / n
            ix, iy = int(round(x0 + (x1 - x0) * t)), int(round(y0 + (y1 - y0) * t))
            self.add(ix, iy, col, a)
            if thick > 1.4:
                self.add(ix + 1, iy, col, a * 0.55)
                self.add(ix, iy + 1, col, a * 0.55)

    def circle(self, cx: float, cy: float, rad: float, col, a: float = 0.35) -> None:
        steps = max(24, int(rad * 2.2))
        px, py = cx + rad, cy
        for s in range(1, steps + 1):
            ang = 2.0 * math.pi * s / steps
            x, y = cx + rad * math.cos(ang), cy + rad * math.sin(ang)
            self.line(px, py, x, y, col, a)
            px, py = x, y

    def save_png(self, path: str | Path) -> None:
        Path(path).write_bytes(_png_bytes(self.w, self.h, self.buf))


def _hue(t: float) -> tuple[int, int, int]:
    """青 → 金 的简易渐变，用于给谐波上色。"""
    t = min(1.0, max(0.0, t))
    return (int(70 + 185 * t), int(220 - 40 * t), int(255 - 210 * t))


def render_preview(path: str | Path, w: int = 960, h: int = 600, kind: str = "square",
                   n_terms: int = 15, phase: float = 0.17) -> None:
    """用程序自身的逻辑离屏画一帧代表画面：左侧本轮链，右侧合成波形。"""
    img = Raster(w, h)
    ox, oy, scale = w * 0.22, h * 0.5, h * 0.235
    # 参考轴
    img.line(0, oy, w, oy, (40, 52, 96), 0.55)
    wave_x0, wave_w, periods = w * 0.44, w * 0.52, 2.0
    amp = h * 0.2
    # 目标波形（细线）
    prev = None
    for i in range(520):
        s = periods * i / 519
        pt = (wave_x0 + wave_w * i / 519, oy - amp * target_wave(kind, phase + s))
        if prev and abs(pt[1] - prev[1]) < amp * 0.9:
            img.line(prev[0], prev[1], pt[0], pt[1], (120, 140, 200), 0.5)
        prev = pt
    # 本轮链
    chain = epicycle_chain(kind, n_terms, phase, scale, (ox, oy))
    for k in range(1, len(chain)):
        cx, cy = chain[k - 1]
        rad = math.hypot(chain[k][0] - cx, chain[k][1] - cy)
        if rad > 1.5:
            img.circle(cx, cy, rad, (90, 120, 200), 0.3)
    for k in range(len(chain) - 1):
        col = _hue(k / max(1, len(chain) - 2))
        img.line(chain[k][0], chain[k][1], chain[k + 1][0], chain[k + 1][1], col, 0.9, 2.0)
        img.glow(chain[k + 1][0], chain[k + 1][1], 7, col, 0.8)
    tip_x, tip_y = chain[-1]
    img.glow(tip_x, tip_y, 16, (255, 230, 150), 0.9)
    # 末端到波形起点的水平引线
    img.line(tip_x, tip_y, wave_x0, oy - amp * (-(tip_y - oy) / scale), (140, 160, 230), 0.45)
    # 合成波形（粗线）
    prev = None
    for i in range(620):
        s = periods * i / 619
        pt = (wave_x0 + wave_w * i / 619, oy - amp * wave_value(kind, n_terms, phase + s))
        if prev:
            col = _hue(i / 619)
            img.line(prev[0], prev[1], pt[0], pt[1], col, 0.95, 2.2)
            img.glow(pt[0], pt[1], 5, col, 0.32)
        prev = pt
    img.save_png(path)


# ====================================================================
#  Tkinter 界面
# ====================================================================
def run_gui() -> None:
    import tkinter as tk  # 延迟导入：无显示环境或 --smoke 时不需要 Tk

    BG, PANEL, TXT, MUTED, ACCENT = "#070a18", "#0e1330", "#e8ecff", "#8d97c4", "#7dd3fc"
    W, H = 1000, 620

    root = tk.Tk()
    root.title("傅里叶波形合成器 · Fourier Wave Synth")
    root.configure(bg=BG)
    root.resizable(False, False)
    canvas = tk.Canvas(root, width=W, height=H, bg=BG, highlightthickness=0)
    canvas.pack()

    state = {"kind": "square", "n": 15, "speed": 0.28, "zoom": 1.0, "phase": 0.0, "paused": False}
    trail: list[tuple[float, float]] = []

    def reset() -> None:
        state["phase"] = 0.0
        trail.clear()

    # ---------------- 底部控制条 ----------------
    bar = tk.Frame(root, bg=PANEL, padx=12, pady=8)
    bar.place(x=16, y=H - 62, width=W - 32)
    kind_var = tk.StringVar(value="square")

    def set_kind(k: str) -> None:
        state["kind"] = k
        reset()
        for b in kind_buttons:
            b.configure(bg=ACCENT if b.cget("text") == KIND_NAMES[k] else "#1b2350",
                        fg="#06111f" if b.cget("text") == KIND_NAMES[k] else TXT)

    kind_buttons = []
    for k in WAVE_KINDS:
        b = tk.Button(bar, text=KIND_NAMES[k], width=6, relief="flat", cursor="hand2",
                      bg="#1b2350", fg=TXT, activebackground=ACCENT, command=lambda kk=k: set_kind(kk))
        b.pack(side="left", padx=(0, 6))
        kind_buttons.append(b)

    def add_scale(label: str, lo: float, hi: float, init: float, fmt, setter) -> None:
        tk.Label(bar, text=label, bg=PANEL, fg=MUTED, font=("TkDefaultFont", 10)).pack(side="left", padx=(14, 4))
        val = tk.Label(bar, text=fmt(init), bg=PANEL, fg=TXT, width=5, font=("TkFixedFont", 10))
        val.pack(side="left")
        s = tk.Scale(bar, from_=lo, to=hi, resolution=1 if hi - lo > 2 else 0.1, orient="horizontal",
                     showvalue=0, length=110, bg=PANEL, troughcolor="#1b2350", highlightthickness=0,
                     fg=TXT, activebackground=ACCENT, command=lambda v, st=setter, lb=val, f=fmt: (st(float(v)), lb.configure(text=f(float(v)))))
        s.set(init)
        s.pack(side="left", padx=(4, 0))
        return s

    add_scale("谐波", 1, MAX_TERMS, 15, lambda v: f"{int(v):2d}", lambda v: state.__setitem__("n", int(v)))
    add_scale("速度", 0.05, 1.2, 0.28, lambda v: f"{v:.2f}", lambda v: state.__setitem__("speed", v))
    add_scale("缩放", 0.5, 1.6, 1.0, lambda v: f"{v:.1f}×", lambda v: state.__setitem__("zoom", v))

    toggle_btn = tk.Button(bar, text="暂停", width=5, relief="flat", cursor="hand2", bg="#1b2350", fg=TXT,
                           activebackground=ACCENT)
    toggle_btn.pack(side="right", padx=(6, 0))
    tk.Button(bar, text="重置", width=5, relief="flat", cursor="hand2", bg="#1b2350", fg=TXT,
              activebackground=ACCENT, command=reset).pack(side="right")

    def toggle() -> None:
        state["paused"] = not state["paused"]
        toggle_btn.configure(text="继续" if state["paused"] else "暂停")

    toggle_btn.configure(command=toggle)

    def on_key(event) -> None:
        if event.keysym == "space":
            toggle()
        elif event.keysym.lower() == "r":
            reset()

    root.bind("<space>", on_key)
    root.bind("r", on_key)
    root.bind("R", on_key)
    root.bind("<Escape>", lambda _e: root.quit())
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    set_kind("square")

    # ---------------- 动画 ----------------
    clock = {"last": None}

    def draw() -> None:
        kind, n = state["kind"], state["n"]
        phase, zoom = state["phase"], state["zoom"]
        canvas.delete("all")
        canvas.create_rectangle(0, 0, W, H, fill=BG, outline="")
        ox, oy, scale = 200, 292, 150 * zoom
        wave_x0, wave_w, amp, periods = 440, 520, 122.0, 2.0
        # 参考轴
        canvas.create_line(0, oy, W, oy, fill="#1b2550")
        for i in range(1, 5):
            y = oy + amp * i / 2
            canvas.create_line(wave_x0, y, wave_x0 + wave_w, y, fill="#111938")
            canvas.create_line(wave_x0, 2 * oy - y, wave_x0 + wave_w, 2 * oy - y, fill="#111938")
        # 目标波形
        prev = None
        for i in range(0, 401):
            s = periods * i / 400
            pt = (wave_x0 + wave_w * i / 400, oy - amp * target_wave(kind, phase + s))
            if prev and abs(pt[1] - prev[1]) < amp * 0.9:
                canvas.create_line(prev[0], prev[1], pt[0], pt[1], fill="#55639a")
            prev = pt
        # 本轮链
        chain = epicycle_chain(kind, n, phase, scale, (ox, oy))
        for k in range(1, len(chain)):
            cx, cy = chain[k - 1]
            rad = math.hypot(chain[k][0] - cx, chain[k][1] - cy)
            if rad > 1.2:
                canvas.create_oval(cx - rad, cy - rad, cx + rad, cy + rad, outline="#3b4c8c")
        for k in range(len(chain) - 1):
            r, g, b = _hue(k / max(1, len(chain) - 2))
            col = f"#{r:02x}{g:02x}{b:02x}"
            canvas.create_line(chain[k][0], chain[k][1], chain[k + 1][0], chain[k + 1][1], fill=col, width=2)
            if k:
                x, y = chain[k]
                canvas.create_oval(x - 3, y - 3, x + 3, y + 3, fill=col, outline="")
        tip = chain[-1]
        canvas.create_oval(tip[0] - 6, tip[1] - 6, tip[0] + 6, tip[1] + 6, fill="#fff3c4", outline="#fbbf24", width=2)
        # 末端轨迹
        trail.append(tip)
        if len(trail) > 140:
            del trail[:-140]
        for a, b in zip(trail, trail[1:]):
            canvas.create_line(a[0], a[1], b[0], b[1], fill="#fde68a")
        # 引线 + 合成波形
        canvas.create_line(tip[0], tip[1], wave_x0, oy - amp * (-(tip[1] - oy) / scale), fill="#5b6ba8", dash=(4, 4))
        prev = None
        for i in range(0, 521):
            s = periods * i / 520
            pt = (wave_x0 + wave_w * i / 520, oy - amp * wave_value(kind, n, phase + s))
            if prev:
                r, g, b = _hue(i / 520)
                canvas.create_line(prev[0], prev[1], pt[0], pt[1], fill=f"#{r:02x}{g:02x}{b:02x}", width=3)
            prev = pt
        # 文案
        canvas.create_text(24, 26, anchor="nw", text="傅里叶波形合成器", fill=TXT, font=("TkDefaultFont", 17, "bold"))
        canvas.create_text(24, 54, anchor="nw", fill=MUTED, font=("TkDefaultFont", 10),
                           text="每个圆是一个谐波：半径 = 振幅，转速 = 频率倍数")
        canvas.create_text(W - 24, 26, anchor="ne", fill=ACCENT, font=("TkFixedFont", 11),
                           text=f"{KIND_NAMES[kind]} · 前 {n} 项谐波")
        canvas.create_text(W - 24, 50, anchor="ne", fill=MUTED, font=("TkFixedFont", 10),
                           text=f"与理想波形误差 RMS = {rms_error(kind, n):.3f}")
        canvas.create_text(24, H - 82, anchor="sw", fill=MUTED, font=("TkDefaultFont", 10),
                           text="空格 暂停/继续 · R 重置 · Esc 退出")

    def tick() -> None:
        import time
        now = time.perf_counter()
        dt = 0.0 if clock["last"] is None else min(0.05, now - clock["last"])
        clock["last"] = now
        if not state["paused"]:
            state["phase"] = (state["phase"] + state["speed"] * dt) % 1.0
        draw()
        root.after(16, tick)

    tick()
    root.mainloop()


# ====================================================================
#  命令行入口
# ====================================================================
def smoke(steps: int = 120) -> int:
    """无头冒烟：对三种波形分别检查谐波数增加时误差单调下降、合成值有界。"""
    for kind in WAVE_KINDS:
        errs = [rms_error(kind, n) for n in (1, 3, 7, 15, MAX_TERMS)]
        assert all(errs[i + 1] <= errs[i] + 1e-9 for i in range(len(errs) - 1)), (kind, errs)
        assert errs[-1] < 0.1, (kind, errs[-1])
    phase = 0.0
    peak = 0.0
    for _ in range(steps):
        phase += 0.01
        for kind in WAVE_KINDS:
            chain = epicycle_chain(kind, 15, phase, 100.0, (200.0, 200.0))
            val = wave_value(kind, 15, phase)
            tip_val = -(chain[-1][1] - 200.0) / 100.0
            assert abs(tip_val - val) < 1e-6, (kind, tip_val, val)
            peak = max(peak, abs(val))
    assert 0.9 < peak <= 1.2, peak
    print(f"smoke OK: 3 种波形 × {steps} 步，末端节点与合成值一致；方波前 15 项 RMS={rms_error('square', 15):.3f}，"
          f"锯齿波={rms_error('sawtooth', 15):.3f}，三角波={rms_error('triangle', 15):.3f}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="傅里叶波形合成器（Tkinter）")
    ap.add_argument("--smoke", action="store_true", help="无头冒烟：跑若干步纯逻辑后退出")
    ap.add_argument("--steps", type=int, default=120, help="冒烟步数")
    ap.add_argument("--preview", default="", help="离屏渲染代表图到指定 PNG 路径后退出")
    ap.add_argument("--kind", default="square", choices=WAVE_KINDS)
    ap.add_argument("--terms", type=int, default=15)
    args = ap.parse_args(argv)
    if args.smoke:
        return smoke(args.steps)
    if args.preview:
        render_preview(args.preview, kind=args.kind, n_terms=max(1, min(MAX_TERMS, args.terms)))
        print(f"preview saved: {args.preview}")
        return 0
    try:
        run_gui()
    except ImportError as exc:  # 没有 Tk 的精简 Python
        print(f"无法启动图形界面（缺少 tkinter）：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
