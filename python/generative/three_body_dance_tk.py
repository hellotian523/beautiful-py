#!/usr/bin/env python3
"""三体共舞 · 三颗恒星的 figure-eight 周期轨道（Tkinter）。

三颗等质量天体只受彼此引力，采用 velocity-Verlet 积分交替更新位置与速度。
初始位置和速度取自经典的八字形周期解；画面保留有限长度的轨道尾迹，
滑杆改变模拟速度，初始总动量为零。

运行
----
    python three_body_dance_tk.py
    python three_body_dance_tk.py --smoke
    python three_body_dance_tk.py --preview out.svg

空格暂停或继续，R 重置轨道，速度滑杆调整时间流速，Esc 退出。
"""
from __future__ import annotations

import argparse
import math
import random
import sys
from pathlib import Path

MAX_TRAIL = 1800
DT = .004
INITIAL_POSITIONS = ((-.97000436, .24308753), (.97000436, -.24308753), (0., 0.))
INITIAL_VELOCITIES = ((.466203685, .43236573), (.466203685, .43236573),
                      (-.93240737, -.86473146))
BODY_COLORS = ("#54e8df", "#ffd36b", "#f584b8")


def accelerations(positions: list[tuple[float, float]], softening: float = 1e-5) -> list[tuple[float, float]]:
    result = [[0., 0.] for _ in positions]
    for i in range(len(positions)):
        for j in range(i + 1, len(positions)):
            dx = positions[j][0] - positions[i][0]
            dy = positions[j][1] - positions[i][1]
            inv_cube = (dx * dx + dy * dy + softening * softening) ** -1.5
            result[i][0] += dx * inv_cube
            result[i][1] += dy * inv_cube
            result[j][0] -= dx * inv_cube
            result[j][1] -= dy * inv_cube
    return [(x, y) for x, y in result]


class ThreeBody:
    def __init__(self):
        self.positions = [tuple(p) for p in INITIAL_POSITIONS]
        self.velocities = [tuple(v) for v in INITIAL_VELOCITIES]
        self.time = 0.

    def step(self, dt: float = DT) -> None:
        if dt <= 0:
            raise ValueError("时间步长必须大于零")
        a0 = accelerations(self.positions)
        half = [(vx + ax * dt / 2, vy + ay * dt / 2)
                for (vx, vy), (ax, ay) in zip(self.velocities, a0)]
        self.positions = [(x + vx * dt, y + vy * dt)
                          for (x, y), (vx, vy) in zip(self.positions, half)]
        a1 = accelerations(self.positions)
        self.velocities = [(vx + ax * dt / 2, vy + ay * dt / 2)
                           for (vx, vy), (ax, ay) in zip(half, a1)]
        self.time += dt

    def energy(self) -> float:
        kinetic = sum(vx * vx + vy * vy for vx, vy in self.velocities) / 2
        potential = -sum(1 / math.sqrt(
            (self.positions[i][0] - self.positions[j][0]) ** 2
            + (self.positions[i][1] - self.positions[j][1]) ** 2 + 1e-10)
            for i in range(3) for j in range(i + 1, 3))
        return kinetic + potential

    def momentum(self) -> tuple[float, float]:
        return (sum(v[0] for v in self.velocities), sum(v[1] for v in self.velocities))


def sample_orbit(steps: int = 1582, dt: float = DT, stride: int = 2) -> list[list[tuple[float, float]]]:
    system = ThreeBody()
    paths = [[position] for position in system.positions]
    for step in range(steps):
        system.step(dt)
        if step % stride == 0:
            for path, position in zip(paths, system.positions):
                path.append(position)
    return paths


def render_preview(path: str | Path, width: int = 960, height: int = 600) -> None:
    paths = sample_orbit(1582, DT, 2)
    scale = min(width, height) * .34
    center_x, center_y = width / 2, height / 2
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<defs><radialGradient id="bg"><stop stop-color="#18263e"/><stop offset="1" stop-color="#070b16"/></radialGradient>',
        '<radialGradient id="g0"><stop stop-color="#eaffed"/><stop offset=".16" stop-color="#65fff1"/>'
        '<stop offset="1" stop-color="#30a4d7" stop-opacity="0"/></radialGradient>',
        '<radialGradient id="g1"><stop stop-color="#fff8d4"/><stop offset=".16" stop-color="#ffd45d"/>'
        '<stop offset="1" stop-color="#eb8743" stop-opacity="0"/></radialGradient>',
        '<radialGradient id="g2"><stop stop-color="#fff0f5"/><stop offset=".16" stop-color="#ff83bd"/>'
        '<stop offset="1" stop-color="#ad63e6" stop-opacity="0"/></radialGradient></defs>',
        '<rect width="100%" height="100%" fill="url(#bg)"/>',
    ]
    for i, orbit in enumerate(paths):
        points = " ".join(f"{center_x+x*scale:.2f},{center_y-y*scale:.2f}" for x, y in orbit)
        parts.append(f'<polyline points="{points}" fill="none" stroke="{BODY_COLORS[i]}" stroke-opacity=".66" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>')
    for i, position in enumerate([orbit[-1] for orbit in paths]):
        x, y = center_x + position[0] * scale, center_y - position[1] * scale
        parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="27" fill="url(#g{i})"/>')
        parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="6" fill="{BODY_COLORS[i]}"/>')
    parts.append('</svg>')
    Path(path).write_text("\n".join(parts), encoding="utf-8")


