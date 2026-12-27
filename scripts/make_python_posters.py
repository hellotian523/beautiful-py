#!/usr/bin/env python3
"""为缺少缩略图的 Python 作品生成原创代表图（静态海报）。

背景
----
这些 Python 作品是 turtle / tkinter 桌面程序，需要图形界面才能运行，无法像 Web 页面那样直接截图。
这里为每个作品单独编写一段 Canvas 2D 绘制程序（与该作品同一套数学：N 体引力积分、洛伦兹方程、
极坐标曼陀罗、烟花粒子、心形参数方程、递归分形树、四维超立方体投影……），在无头 Chromium 里
同步画完 960×600 一帧并截图，再用 ffmpeg 压成 JPEG，写回 `assets/previews/<id>.jpg` 与 gallery.json 的 `img`。

用法
----
    python scripts/make_python_posters.py              # 只补 gallery.json 里没有 img（或文件缺失）的 Python 作品
    python scripts/make_python_posters.py --force      # 全部重新生成
    python scripts/make_python_posters.py --only sakura_tree,neon_mandala

依赖：本机无头 Chromium（同 make_thumbnails.py）、ffmpeg。所有素材均为本脚本原创绘制。
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.make_thumbnails import find_chrome, shot, to_jpeg  # noqa: E402

GALLERY_JSON = ROOT / "gallery.json"
PREVIEW_DIR = ROOT / "assets" / "previews"

SHARED_JS = r"""
const W = 960, H = 600, c = document.getElementById("c"), g = c.getContext("2d");
let _s = 20240601;
function rnd() { _s = (Math.imul(_s, 1664525) + 1013904223) >>> 0; return _s / 4294967296; }
function rr(a, b) { return a + (b - a) * rnd(); }
function bg(c1, c2) { const gr = g.createLinearGradient(0, 0, 0, H); gr.addColorStop(0, c1); gr.addColorStop(1, c2); g.fillStyle = gr; g.fillRect(0, 0, W, H); }
function vignette(a) { const gr = g.createRadialGradient(W / 2, H / 2, H * 0.32, W / 2, H / 2, H * 0.95); gr.addColorStop(0, "rgba(0,0,0,0)"); gr.addColorStop(1, "rgba(0,0,0," + a + ")"); g.fillStyle = gr; g.fillRect(0, 0, W, H); }
function heartPath(x, y, s, rot) {
  g.save(); g.translate(x, y); g.rotate(rot || 0); g.scale(s / 16, s / 16); g.beginPath();
  for (let i = 0; i <= 56; i++) {
    const t = i / 56 * Math.PI * 2;
    const hx = 16 * Math.pow(Math.sin(t), 3);
    const hy = -(13 * Math.cos(t) - 5 * Math.cos(2 * t) - 2 * Math.cos(3 * t) - Math.cos(4 * t));
    if (i) g.lineTo(hx, hy); else g.moveTo(hx, hy);
  }
  g.closePath(); g.restore();
}
"""

# 每个作品的绘制代码：与对应的 Python 作品同一套数学与配色思路，但为 960×600 横版海报重新构图。
POSTER_JS: dict[str, str] = {}

# ---------- 1. 双星系引力碰撞：两个核 + 约 1750 颗检验粒子，真实积分出潮汐尾与引力桥 ----------
POSTER_JS["galaxy_collision"] = r"""
const G = 1, DT = 0.5, STEPS = 660, EPS2 = 18 * 18;
const cores = [
  { x: -150, y: -25, vx: 2.1, vy: 0.95, m: 6000, col: [112, 168, 255] },
  { x: 150, y: 25, vx: -2.625, vy: -1.1875, m: 4800, col: [255, 196, 96] }
];
const P = [];
cores.forEach((co, k) => {
  const n = k ? 820 : 960;
  for (let i = 0; i < n; i++) {
    const arm = i % 2, r0 = 12 + Math.pow(rnd(), 0.72) * 108;
    const a = arm * Math.PI + r0 * 0.052 + rr(-0.42, 0.42) + k * 1.15;
    const ex = Math.cos(a), ey = Math.sin(a) * 0.55;
    const vc = Math.sqrt(G * co.m * r0 * r0 / Math.pow(r0 * r0 + EPS2, 1.5));
    const tx = -Math.sin(a), ty = 0.55 * Math.cos(a), tl = Math.hypot(tx, ty) || 1;
    P.push({ x: co.x + ex * r0, y: co.y + ey * r0, vx: co.vx + tx / tl * vc, vy: co.vy + ty / tl * vc,
             k, tr: [], trR: [] });
  }
});
function accel(px, py) {
  let ax = 0, ay = 0;
  for (const co of cores) {
    const dx = co.x - px, dy = co.y - py;
    const f = G * co.m / Math.pow(dx * dx + dy * dy + EPS2, 1.5);
    ax += dx * f; ay += dy * f;
  }
  return [ax, ay];
}
for (let s = 0; s < STEPS; s++) {
  // 两个核互相绕转
  const dx = cores[1].x - cores[0].x, dy = cores[1].y - cores[0].y;
  const f = G / Math.pow(dx * dx + dy * dy + EPS2, 1.5);
  cores[0].vx += dx * f * cores[1].m * DT; cores[0].vy += dy * f * cores[1].m * DT;
  cores[1].vx -= dx * f * cores[0].m * DT; cores[1].vy -= dy * f * cores[0].m * DT;
  for (const co of cores) { co.x += co.vx * DT; co.y += co.vy * DT; }
  for (const p of P) {
    const a = accel(p.x, p.y);
    p.vx += a[0] * DT; p.vy += a[1] * DT;
    p.x += p.vx * DT; p.y += p.vy * DT;
    if (s % 22 === 0) { p.tr.push(p.x, p.y); if (p.tr.length > 36) p.tr.splice(0, 2); }
  }
}
const SX = 480 + 300, SY = 300 - 30, S = 0.86;   // 世界坐标 → 屏幕（碰撞后双核移到画面中央）
bg("#02030a", "#050716");
g.globalCompositeOperation = "lighter";
// 很淡的星云底光
[[470, 285, 260, "rgba(70,90,190,0.20)"], [560, 300, 240, "rgba(190,120,40,0.16)"]].forEach(([x, y, r, col]) => {
  const gr = g.createRadialGradient(x, y, 0, x, y, r); gr.addColorStop(0, col); gr.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = gr; g.fillRect(0, 0, W, H);
});
// 潮汐尾流线：每颗粒子最近 18 个采样点的折线
for (const p of P) {
  const col = p.k ? "255,190,96" : "120,170,255";
  g.strokeStyle = "rgba(" + col + ",0.10)"; g.lineWidth = 1;
  g.beginPath();
  for (let i = 0; i < p.tr.length; i += 2) {
    const x = SX + p.tr[i] * S, y = SY + p.tr[i + 1] * S;
    if (i) g.lineTo(x, y); else g.moveTo(x, y);
  }
  g.stroke();
}
// 粒子本体：先大而淡的光晕，再小而亮的星点
for (const p of P) {
  const x = SX + p.x * S, y = SY + p.y * S;
  if (x < -10 || x > W + 10 || y < -10 || y > H + 10) continue;
  const warm = p.k === 1;
  g.fillStyle = warm ? "rgba(255,200,110,0.10)" : "rgba(130,180,255,0.10)";
  g.beginPath(); g.arc(x, y, 3.6, 0, 6.2832); g.fill();
  g.fillStyle = warm ? "rgba(255,232,180,0.72)" : "rgba(214,232,255,0.74)";
  g.beginPath(); g.arc(x, y, rr(0.7, 1.3), 0, 6.2832); g.fill();
}
// 两个星系核的辉光
cores.forEach((co, k) => {
  const x = SX + co.x * S, y = SY + co.y * S;
  const gr = g.createRadialGradient(x, y, 0, x, y, 84);
  gr.addColorStop(0, k ? "rgba(255,240,200,0.95)" : "rgba(220,236,255,0.95)");
  gr.addColorStop(0.18, k ? "rgba(255,190,90,0.55)" : "rgba(120,170,255,0.55)");
  gr.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = gr; g.beginPath(); g.arc(x, y, 84, 0, 6.2832); g.fill();
});
g.globalCompositeOperation = "source-over";
vignette(0.55);
"""

# ---------- 2. 洛伦兹奇异吸引子：RK4 积分，3D 旋转透视 + 色相沿线渐变 ----------
POSTER_JS["lorenz_attractor_3d"] = r"""
bg("#04050e", "#070a1c");
const sig = 10, rho = 28, beta = 8 / 3, dt = 0.004, N = 42000;
function d(s) { return [sig * (s[1] - s[0]), s[0] * (rho - s[2]) - s[1], s[0] * s[1] - beta * s[2]]; }
let st = [0.1, 0, 20];
const pts = [];
for (let i = 0; i < N; i++) {
  const a = d(st), b = d([st[0] + a[0] * dt / 2, st[1] + a[1] * dt / 2, st[2] + a[2] * dt / 2]);
  const c2 = d([st[0] + b[0] * dt / 2, st[1] + b[1] * dt / 2, st[2] + b[2] * dt / 2]);
  const e = d([st[0] + c2[0] * dt, st[1] + c2[1] * dt, st[2] + c2[2] * dt]);
  st = [st[0] + dt / 6 * (a[0] + 2 * b[0] + 2 * c2[0] + e[0]),
        st[1] + dt / 6 * (a[1] + 2 * b[1] + 2 * c2[1] + e[1]),
        st[2] + dt / 6 * (a[2] + 2 * b[2] + 2 * c2[2] + e[2])];
  if (i > 600 && i % 2 === 0) pts.push([st[0], st[1], st[2]]);
}
const yaw = 0.92, pitch = 0.36, cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
const sc = 12.2, cx0 = W / 2, cy0 = H / 2 + 6;
function proj(p) {
  const x = p[0], y = p[1], z = p[2] - 25;
  const x1 = x * cy - y * sy, y1 = x * sy + y * cy;
  const y2 = y1 * cp - z * sp, z2 = y1 * sp + z * cp;
  const persp = 1.0 / (1.0 - z2 * 0.0016);
  return [cx0 + x1 * sc * persp, cy0 - y2 * sc * persp];
}
const glow = g.createRadialGradient(W / 2, H / 2, 20, W / 2, H / 2, 420);
glow.addColorStop(0, "rgba(80,50,180,0.20)"); glow.addColorStop(1, "rgba(0,0,0,0)");
g.fillStyle = glow; g.fillRect(0, 0, W, H);
const screen = pts.map(proj);
g.globalCompositeOperation = "lighter";
g.lineCap = "round"; g.lineJoin = "round";
const BUCKETS = 14;
for (let pass = 0; pass < 2; pass++) {
  for (let b = 0; b < BUCKETS; b++) {
    const hue = 185 + 130 * b / (BUCKETS - 1) + 60 * Math.sin(b * 0.7);
    g.strokeStyle = pass === 0 ? "hsla(" + hue + ",95%,62%,0.075)" : "hsla(" + hue + ",95%,66%,0.82)";
    g.lineWidth = pass === 0 ? 4.2 : 1.15;
    g.beginPath();
    for (let i = 1; i < screen.length; i++) {
      const k = Math.floor((i * BUCKETS) / screen.length);
      if (k !== b) continue;
      g.moveTo(screen[i - 1][0], screen[i - 1][1]); g.lineTo(screen[i][0], screen[i][1]);
    }
    g.stroke();
  }
}
// 末尾的亮点标记当前位置
const end = screen[screen.length - 1];
const eg = g.createRadialGradient(end[0], end[1], 0, end[0], end[1], 22);
eg.addColorStop(0, "rgba(255,255,255,0.95)"); eg.addColorStop(0.3, "rgba(120,220,255,0.6)"); eg.addColorStop(1, "rgba(0,0,0,0)");
g.fillStyle = eg; g.beginPath(); g.arc(end[0], end[1], 22, 0, 6.2832); g.fill();
g.globalCompositeOperation = "source-over";
vignette(0.5);
"""

# ---------- 3. 霓虹曼陀罗：十二重旋转对称的莲瓣、玫瑰线与同心光环 ----------
POSTER_JS["neon_mandala"] = r"""
bg("#04040c", "#080518");
const CX = W / 2, CY = H / 2;
g.globalCompositeOperation = "lighter";
g.translate(CX, CY);
const glow = g.createRadialGradient(0, 0, 10, 0, 0, 300);
glow.addColorStop(0, "rgba(90,40,160,0.30)"); glow.addColorStop(1, "rgba(0,0,0,0)");
g.fillStyle = glow; g.beginPath(); g.arc(0, 0, 300, 0, 6.2832); g.fill();
// 第一层：180 根放射细线（HSV 全光谱）
for (let i = 0; i < 180; i++) {
  const hue = (i / 180 * 360) % 360;
  g.strokeStyle = "hsla(" + hue + ",90%,62%,0.42)"; g.lineWidth = 1.1;
  g.beginPath(); g.moveTo(0, 0);
  const a = i * Math.PI * 2 / 180;
  g.lineTo(Math.cos(a) * 232, Math.sin(a) * 232); g.stroke();
}
// 第二层：12 片莲瓣（贝塞尔花瓣旋转 12 次）
for (let k = 0; k < 12; k++) {
  const hue = 170 + k * 22;
  g.save(); g.rotate(k * Math.PI / 6);
  g.strokeStyle = "hsla(" + hue + ",95%,66%,0.86)"; g.lineWidth = 1.7;
  g.beginPath(); g.moveTo(0, 0);
  g.bezierCurveTo(44, -68, 34, -150, 0, -196);
  g.bezierCurveTo(-34, -150, -44, -68, 0, 0); g.stroke();
  g.strokeStyle = "hsla(" + (hue + 40) + ",95%,72%,0.55)"; g.lineWidth = 1.1;
  g.beginPath(); g.moveTo(0, -18); g.quadraticCurveTo(20, -92, 0, -160); g.quadraticCurveTo(-20, -92, 0, -18); g.stroke();
  g.fillStyle = "hsla(" + (hue + 60) + ",100%,78%,0.9)";
  g.beginPath(); g.arc(0, -196, 2.6, 0, 6.2832); g.fill();
  g.restore();
}
// 第三层：玫瑰线 r = 150·|sin(3θ)|（六瓣）与 r = 118·|cos(4θ)|（八瓣）叠加
for (let m = 0; m < 2; m++) {
  g.beginPath();
  for (let i = 0; i <= 720; i++) {
    const th = i / 720 * Math.PI * 2;
    const r = m === 0 ? 152 * Math.pow(Math.abs(Math.sin(3 * th)), 1.3) : 116 * Math.pow(Math.abs(Math.cos(4 * th)), 1.2);
    const x = Math.cos(th + 0.26) * r, y = Math.sin(th + 0.26) * r;
    if (i) g.lineTo(x, y); else g.moveTo(x, y);
  }
  g.closePath();
  g.strokeStyle = m === 0 ? "hsla(305,100%,68%,0.72)" : "hsla(185,100%,66%,0.72)";
  g.lineWidth = m === 0 ? 1.5 : 1.3; g.stroke();
}
// 第四层：同心光环 + 内接星形 {12/5}
for (let k = 1; k <= 6; k++) {
  g.strokeStyle = "hsla(" + (190 + k * 26) + ",95%,68%," + (0.5 - k * 0.05) + ")";
  g.lineWidth = 1 + (k === 6 ? 0.8 : 0);
  g.beginPath(); g.arc(0, 0, k * 24, 0, 6.2832); g.stroke();
}
for (let k = 0; k < 12; k++) {
  const a1 = k * Math.PI / 6, a2 = (k * 5) * Math.PI / 6;
  g.strokeStyle = "hsla(" + (k * 30) + ",100%,72%,0.6)"; g.lineWidth = 1.2;
  g.beginPath(); g.moveTo(Math.cos(a1) * 140, Math.sin(a1) * 140); g.lineTo(Math.cos(a2) * 140, Math.sin(a2) * 140); g.stroke();
}
// 中心光核
const cg = g.createRadialGradient(0, 0, 0, 0, 0, 46);
cg.addColorStop(0, "rgba(255,255,255,0.95)"); cg.addColorStop(0.35, "rgba(160,120,255,0.55)"); cg.addColorStop(1, "rgba(0,0,0,0)");
g.fillStyle = cg; g.beginPath(); g.arc(0, 0, 46, 0, 6.2832); g.fill();
g.setTransform(1, 0, 0, 1, 0, 0);
g.globalCompositeOperation = "source-over";
vignette(0.55);
"""

# ---------- 4. 星空引力烟花：四束不同色系的礼花 + 重力下坠的拖尾火花 ----------
POSTER_JS["starry_fireworks"] = r"""
bg("#03030c", "#0a0a22");
// 星空
for (let i = 0; i < 240; i++) {
  const x = rnd() * W, y = rnd() * H * 0.92, r = Math.pow(rnd(), 3) * 1.7 + 0.3;
  g.fillStyle = "rgba(" + Math.round(rr(190, 255)) + "," + Math.round(rr(200, 255)) + ",255," + rr(0.25, 0.9) + ")";
  g.beginPath(); g.arc(x, y, r, 0, 6.2832); g.fill();
}
// 城市剪影
g.fillStyle = "#04040d"; g.beginPath(); g.moveTo(0, H);
const sky = [468, 452, 470, 430, 448, 462, 438, 470, 452, 474, 446, 420, 458];
for (let i = 0; i < sky.length; i++) { const x0 = i * W / (sky.length - 1); g.lineTo(x0, sky[i]); }
g.lineTo(W, H); g.closePath(); g.fill();
for (let i = 0; i < 90; i++) {
  const x = rnd() * W, y = rr(452, 596);
  if (y < 470) continue;
  g.fillStyle = rnd() > 0.5 ? "rgba(255,200,110,0.55)" : "rgba(120,190,255,0.45)";
  g.fillRect(x, y, 2.2, 3.2);
}
g.globalCompositeOperation = "lighter";
const bursts = [
  { x: 282, y: 196, R: 132, n: 190, pal: [352, 44], g: 210 },
  { x: 520, y: 136, R: 108, n: 150, pal: [190, 212], g: 170 },
  { x: 706, y: 238, R: 142, n: 200, pal: [282, 38], g: 230 },
  { x: 430, y: 318, R: 88, n: 120, pal: [152, 168], g: 190 }
];
for (const b of bursts) {
  const cg = g.createRadialGradient(b.x, b.y, 0, b.x, b.y, b.R * 1.1);
  cg.addColorStop(0, "hsla(" + b.pal[0] + ",100%,80%,0.30)"); cg.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = cg; g.beginPath(); g.arc(b.x, b.y, b.R * 1.1, 0, 6.2832); g.fill();
  for (let i = 0; i < b.n; i++) {
    const a = rnd() * Math.PI * 2;
    const sp = b.R * (0.35 + Math.pow(rnd(), 0.55) * 0.75);
    const hue = rr(b.pal[0] - 10, b.pal[1] + 10) % 360;
    const t1 = rr(0.72, 1.02), t0 = t1 - rr(0.10, 0.22);
    const px = t => [b.x + Math.cos(a) * sp * t, b.y + Math.sin(a) * sp * t + b.g * 0.5 * t * t];
    const p1 = px(t1), p0 = px(t0);
    g.strokeStyle = "hsla(" + hue + ",100%,72%,0.28)"; g.lineWidth = 3.2; g.lineCap = "round";
    g.beginPath(); g.moveTo(p0[0], p0[1]); g.lineTo(p1[0], p1[1]); g.stroke();
    g.strokeStyle = "hsla(" + hue + ",100%,80%,0.92)"; g.lineWidth = 1.25;
    g.beginPath(); g.moveTo((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2); g.lineTo(p1[0], p1[1]); g.stroke();
    if (rnd() > 0.45) { g.fillStyle = "hsla(" + hue + ",100%,88%,0.95)"; g.beginPath(); g.arc(p1[0], p1[1], rr(1.1, 2.2), 0, 6.2832); g.fill(); }
  }
}
// 两条升空的礼花弹尾迹
[[178, 470, 300, 150, 38], [822, 478, 760, 300, 285]].forEach(([x0, y0, x1, y1, hue], k) => {
  for (let i = 0; i < 46; i++) {
    const t = i / 45, x = x0 + (x1 - x0) * t - 14 * Math.sin(t * 3.1), y = y0 + (y1 - y0) * t;
    g.fillStyle = "hsla(" + hue + ",100%,76%," + (0.12 + 0.55 * t) + ")";
    g.beginPath(); g.arc(x, y, 0.8 + t * 1.4, 0, 6.2832); g.fill();
  }
});
g.globalCompositeOperation = "source-over";
vignette(0.5);
"""

# ---------- 5. 漂浮爱心：心形参数方程 + 正弦横摆 + 柔光 ----------
POSTER_JS["floating_hearts"] = r"""
bg("#060612", "#12081f");
const glow = g.createRadialGradient(W / 2, H * 0.55, 30, W / 2, H * 0.55, 520);
glow.addColorStop(0, "rgba(120,40,110,0.38)"); glow.addColorStop(1, "rgba(0,0,0,0)");
g.fillStyle = glow; g.fillRect(0, 0, W, H);
for (let i = 0; i < 130; i++) {
  g.fillStyle = "rgba(255,210,235," + rr(0.15, 0.6) + ")";
  g.beginPath(); g.arc(rnd() * W, rnd() * H, rr(0.5, 1.5), 0, 6.2832); g.fill();
}
const COLORS = ["#ff4d79", "#ff758f", "#ff8fa3", "#ffb3c1", "#ffccd5", "#e056fd"];
g.globalCompositeOperation = "lighter";
const hearts = [];
for (let i = 0; i < 34; i++) {
  const depth = rnd();                         // 0 远 → 1 近：决定大小、亮度与模糊感
  // 把画面分成 6×4 个抖动网格，每个格子最多一颗，避免爱心挤成一团
  const gx = i % 6, gy = Math.floor(i / 6) % 4;
  hearts.push({ x: 60 + gx * 165 + rr(-42, 42), y: 50 + gy * 140 + rr(-36, 36), s: 9 + depth * 26 + Math.pow(rnd(), 3) * 16,
                rot: rr(-0.35, 0.35), col: COLORS[Math.floor(rnd() * COLORS.length)], a: 0.35 + depth * 0.55,
                halo: 0.10 + depth * 0.16 });
}
hearts.sort((a, b) => a.s - b.s);
for (const h of hearts) {
  const [r, gg, b] = [parseInt(h.col.slice(1, 3), 16), parseInt(h.col.slice(3, 5), 16), parseInt(h.col.slice(5, 7), 16)];
  heartPath(h.x, h.y, h.s * 1.9, h.rot);
  g.fillStyle = "rgba(" + r + "," + gg + "," + b + "," + h.halo + ")"; g.fill();
  heartPath(h.x, h.y, h.s, h.rot);
  const gr = g.createLinearGradient(h.x, h.y - h.s, h.x, h.y + h.s);
  gr.addColorStop(0, "rgba(255,235,242," + h.a + ")"); gr.addColorStop(0.45, "rgba(" + r + "," + gg + "," + b + "," + h.a + ")");
  gr.addColorStop(1, "rgba(" + Math.round(r * 0.7) + "," + Math.round(gg * 0.45) + "," + Math.round(b * 0.6) + "," + h.a + ")");
  g.fillStyle = gr; g.fill();
  // 高光
  g.fillStyle = "rgba(255,255,255," + (0.45 * h.a) + ")";
  g.beginPath(); g.ellipse(h.x - h.s * 0.34, h.y - h.s * 0.3, h.s * 0.14, h.s * 0.09, -0.6, 0, 6.2832); g.fill();
}
g.globalCompositeOperation = "source-over";
vignette(0.55);
"""

# ---------- 6. 樱花树：递归分形枝干 + 花团 + 飘落花瓣 ----------
POSTER_JS["sakura_tree"] = r"""
bg("#151030", "#3b2148");
// 暮色月轮与远雾
let mg = g.createRadialGradient(770, 128, 8, 770, 128, 120);
mg.addColorStop(0, "rgba(255,240,230,0.95)"); mg.addColorStop(0.28, "rgba(255,214,226,0.42)"); mg.addColorStop(1, "rgba(0,0,0,0)");
g.fillStyle = mg; g.beginPath(); g.arc(770, 128, 120, 0, 6.2832); g.fill();
[[120, 520, 300, "rgba(255,150,190,0.14)"], [820, 560, 260, "rgba(170,130,255,0.14)"]].forEach(([x, y, r, col]) => {
  const gr = g.createRadialGradient(x, y, 0, x, y, r); gr.addColorStop(0, col); gr.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = gr; g.fillRect(0, 0, W, H);
});
function blossom(x, y, k) {
  const cols = ["#fff3f7", "#ffd3e0", "#ffb0c8", "#ff8fb1", "#ffe6ef"];
  for (let i = 0; i < k; i++) {
    const a = rnd() * 6.2832, d = Math.pow(rnd(), 0.7) * 20;
    g.fillStyle = cols[Math.floor(rnd() * cols.length)];
    g.globalAlpha = rr(0.55, 0.95);
    g.beginPath(); g.arc(x + Math.cos(a) * d, y + Math.sin(a) * d * 0.8, rr(1.8, 4.6), 0, 6.2832); g.fill();
  }
  g.globalAlpha = 1;
}
let bloomCount = 0;
function branch(x, y, len, ang, width, depth) {
  const x2 = x + Math.cos(ang) * len, y2 = y + Math.sin(ang) * len;
  if (depth <= 2) {
    // 枝梢：花团
    g.strokeStyle = "rgba(120,74,58,0.9)"; g.lineWidth = Math.max(1, width);
    g.beginPath(); g.moveTo(x, y); g.lineTo(x2, y2); g.stroke();
    blossom(x2, y2, 16 + Math.floor(rnd() * 14)); bloomCount++;
    return;
  }
  const t = 1 - depth / 9.0;                    // 0 树干 → 1 枝梢
  const r = Math.round(74 + 86 * t), gg = Math.round(44 + 18 * t), b = Math.round(36 + 52 * t);
  g.strokeStyle = "rgb(" + r + "," + gg + "," + b + ")";
  g.lineWidth = Math.max(0.9, width); g.lineCap = "round";
  g.beginPath(); g.moveTo(x, y); g.lineTo(x2, y2); g.stroke();
  const n = depth > 6 ? 2 : (rnd() > 0.3 ? 2 : 3);
  for (let i = 0; i < n; i++) {
    const spread = rr(0.28, 0.62) * (i === 0 ? -1 : 1) * (n === 3 && i === 2 ? 0.25 : 1);
    branch(x2, y2, len * rr(0.68, 0.8), ang + spread + rr(-0.1, 0.1), width * 0.68, depth - 1);
  }
  if (depth <= 4 && rnd() > 0.35) { blossom(x2, y2, 5); bloomCount++; }
}
branch(430, 588, 126, -Math.PI / 2 + 0.04, 19, 9);
// 落花：飘散的花瓣与花点
for (let i = 0; i < 190; i++) {
  const x = rnd() * W, y = rnd() * H;
  const pink = ["#ffd6e4", "#ffb7cf", "#ffe9f1", "#ff9fbe"][Math.floor(rnd() * 4)];
  g.save(); g.translate(x, y); g.rotate(rnd() * 3.14); g.globalAlpha = rr(0.35, 0.95);
  g.fillStyle = pink; g.beginPath(); g.ellipse(0, 0, rr(1.6, 4.4), rr(1.0, 2.6), 0, 0, 6.2832); g.fill(); g.restore();
}
// 树下的花毯与光
const ground = g.createLinearGradient(0, 520, 0, H);
ground.addColorStop(0, "rgba(255,150,190,0)"); ground.addColorStop(0.45, "rgba(255,150,190,0.20)"); ground.addColorStop(1, "rgba(90,40,90,0.55)");
g.fillStyle = ground; g.fillRect(0, 520, W, H - 520);
for (let i = 0; i < 110; i++) {
  g.fillStyle = "rgba(255," + Math.round(rr(170, 220)) + "," + Math.round(rr(200, 235)) + "," + rr(0.3, 0.8) + ")";
  g.beginPath(); g.ellipse(rr(40, W - 40), rr(560, 598), rr(1.5, 4), rr(0.8, 2), rnd() * 3, 0, 6.2832); g.fill();
}
vignette(0.5);
"""

# ---------- 7. 爱心叶片树：递归枝干 + 心形叶片 ----------
POSTER_JS["love_tree"] = r"""
bg("#1c0710", "#2c0d16");
const glow = g.createRadialGradient(W / 2, H * 0.5, 30, W / 2, H * 0.5, 480);
glow.addColorStop(0, "rgba(255,70,110,0.20)"); glow.addColorStop(1, "rgba(0,0,0,0)");
g.fillStyle = glow; g.fillRect(0, 0, W, H);
// 朦胧的光斑
for (let i = 0; i < 46; i++) {
  const x = rnd() * W, y = rnd() * H, r = rr(2, 7);
  const gr = g.createRadialGradient(x, y, 0, x, y, r * 2.4);
  gr.addColorStop(0, "rgba(255,150,180,0.32)"); gr.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = gr; g.beginPath(); g.arc(x, y, r * 2.4, 0, 6.2832); g.fill();
}
const HEART_COLS = [["#ff5470", "#c9184a"], ["#ff7b9c", "#e5386c"], ["#ff9fb8", "#ff4d79"], ["#ffd0dc", "#ff7b9c"]];
let leaves = 0;
function leaf(x, y, s, rot) {
  const pair = HEART_COLS[Math.floor(rnd() * HEART_COLS.length)];
  heartPath(x, y, s, rot);
  const gr = g.createLinearGradient(x, y - s, x, y + s);
  gr.addColorStop(0, pair[0]); gr.addColorStop(1, pair[1]);
  g.fillStyle = gr; g.fill();
  g.fillStyle = "rgba(255,240,240,0.35)";
  heartPath(x - s * 0.3, y - s * 0.28, s * 0.26, rot); g.fill();
  leaves++;
}
function grow(x, y, len, ang, width, depth) {
  const x2 = x + Math.cos(ang) * len, y2 = y + Math.sin(ang) * len;
  const t = 1 - depth / 8.0;
  g.strokeStyle = "rgb(" + Math.round(78 + 58 * t) + "," + Math.round(40 + 26 * t) + "," + Math.round(30 + 16 * t) + ")";
  g.lineCap = "round"; g.lineWidth = Math.max(1, width);
  g.beginPath(); g.moveTo(x, y); g.lineTo(x2, y2); g.stroke();
  if (depth <= 1) {
    // 枝梢：一颗或一簇爱心叶片
    const n = 2 + Math.floor(rnd() * 3);
    for (let i = 0; i < n; i++) leaf(x2 + rr(-16, 16), y2 + rr(-14, 10), rr(9, 17), rr(-0.6, 0.6));
    return;
  }
  // 中段也随机长出小爱心
  if (depth <= 4 && rnd() > 0.42) leaf(x2 + rr(-10, 10), y2 + rr(-8, 8), rr(7, 13), rr(-0.7, 0.7));
  const n = depth > 5 ? 2 : (rnd() > 0.25 ? 2 : 3);
  for (let i = 0; i < n; i++) {
    const side = i === 0 ? -1 : (i === 1 ? 1 : rr(-0.4, 0.4));
    grow(x2, y2, len * rr(0.68, 0.8), ang + side * rr(0.3, 0.62), width * 0.68, depth - 1);
  }
}
grow(480, 588, 132, -Math.PI / 2, 22, 8);
// 地面光带与飘起的小爱心
for (let i = 0; i < 12; i++) leaf(rr(90, W - 90), rr(70, 230), rr(5, 11), rr(-0.5, 0.5));
const gh = g.createLinearGradient(0, 540, 0, H);
gh.addColorStop(0, "rgba(255,90,130,0)"); gh.addColorStop(1, "rgba(255,90,130,0.22)");
g.fillStyle = gh; g.fillRect(0, 540, W, H - 540);
vignette(0.5);
"""

# ---------- 8. 四维超立方体：16 顶点在 XW / YW / ZW / XY 平面旋转后两次透视投影 ----------
POSTER_JS["tesseract_4d"] = r"""
bg("#03040d", "#080a1e");
const glow = g.createRadialGradient(W / 2, H / 2, 20, W / 2, H / 2, 420);
glow.addColorStop(0, "rgba(60,70,190,0.26)"); glow.addColorStop(1, "rgba(0,0,0,0)");
g.fillStyle = glow; g.fillRect(0, 0, W, H);
const V = [];
for (let i = 0; i < 16; i++) V.push([(i & 1) ? 1 : -1, (i & 2) ? 1 : -1, (i & 4) ? 1 : -1, (i & 8) ? 1 : -1]);
const EDGES = [];
for (let i = 0; i < 16; i++) for (let b = 0; b < 4; b++) EDGES.push([i, i | (1 << b)]);
function rot(p, i, j, a) { const c = Math.cos(a), s = Math.sin(a); const x = p[i], y = p[j]; p[i] = x * c - y * s; p[j] = x * s + y * c; }
const A1 = 0.86, A2 = 0.52, A3 = 0.34, A4 = 1.12;
function project(v) {
  const p = v.slice();
  rot(p, 0, 3, A1);     // XW
  rot(p, 1, 3, A2);     // YW
  rot(p, 2, 3, A3);     // ZW
  rot(p, 0, 2, A4 * 0.55); rot(p, 1, 2, A4 * 0.35); rot(p, 0, 1, A4 * 0.3);
  const k4 = 1 / (2.9 - p[3]);         // 四维 → 三维透视
  const x = p[0] * k4, y = p[1] * k4, z = p[2] * k4, w = p[3];
  const k3 = 3.1 / (4.2 - z);          // 三维 → 二维透视
  const sc = 330;
  return { x: W / 2 + x * k3 * sc, y: H / 2 - y * k3 * sc, w, d: z };
}
const pts = V.map(project);
g.globalCompositeOperation = "lighter"; g.lineCap = "round";
// 边：按两端点的第四维 w 平均值映射青 → 紫 → 玫红色相
const buckets = 10;
for (let pass = 0; pass < 2; pass++) {
  for (let b = 0; b < buckets; b++) {
    const hue = 186 + b * 14;
    g.strokeStyle = "hsla(" + hue + ",100%," + (pass ? 68 : 58) + "%," + (pass ? 0.86 : 0.10) + ")";
    g.lineWidth = pass ? 1.7 : 6;
    g.beginPath();
    for (const [i, j] of EDGES) {
      const wm = (pts[i].w + pts[j].w) / 2;                     // -1..1
      const bi = Math.max(0, Math.min(buckets - 1, Math.floor((wm + 1) / 2 * buckets)));
      if (bi !== b) continue;
      g.moveTo(pts[i].x, pts[i].y); g.lineTo(pts[j].x, pts[j].y);
    }
    g.stroke();
  }
}
// 顶点：第四维越近越亮越大
for (const p of pts) {
  const near = (p.w + 1) / 2;
  const hue = 186 + near * 126, r = 2 + near * 3.6;
  const gr = g.createRadialGradient(p.x, p.y, 0, p.x, p.y, r * 4.2);
  gr.addColorStop(0, "hsla(" + hue + ",100%,88%,0.95)"); gr.addColorStop(0.3, "hsla(" + hue + ",100%,66%,0.5)"); gr.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = gr; g.beginPath(); g.arc(p.x, p.y, r * 4.2, 0, 6.2832); g.fill();
  g.fillStyle = "hsla(" + hue + ",100%,92%,0.95)"; g.beginPath(); g.arc(p.x, p.y, r * 0.55, 0, 6.2832); g.fill();
}
g.globalCompositeOperation = "source-over";
vignette(0.55);
"""

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>poster</title>
<style>html,body{{margin:0;padding:0;background:#05060c;overflow:hidden}}canvas{{display:block;width:960px;height:600px}}</style>
</head><body><canvas id="c" width="960" height="600"></canvas>
<script>
(function () {{
  "use strict";
  {shared}
  {body}
}})();
</script></body></html>
"""


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # noqa: D401 - 静默日志
        pass


def serve(directory: str) -> tuple[http.server.ThreadingHTTPServer, int]:
    handler = functools.partial(QuietHandler, directory=directory)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]


