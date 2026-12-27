#!/usr/bin/env python3
"""迷宫生成与求解动画 —— 深度优先“凿墙”生成 + 广度优先“涨潮”寻路（Tkinter）。

原理
----
· 生成：随机化深度优先搜索（递归回溯法）。从左上角出发，每次随机走向一个还没访问的相邻格子，
  并把中间的墙打通；走进死胡同就退回上一个分叉点。这样得到的是一棵“生成树”：任意两点之间
  恰好只有一条通路，没有环，也没有孤立区域。
· 求解：广度优先搜索（BFS）从入口一层层向外扩散，第一次碰到出口时的父节点链就是最短路径。

操作
----
    python maze_solver_tk.py                  # 打开窗口（Tkinter）
    python maze_solver_tk.py --smoke          # 无头冒烟：生成 / 求解纯逻辑后退出
    python maze_solver_tk.py --preview out.png     # 离屏渲染代表图

窗口里：先看迷宫被一格一格凿出来，再看搜索波前铺开、最短路径亮起。滑杆调「列数 / 速度」，
按钮「新迷宫 / 暂停 / 重放求解」，空格暂停，R 换新迷宫，Esc 退出。
"""
from __future__ import annotations

import argparse
import math
import random
import struct
import sys
import zlib
from collections import deque
from pathlib import Path

Cell = tuple[int, int]


# ====================================================================
#  纯逻辑：迷宫数据结构、生成与求解
# ====================================================================
def edge(a: Cell, b: Cell) -> tuple[Cell, Cell]:
    """无向边的规范表示（用于集合里判断某条墙是否已被打通）。"""
    return (a, b) if a < b else (b, a)


class Maze:
    """只记录“哪些相邻格子之间打通了”，没打通的相邻格子之间就是墙。"""

    def __init__(self, cols: int, rows: int, seed: int = 0):
        self.cols, self.rows = cols, rows
        self.rng = random.Random(seed)
        self.carved: list[tuple[Cell, Cell]] = []     # 按打通顺序记录的边（也是生成动画的剧本）
        self.open_edges: set[tuple[Cell, Cell]] = set()

    def inside(self, c: Cell) -> bool:
        return 0 <= c[0] < self.cols and 0 <= c[1] < self.rows

    def neighbors(self, c: Cell) -> list[Cell]:
        x, y = c
        return [n for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if self.inside(n)]

    def is_open(self, a: Cell, b: Cell) -> bool:
        return edge(a, b) in self.open_edges

    def carve(self, a: Cell, b: Cell) -> None:
        e = edge(a, b)
        if e not in self.open_edges:
            self.open_edges.add(e)
            self.carved.append(e)

    def generate(self, seed: int | None = None) -> "Maze":
        """迭代版递归回溯：用显式栈避免大迷宫时触发 Python 递归深度限制。"""
        if seed is not None:
            self.rng = random.Random(seed)
        self.carved.clear()
        self.open_edges.clear()
        start = (0, 0)
        visited = {start}
        stack = [start]
        while stack:
            cur = stack[-1]
            options = [n for n in self.neighbors(cur) if n not in visited]
            if not options:
                stack.pop()
                continue
            nxt = self.rng.choice(options)
            self.carve(cur, nxt)
            visited.add(nxt)
            stack.append(nxt)
        return self

    def is_perfect(self) -> bool:
        """是否为一棵生成树：全部格子连通，且被打通的边数 = 格子数 - 1。"""
        total = self.cols * self.rows
        if len(self.open_edges) != total - 1:
            return False
        adj: dict[Cell, list[Cell]] = {}
        for a, b in self.open_edges:
            adj.setdefault(a, []).append(b)
            adj.setdefault(b, []).append(a)
        seen = {(0, 0)}
        stack = [(0, 0)]
        while stack:
            c = stack.pop()
            for n in adj.get(c, ()):
                if n not in seen:
                    seen.add(n)
                    stack.append(n)
        return len(seen) == total

    def solve(self, start: Cell | None = None, goal: Cell | None = None) -> tuple[list[Cell], list[Cell]]:
        """BFS 求最短路径，返回 (按出队顺序的访问序列, 从入口到出口的路径)。"""
        start = start or (0, 0)
        goal = goal or (self.cols - 1, self.rows - 1)
        parent: dict[Cell, Cell | None] = {start: None}
        order: list[Cell] = []
        q: deque[Cell] = deque([start])
        while q:
            cur = q.popleft()
            order.append(cur)
            if cur == goal:
                break
            for n in self.neighbors(cur):
                if n not in parent and self.is_open(cur, n):
                    parent[n] = cur
                    q.append(n)
        if goal not in parent:
            return order, []
        path: list[Cell] = []
        node: Cell | None = goal
        while node is not None:
            path.append(node)
            node = parent[node]
        path.reverse()
        return order, path