def run_gui() -> None:
    import tkinter as tk

    root = tk.Tk()
    root.title("三体共舞 · Figure-Eight Choreography")
    root.geometry("1000x720")
    root.minsize(720, 520)
    root.configure(bg="#080d18")
    canvas = tk.Canvas(root, bg="#080d18", highlightthickness=0)
    canvas.pack(fill="both", expand=True, padx=10, pady=(8, 0))
    bar = tk.Frame(root, bg="#111a2b")
    bar.pack(fill="x", padx=10, pady=10)
    system = ThreeBody()
    trails = [[position] for position in system.positions]
    state = {"running": True, "speed": 5, "frame": 0}
    info = tk.Label(bar, text="", bg="#111a2b", fg="#b7c7dc", font=("TkDefaultFont", 10))
    info.pack(side="right", padx=12)

    def screen(position: tuple[float, float]) -> tuple[float, float]:
        scale = min(canvas.winfo_width(), canvas.winfo_height()) * .39
        return canvas.winfo_width() / 2 + position[0] * scale, canvas.winfo_height() / 2 - position[1] * scale

    def draw() -> None:
        canvas.delete("scene")
        w, h = max(1, canvas.winfo_width()), max(1, canvas.winfo_height())
        rng = random.Random(308)
        for _ in range(115):
            x, y = rng.randrange(w), rng.randrange(h)
            canvas.create_oval(x, y, x + 1.3, y + 1.3, fill="#8494af", outline="", tags="scene")
        for i, path in enumerate(trails):
            if len(path) > 1:
                points = [coord for p in path for coord in screen(p)]
                canvas.create_line(*points, fill=BODY_COLORS[i], width=2, smooth=False,
                                   tags="scene", capstyle="round", joinstyle="round")
        for i, position in enumerate(system.positions):
            x, y = screen(position)
            color = BODY_COLORS[i]
            canvas.create_oval(x - 18, y - 18, x + 18, y + 18, fill="", outline=color,
                               width=1, tags="scene")
            canvas.create_oval(x - 6.5, y - 6.5, x + 6.5, y + 6.5, fill="#fff3d7",
                               outline=color, width=2, tags="scene")
        canvas.create_text(18, 16, anchor="nw", text="THREE-BODY  /  FIGURE EIGHT",
                           fill="#e1edf8", font=("TkDefaultFont", 11, "bold"), tags="scene")
        canvas.create_text(18, 40, anchor="nw", text="三颗等质量恒星沿同一条八字形轨道轮流领舞",
                           fill="#9eafc5", font=("TkDefaultFont", 9), tags="scene")
        info.config(text=f"t = {system.time:05.2f} · E = {system.energy():.5f}")

    def tick() -> None:
        if state["running"]:
            for _ in range(state["speed"]):
                system.step()
                for path, position in zip(trails, system.positions):
                    path.append(position)
                    if len(path) > MAX_TRAIL:
                        del path[:len(path) - MAX_TRAIL]
            state["frame"] += 1
            draw()
        root.after(25, tick)

    def toggle() -> None:
        state["running"] = not state["running"]
        run_button.config(text="暂停" if state["running"] else "继续")

    def reset() -> None:
        nonlocal system, trails
        system = ThreeBody()
        trails = [[position] for position in system.positions]
        draw()

    run_button = tk.Button(bar, text="暂停", command=toggle, relief="flat", bg="#25334a", fg="#f1f5fb",
                           padx=13, pady=5, cursor="hand2")
    run_button.pack(side="left", padx=6, pady=7)
    tk.Button(bar, text="重置  R", command=reset, relief="flat", bg="#25334a", fg="#f1f5fb",
              padx=13, pady=5, cursor="hand2").pack(side="left", padx=6, pady=7)
    tk.Scale(bar, from_=1, to=12, orient="horizontal", label="模拟速度", length=190,
             bg="#111a2b", fg="#dce7f4", troughcolor="#33425a", highlightthickness=0,
             command=lambda value: state.__setitem__("speed", int(float(value)))).pack(side="left", padx=12)
    canvas.bind("<Configure>", lambda _event: draw())
    root.bind("<space>", lambda _e: toggle())
    root.bind("<r>", lambda _e: reset())
    root.bind("<R>", lambda _e: reset())
    root.bind("<Escape>", lambda _e: root.destroy())
    root.after(80, draw)
    root.after(100, tick)
    root.mainloop()


def smoke() -> int:
    system = ThreeBody()
    assert math.dist(system.momentum(), (0, 0)) < 1e-12
    energy = system.energy()
    for _ in range(2000):
        system.step(.002)
    drift = abs(system.energy() - energy) / abs(energy)
    assert drift < 2e-5, drift
    period = 6.3259
    loop = ThreeBody()
    for _ in range(round(period / .002)):
        loop.step(.002)
    position_error = max(math.dist(a, b) for a, b in zip(loop.positions, INITIAL_POSITIONS))
    assert position_error < .015, position_error
    print(f"smoke OK: momentum≈0; relative energy drift={drift:.2e}; one-period return={position_error:.3g}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Three-body figure-eight choreography (Tkinter)")
    parser.add_argument("--smoke", action="store_true", help="run headless physics assertions")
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