def main() -> int:
    ap = argparse.ArgumentParser(description="为缺少缩略图的 Python 作品绘制原创海报图并写回 gallery.json")
    ap.add_argument("--only", default="", help="逗号分隔的作品 id")
    ap.add_argument("--force", action="store_true", help="已有 img 的作品也重新生成")
    args = ap.parse_args()

    data = json.loads(GALLERY_JSON.read_text(encoding="utf-8"))
    only = {s.strip() for s in args.only.split(",") if s.strip()}
    todo = []
    for item in data.get("python", []):
        iid = item.get("id", "")
        if iid not in POSTER_JS:
            continue
        if only and iid not in only:
            continue
        img = item.get("img")
        if not only and not args.force and img and (ROOT / img).is_file():
            continue
        todo.append(item)
    if not todo:
        print("没有需要生成海报的 Python 作品（全部已有 img）。")
        return 0

    chrome = find_chrome()
    if not chrome:
        print("✗ 找不到无头 Chromium，无法截图。可用环境变量 CHROME_BIN 指定浏览器路径。")
        return 1

    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    ok, fail = 0, 0
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        for item in todo:
            iid = item["id"]
            html = HTML_TEMPLATE.format(shared=SHARED_JS, body=POSTER_JS[iid])
            (tmp_path / f"{iid}.html").write_text(html, encoding="utf-8")
        httpd, port = serve(tmp)
        try:
            print(f"使用浏览器: {chrome}")
            print(f"输出格式: JPEG · 待处理 {len(todo)} 个作品")
            for item in todo:
                iid = item["id"]
                png = tmp_path / f"{iid}.png"
                jpg = PREVIEW_DIR / f"{iid}.jpg"
                url = f"http://127.0.0.1:{port}/{iid}.html"
                if shot(chrome, url, png, 960, 600, 900, 25) and to_jpeg(png, jpg):
                    item["img"] = f"assets/previews/{iid}.jpg"
                    ok += 1
                    print(f"  ✓ {iid:24s} → {item['img']} ({max(1, jpg.stat().st_size // 1024)} KB)")
                else:
                    fail += 1
                    print(f"  ✗ {iid:24s} 生成失败（保留原有 img 字段不变）")
        finally:
            httpd.shutdown()

    if ok:
        GALLERY_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n完成：成功 {ok} 个，失败 {fail} 个。")
    if ok:
        print("下一步：运行 `python run.py --build && python run.py --check` 同步首页与 README。")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