def manhattan(a: Cell, b: Cell) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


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
    def __init__(self, w: int, h: int, top=(9, 13, 32), bottom=(3, 5, 14)):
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

    def fill_rect(self, x0: int, y0: int, x1: int, y1: int, col, a: float = 1.0) -> None:
        for y in range(max(0, y0), min(self.h - 1, y1) + 1):
            for x in range(max(0, x0), min(self.w - 1, x1) + 1):
                self.add(x, y, col, a)

    def line(self, x0: float, y0: float, x1: float, y1: float, col, a: float = 1.0, thick: int = 1) -> None:
        n = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
        half = thick // 2
        for s in range(n + 1):
            t = s / n
            ix, iy = int(round(x0 + (x1 - x0) * t)), int(round(y0 + (y1 - y0) * t))
            for oy in range(-half, half + 1):
                for ox in range(-half, half + 1):
                    self.add(ix + ox, iy + oy, col, a)

    def save_png(self, path: str | Path) -> None:
        Path(path).write_bytes(_png_bytes(self.w, self.h, self.buf))


def _heat(t: float) -> tuple[int, int, int]:
    """0 → 深蓝紫，1 → 亮金。"""
    t = min(1.0, max(0.0, t))
    return (int(70 + 185 * t), int(70 + 130 * t), int(200 - 80 * t))


def render_preview(path: str | Path, w: int = 960, h: int = 600, cols: int = 39, rows: int = 23,
                   seed: int = 20240607) -> None:
    """离屏渲染：画一座完整迷宫，按 BFS 访问顺序给格子染上“热度”，并点亮最短路径。"""
    maze = Maze(cols, rows, seed).generate()
    order, route = maze.solve()
    img = Raster(w, h)
    margin, wall = 26, 2
    cs = min((w - 2 * margin) / cols, (h - 2 * margin) / rows)
    ox = (w - cols * cs) / 2
    oy = (h - rows * cs) / 2

    def px(x: float) -> int:
        return int(round(ox + x * cs))

    def py(y: float) -> int:
        return int(round(oy + y * cs))

    # 访问热力
    reach = max(1, len(order) - 1)
    for i, (x, y) in enumerate(order):
        col = _heat(i / reach)
        img.fill_rect(px(x) + 2, py(y) + 2, px(x + 1) - 2, py(y + 1) - 2, col, 0.16 + 0.2 * i / reach)
    # 最短路径（发光粗线）
    for (x0, y0), (x1, y1) in zip(route, route[1:]):
        img.line(px(x0 + 0.5), py(y0 + 0.5), px(x1 + 0.5), py(y1 + 0.5), (253, 224, 71), 0.55, 5)
    for (x, y) in route:
        img.glow(px(x + 0.5), py(y + 0.5), max(6.0, cs * 0.55), (255, 236, 150), 0.7)
    # 墙
    wall_col = (140, 160, 240)
    for y in range(rows):
        for x in range(cols):
            c = (x, y)
            if x == 0:
                img.line(px(0), py(y), px(0), py(y + 1), wall_col, 0.9, wall)
            if not (x + 1 < cols and maze.is_open(c, (x + 1, y))):
                img.line(px(x + 1), py(y), px(x + 1), py(y + 1), wall_col, 0.9, wall)
            if y == 0:
                img.line(px(x), py(0), px(x + 1), py(0), wall_col, 0.9, wall)
            if not (y + 1 < rows and maze.is_open(c, (x, y + 1))):
                img.line(px(x), py(y + 1), px(x + 1), py(y + 1), wall_col, 0.9, wall)
    # 起点与终点标记
    img.glow(px(0.5), py(0.5), cs * 0.9, (52, 211, 153), 0.95)
    img.glow(px(cols - 0.5), py(rows - 0.5), cs * 0.9, (244, 114, 182), 0.95)
    img.save_png(path)


