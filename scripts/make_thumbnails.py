#!/usr/bin/env python3
"""批量生成 Web 作品缩略图（真实截图，而非手绘占位图）。

原理
----
1. 用 Python 标准库起一个本地静态服务器（127.0.0.1 随机端口）托管仓库根目录；
2. 调用本机已有的无头 Chromium（chromium-headless-shell / chromium / google-chrome，
   或用环境变量 CHROME_BIN 指定）打开每个 `gallery.json` 里登记的 web 页面，
   以 960×600、单倍像素截图；`--virtual-time-budget` 让动画先“快进”几秒再截，
   不同作品可用 BUDGET_MS 单独设置快进时长；
3. 若本机有 ffmpeg，则把 PNG 压成 JPEG（约 40–80KB），否则保留 PNG；
4. 截图文件写入 `assets/previews/<id>.jpg|png`，并自动把 `img` 字段写回 `gallery.json`；
   之后运行 `python run.py --build` 即可同步首页与 README。

用法
----
    python scripts/make_thumbnails.py                # 只补缺失缩略图的作品
    python scripts/make_thumbnails.py --all          # 重新生成所有 web 作品缩略图
    python scripts/make_thumbnails.py --only murmuration,sandpile   # 只处理指定 id
    python scripts/make_thumbnails.py --all --no-jpeg
    python scripts/make_thumbnails.py --only slingshot --budget 1200 --url-query shot=1

参数
----
    --all / --force      忽略已有 img，重建全部 web 作品缩略图
    --only a,b,c         只处理指定 id（不管是否已有 img）
    --no-jpeg            保留 PNG，不转 JPEG
    --width / --height   截图尺寸，默认 960×600（单倍像素）
    --budget             覆盖虚拟时间预算（毫秒），默认 3500；不传时用 BUDGET_MS 里的逐页覆盖值
    --url-query          追加到页面 URL 的查询串，默认 shot=1；传空串可关闭

页面覆盖表
----------
    BUDGET_MS  逐页虚拟时间预算（如 prism_tunnel 1200、black_hole 120、the_spirit 1500）
    TIMEOUT_S  逐页最长等待秒数（如 prism_tunnel 50、black_hole 80；其余默认 25 秒）

分批说明
--------
    大多数页面 1–3 秒即可截完，可以 8–9 个一批；但 prism_tunnel 约 15–20 秒、black_hole 约 60 秒，
    这两张请单独用 --only 运行，避免整批超过 90 秒的命令时限。失败的作品不会留下半成品图片，
    也不会修改它的 img 字段，修好页面后重跑 --only <id> 即可。

无头环境说明
------------
    无头环境通常没有中文字体，界面文字会显示成方框：本地服务器在 shot=1 时注入 SHOT_HIDE_CSS
    统一隐藏 HUD/按钮/面板（dat.GUI 也在内），新作品则自带 body.clean 隐藏逻辑。
    WebGL 页面需要软件渲染（ANGLE + SwiftShader，且不能加 --disable-gpu），脚本已默认启用。
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GALLERY_JSON = ROOT / "gallery.json"
PREVIEW_DIR = ROOT / "assets" / "previews"

CHROME_CANDIDATES = (
    "chromium-headless-shell", "chromium", "chromium-browser",
    "google-chrome", "google-chrome-stable", "chrome", "chrome-headless-shell",
)

# 每个作品截图前“快进”的虚拟毫秒数。
# 带 ?shot=1 的作品在加载时会同步预演一段再画第一帧，因此只需较短的预算；
# 其余依赖 rAF 实时推进的旧作品给稍长一点的预算，让画面多走几帧。
DEFAULT_BUDGET = 3500
# 个别页面按需覆盖虚拟时间预算：
# - prism_tunnel 单帧绘制很重，3500ms 虚拟时间在 25 秒内跑不完，1200ms 足够出完整画面
BUDGET_MS = {
    "prism_tunnel": 1200,
    # black_hole 是逐像素光线步进的 WebGL 片元着色器，软件渲染一帧要好几秒：
    # 只快进 120ms（约 7 帧）即可得到完整画面，预算再大只会拖慢截图
    "black_hole": 120,
    # the_spirit 没有鼠标交互时粒子会聚成一团再随 dieSpeed 消散：
    # 1500ms 时是“粒子云刚被甩开”的最佳瞬间，3500ms 之后只剩一个球
    "the_spirit": 1500,
    # 第 6 轮四件着色器新作：shot=1 时加载完就同步画好静帧（不依赖 rAF 快进），
    # 预算给短一些即可；sdf_raymarch 单帧 88 步光线步进较重，软件渲染约 10 秒
    "sdf_raymarch": 400,
    "terrain_contours": 600,
    "plasma_lamp": 600,
    "polar_kaleidoscope": 600,
}

# 无 ffmpeg 可解码像素时的兜底阈值：小于该字节数的截图视为空白/失败
MIN_PNG_BYTES = 9000

# 单个页面截图的最长等待秒数（软件渲染 WebGL 页面可能很慢）
SHOT_TIMEOUT_S = 25
# 个别重绘很慢的页面单独放宽等待时间（prism_tunnel 单帧光栅化约 15–20 秒）
TIMEOUT_S = {
    "prism_tunnel": 50,
    "black_hole": 80,
    "sdf_raymarch": 60,
}


def find_chrome() -> str | None:
    env = os.environ.get("CHROME_BIN")
    if env and Path(env).exists():
        return env
    for name in CHROME_CANDIDATES:
        p = shutil.which(name)
        if p:
            return p
    return None


# 截图模式下注入到页面 <head> 的样式：隐藏各类 HUD / 标题 / 按钮 / 提示条。
# 原因：无头环境通常没有中文字体，界面文字会变成一排方框（□□□），非常影响缩略图观感；
# 而且缩略图的主角是作品画面本身。新作品自带 ?shot=1 处理（加 body.clean），
# 旧作品不改源码，由本地服务器在 shot=1 时统一注入这段样式。
SHOT_HIDE_CSS = (
    "<style id='__shot_hide__'>"
    "header,.hud,.hint,.badge,.footer,.instruction,.logo,.mobile,.panel,.controls,.ui,#hud,#ui,nav,aside,"
    ".dg,.dg.main,.dg.ac,#gui"  # dat.GUI 参数面板（webgl_fluid / the_spirit）也属于界面
    "{display:none!important}"
    "</style>"
)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # noqa: D401 - 静默日志
        pass

    def do_GET(self):
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path.endswith(".html") and "shot=1" in parsed.query.split("&"):
            p = Path(self.translate_path(parsed.path))
            if p.is_file():
                html = p.read_text(encoding="utf-8", errors="replace")
                if "</head>" in html:
                    html = html.replace("</head>", SHOT_HIDE_CSS + "\n</head>", 1)
                else:
                    html = SHOT_HIDE_CSS + html
                body = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
        return super().do_GET()


def start_server() -> tuple[http.server.ThreadingHTTPServer, int]:
    handler = functools.partial(QuietHandler, directory=str(ROOT))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]


def image_ok(png: Path) -> bool:
    """判断截图是否“有内容”：纯色 / 近空白页判为失败。

    注意不能只看 PNG 文件大小——像素画风的页面（朗顿蚂蚁、沙堆）颜色种类少、压缩率极高，
    几百 KB 的画面 PNG 可能只有 4–5 KB。这里优先用 ffmpeg 把 PNG 解成原始像素，
    抽样统计亮度标准差与颜色种类；没有 ffmpeg 时退回文件大小阈值。
    """
    if not png.is_file():
        return False
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        try:
            res = subprocess.run(
                [ffmpeg, "-v", "error", "-i", str(png), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            res = None
        if res is not None and res.returncode == 0 and len(res.stdout) >= 3:
            data = res.stdout
            n = len(data) // 3
            step = max(1, n // 60000)
            s = s2 = 0.0
            cnt = 0
            seen = set()
            for i in range(0, n, step):
                r, g, b = data[i * 3], data[i * 3 + 1], data[i * 3 + 2]
                y = 0.299 * r + 0.587 * g + 0.114 * b
                s += y
                s2 += y * y
                cnt += 1
                if len(seen) < 64:
                    seen.add((r >> 3, g >> 3, b >> 3))
            if cnt:
                mean = s / cnt
                sd = max(0.0, s2 / cnt - mean * mean) ** 0.5
                return sd >= 4.0 and len(seen) >= 4
    return png.stat().st_size >= MIN_PNG_BYTES


def shot(chrome: str, url: str, out_png: Path, width: int, height: int, budget: int,
         timeout_s: float | None = None) -> bool:
    cmd = [
        chrome, "--headless", "--no-sandbox", "--hide-scrollbars",
        "--force-device-scale-factor=1", f"--window-size={width},{height}",
        # 软件渲染 WebGL：不加 --disable-gpu，用 ANGLE + SwiftShader 光栅化，
        # 否则 WebGL 上下文创建失败，Three.js / 流体页面只能截到一片空白
        "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
        "--ignore-gpu-blocklist", "--enable-webgl",
        f"--virtual-time-budget={budget}", f"--screenshot={out_png}", url,
    ]
    try:
        # 单页超时不宜过长：WebGL 页面在软件渲染下可能迟迟不出帧，超时即判失败并继续下一个
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=timeout_s or SHOT_TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return image_ok(out_png)


def to_jpeg(png: Path, jpg: Path) -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    res = subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-i", str(png), "-q:v", "3", str(jpg)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
    )
    return res.returncode == 0 and jpg.is_file()


def main() -> int:
    ap = argparse.ArgumentParser(description="用无头 Chromium 为 gallery.json 中的 web 作品批量生成缩略图")
    ap.add_argument("--all", action="store_true", help="重新生成全部 web 作品缩略图（含已有图）")
    ap.add_argument("--force", action="store_true", help="同 --all")
    ap.add_argument("--only", default="", help="逗号分隔的作品 id，只处理这些")
    ap.add_argument("--no-jpeg", action="store_true", help="保留 PNG，不转 JPEG")
    ap.add_argument("--width", type=int, default=960)
    ap.add_argument("--height", type=int, default=600)
    ap.add_argument("--budget", type=int, default=0, help="覆盖虚拟时间预算（毫秒），默认 3500")
    ap.add_argument("--url-query", default="shot=1", help="追加到作品 URL 的查询串（默认 shot=1；传空字符串可关闭）")
    args = ap.parse_args()

    chrome = find_chrome()
    if not chrome:
        print("✗ 未找到无头浏览器（chromium / google-chrome）。可安装 chromium 或设置 CHROME_BIN 后重试。")
        return 1

    data = json.loads(GALLERY_JSON.read_text(encoding="utf-8"))
    web_items = data.get("web", [])
    only = {s.strip() for s in args.only.split(",") if s.strip()}
    redo_all = args.all or args.force

    targets = []
    for item in web_items:
        if only:
            if item.get("id") in only:
                targets.append(item)
        elif redo_all or not item.get("img"):
            targets.append(item)
    if not targets:
        print("没有需要生成缩略图的 web 作品（全部已有 img；用 --all 可强制重建）。")
        return 0

    use_jpeg = (not args.no_jpeg) and shutil.which("ffmpeg") is not None
    print(f"使用浏览器: {chrome}\n输出格式: {'JPEG' if use_jpeg else 'PNG'} · 待处理 {len(targets)} 个作品")
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    httpd, port = start_server()

    ok, failed = 0, []
    try:
        with tempfile.TemporaryDirectory() as td:
            for item in targets:
                iid = item["id"]
                # 默认附带 shot=1：新作品据此隐藏界面（无头环境缺中文字体）并同步预演到成型状态
                url = f"http://127.0.0.1:{port}/{item['url'].lstrip('/')}"
                if args.url_query:
                    url += ("&" if "?" in url else "?") + args.url_query
                budget = args.budget or BUDGET_MS.get(iid, DEFAULT_BUDGET)
                tmp_png = Path(td) / f"{iid}.png"
                if not shot(chrome, url, tmp_png, args.width, args.height, budget, TIMEOUT_S.get(iid)):
                    failed.append((iid, "截图失败或画面几乎为空白"))
                    continue
                ext = ".jpg" if use_jpeg else ".png"
                out = PREVIEW_DIR / f"{iid}{ext}"
                if use_jpeg and to_jpeg(tmp_png, out):
                    pass
                else:
                    shutil.copyfile(tmp_png, out)
                    ext = ".png"
                    out = PREVIEW_DIR / f"{iid}.png"
                rel = f"assets/previews/{out.name}"
                old = item.get("img")
                item["img"] = rel
                # 换了扩展名时清理旧文件，避免留下孤儿预览图
                if old and old != rel:
                    old_path = ROOT / old
                    still_used = any(i.get("img") == old for i in web_items + data.get("python", []))
                    if old_path.is_file() and not still_used:
                        old_path.unlink()
                ok += 1
                print(f"  ✓ {iid:<22} → {rel} ({out.stat().st_size // 1024} KB)")
    finally:
        httpd.shutdown()

    GALLERY_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n完成：成功 {ok} 个，失败 {len(failed)} 个。")
    for iid, reason in failed:
        print(f"  ✗ {iid}: {reason}")
    print("下一步：运行 `python run.py --build && python run.py --check` 同步首页与 README。")
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