# ====================================================================
#  Tkinter 界面
# ====================================================================
def run_gui() -> None:
    import tkinter as tk
    import time

    BG, PANEL, TXT, MUTED, ACCENT = "#060916", "#0e1330", "#e8ecff", "#8d97c4", "#7dd3fc"
    W, H, BAR = 1000, 640, 66
    root = tk.Tk()
    root.title("迷宫生成与求解 · Maze Generator & Solver")
    root.configure(bg=BG)
    root.resizable(False, False)
    cw, ch = W, H - BAR
    canvas = tk.Canvas(root, width=cw, height=ch, bg=BG, highlightthickness=0)
    canvas.pack(side="top")

    st = {"cols": 39, "rows": 23, "seed": 1, "speed": 8, "paused": False,
          "phase": "gen", "gen_i": 0, "solve_i": 0, "path_i": 0, "acc": 0.0, "last": 0.0,
          "maze": None, "order": [], "path": [], "cols_done": 0}

    def new_maze(change_seed: bool = True) -> None:
        if change_seed:
            st["seed"] = random.randrange(1, 10 ** 6)
        cols, rows = st["cols"], st["rows"]
        maze = Maze(cols, rows, st["seed"]).generate()
        st["maze"] = maze
        st["order"], st["path"] = maze.solve()
        st.update(phase="gen", gen_i=0, solve_i=0, path_i=0, acc=0.0)

    def replay_solve() -> None:
        if st["maze"] is not None:
            st.update(phase="solve", gen_i=len(st["maze"].carved), solve_i=0, path_i=0, acc=0.0)

    # ---------------- 底部控制条 ----------------
    bar = tk.Frame(root, bg=PANEL)
    bar.place(x=0, y=ch, width=W, height=BAR)
    bs = dict(relief="flat", cursor="hand2", bg="#1b2350", fg=TXT, activebackground=ACCENT, padx=10, pady=4)
    run_btn = tk.Button(bar, text="暂停", command=lambda: toggle_run(), **bs)
    run_btn.pack(side="right", padx=(4, 12), pady=12)
    tk.Button(bar, text="重放求解", command=replay_solve, **bs).pack(side="right", padx=4, pady=12)
    tk.Button(bar, text="新迷宫", command=lambda: new_maze(), **bs).pack(side="right", padx=4, pady=12)

    def toggle_run() -> None:
        st["paused"] = not st["paused"]
        run_btn.configure(text="继续" if st["paused"] else "暂停")

    def add_scale(label: str, lo: int, hi: int, init: int, fmt, setter) -> None:
        tk.Label(bar, text=label, bg=PANEL, fg=MUTED, font=("TkDefaultFont", 9)).pack(side="left", padx=(12, 2))
        val = tk.Label(bar, text=fmt(init), bg=PANEL, fg=TXT, width=5, font=("TkFixedFont", 9))
        val.pack(side="left")
        s = tk.Scale(bar, from_=lo, to=hi, resolution=2 if hi - lo > 10 else 1, orient="horizontal", showvalue=0,
                     length=110, bg=PANEL, troughcolor="#1b2350", highlightthickness=0, activebackground=ACCENT,
                     command=lambda v, st_=setter, lb=val, f=fmt: (st_(int(float(v))), lb.configure(text=f(int(float(v))))))
        s.set(init)
        s.pack(side="left", padx=(2, 0))

    def set_cols(v: int) -> None:
        if v != st["cols"]:
            st["cols"], st["rows"] = v, max(11, int(round(v * 0.6)) | 1)
            new_maze(change_seed=False)

    add_scale("列数", 19, 55, 39, lambda v: f"{v}×{max(11, int(round(v * 0.6)) | 1)}", set_cols)
    add_scale("速度", 1, 40, 8, lambda v: f"{v}/帧", lambda v: st.__setitem__("speed", v))

    def layout() -> tuple[float, float, float, float, float]:
        cols, rows = st["cols"], st["rows"]
        cs = min((cw - 40) / cols, (ch - 40) / rows)
        return cs, (cw - cols * cs) / 2, (ch - rows * cs) / 2, cols, rows

    def draw() -> None:
        maze: Maze = st["maze"]
        if maze is None:
            return
        cs, ox, oy, cols, rows = layout()
        canvas.delete("all")
        canvas.create_rectangle(0, 0, cw, ch, fill=BG, outline="")
        opened = set(maze.carved[:st["gen_i"]])
        # 搜索热度
        if st["phase"] in ("solve", "path", "done"):
            n = st["solve_i"]
            for i in range(min(n, len(st["order"]))):
                x, y = st["order"][i]
                t = i / max(1, len(st["order"]) - 1)
                col = _heat(t)
                canvas.create_rectangle(ox + x * cs + 2, oy + y * cs + 2, ox + (x + 1) * cs - 2, oy + (y + 1) * cs - 2,
                                        fill=f"#{col[0]:02x}{col[1]:02x}{col[2]:02x}", outline="", stipple="gray25")
            if n and n <= len(st["order"]):
                fx, fy = st["order"][min(n, len(st["order"])) - 1]
                canvas.create_oval(ox + (fx + 0.25) * cs, oy + (fy + 0.25) * cs, ox + (fx + 0.75) * cs, oy + (fy + 0.75) * cs,
                                   fill="#ffffff", outline="")
        # 已点亮的最短路径
        if st["phase"] in ("path", "done") and len(st["path"]) > 1:
            pts: list[float] = []
            for (x, y) in st["path"][:st["path_i"]]:
                pts += [ox + (x + 0.5) * cs, oy + (y + 0.5) * cs]
            if len(pts) >= 4:
                canvas.create_line(*pts, fill="#fde68a", width=max(3.0, cs * 0.34), capstyle="round", joinstyle="round")
                canvas.create_line(*pts, fill="#fffbe6", width=max(1.0, cs * 0.10), capstyle="round", joinstyle="round")
        # 墙
        wc = "#8fa3f5"
        for y in range(rows):
            for x in range(cols):
                c = (x, y)
                x0, y0, x1, y1 = ox + x * cs, oy + y * cs, ox + (x + 1) * cs, oy + (y + 1) * cs
                if x == 0:
                    canvas.create_line(x0, y0, x0, y1, fill=wc, width=2)
                if not (x + 1 < cols and edge(c, (x + 1, y)) in opened):
                    canvas.create_line(x1, y0, x1, y1, fill=wc, width=2)
                if y == 0:
                    canvas.create_line(x0, y0, x1, y0, fill=wc, width=2)
                if not (y + 1 < rows and edge(c, (x, y + 1)) in opened):
                    canvas.create_line(x0, y1, x1, y1, fill=wc, width=2)
        # 入口 / 出口
        canvas.create_oval(ox + 0.22 * cs, oy + 0.22 * cs, ox + 0.78 * cs, oy + 0.78 * cs, fill="#34d399", outline="")
        canvas.create_oval(ox + (cols - 0.78) * cs, oy + (rows - 0.22) * cs, ox + (cols - 0.22) * cs, oy + (rows - 0.78) * cs,
                           fill="#f472b6", outline="")
        canvas.create_text(14, 14, anchor="nw", fill=TXT, font=("TkDefaultFont", 13, "bold"), text="迷宫生成与求解")
        phase_txt = {"gen": "正在凿墙生成…", "solve": "BFS 搜索波前扩散…", "path": "回溯最短路径…", "done": "完成"}[st["phase"]]
        canvas.create_text(cw - 14, 14, anchor="ne", fill=MUTED, font=("TkFixedFont", 10),
                           text=f"{phase_txt} · {cols}×{rows} · 已访问 {st['solve_i']} 格 · 路径长 {len(st['path'])}")

    def tick() -> None:
        now = time.perf_counter()
        dt = min(0.1, now - st["last"]) if st["last"] else 0.0
        st["last"] = now
        maze: Maze = st["maze"]
        if not st["paused"] and maze is not None:
            st["acc"] += dt * 60.0 + 0.6            # 至少推进一点，保证低帧率时也在动
            steps = min(st["speed"], int(st["acc"]))
            st["acc"] -= steps
            for _ in range(steps):
                if st["phase"] == "gen":
                    st["gen_i"] += 1
                    if st["gen_i"] >= len(maze.carved):
                        st.update(phase="solve", solve_i=0)
                elif st["phase"] == "solve":
                    st["solve_i"] += 1
                    if st["solve_i"] >= len(st["order"]):
                        st.update(phase="path", path_i=0)
                elif st["phase"] == "path":
                    st["path_i"] += 1
                    if st["path_i"] >= len(st["path"]):
                        st.update(phase="done")
                else:
                    break
        draw()
        root.after(33, tick)

    def on_key(event) -> None:
        if event.keysym == "space":
            toggle_run()
        elif event.keysym.lower() == "r":
            new_maze()

    root.bind("<space>", on_key)
    root.bind("r", on_key)
    root.bind("R", on_key)
    root.bind("<Escape>", lambda _e: root.quit())
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    new_maze(change_seed=False)
    tick()
    root.mainloop()


# ====================================================================
#  命令行入口
# ====================================================================
def smoke(seeds: int = 12) -> int:
    """无头冒烟：多种子生成迷宫，验证连通性、树结构，以及 BFS 路径长度与曼哈顿下界。"""
    total_steps = 0
    for seed in range(1, seeds + 1):
        for cols, rows in ((11, 9), (25, 15), (39, 23)):
            maze = Maze(cols, rows, seed).generate()
            assert maze.is_perfect(), (seed, cols, rows, "不是生成树")
            assert len(maze.carved) == cols * rows - 1
            order, path = maze.solve()
            assert order and path and order[-1] == (cols - 1, rows - 1)
            assert path[0] == (0, 0) and path[-1] == (cols - 1, rows - 1)
            assert len(path) - 1 >= manhattan((0, 0), (cols - 1, rows - 1))
            for a, b in zip(path, path[1:]):
                assert manhattan(a, b) == 1 and maze.is_open(a, b), "路径经过的边必须相邻且已打通"
            total_steps += len(order)
    # 同样的种子必须得到同样的迷宫
    assert Maze(15, 9, 7).generate().carved == Maze(15, 9, 7).generate().carved
    m = Maze(20, 12, 5)
    m.generate()
    _, path = m.solve()
    print(f"smoke OK: {seeds} 个种子 × 3 种尺寸均为生成树；示例 20×12 迷宫 BFS 路径长 {len(path) - 1}，累计访问 {total_steps} 格")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="迷宫生成与求解动画（Tkinter）")
    ap.add_argument("--smoke", action="store_true", help="无头冒烟：跑纯逻辑后退出")
    ap.add_argument("--seeds", type=int, default=12, help="冒烟测试的种子数量")
    ap.add_argument("--preview", default="", help="离屏渲染代表图到指定 PNG 路径后退出")
    args = ap.parse_args(argv)
    if args.smoke:
        return smoke(args.seeds)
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
