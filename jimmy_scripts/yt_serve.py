#!/usr/bin/env python3
"""摘要庫私有閱讀站：在 Mac 上開一個只給自己（Tailscale 內網）看的靜態站。

為什麼需要這支：公開摘要庫在 GitHub Pages（全世界可讀），所以
**會員影片摘要不能放上去**（付費牆內容）。這支把兩邊合併成一份索引，
只在本機提供（2026-12-12 Tailscale 已移除）。

    /            合併索引（公開庫 ＋ 會員庫，會員標「🔒會員」）
    /pub/…       jimmy_scripts/yt_summaries/（＝公開庫，含四個頻道專屬頁）
    /priv/…      jimmy_scripts/.yt_private_summaries/（會員影片，不進版控）

用法
----
    python3 yt_serve.py                     # 只綁 127.0.0.1
    python3 yt_serve.py --port 8767 --any   # --any 連區網也能連（預設不開）

⚠ 綁定位址刻意**不是** 0.0.0.0：預設只綁 127.0.0.1，所以同一個咖啡廳
   Wi-Fi 的人連不到——這裡面有會員影片摘要。
⚠ 這支只讀檔、不寫檔，也不列出上面兩個目錄以外的任何路徑。
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
from datetime import datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
# 環境變數只給 E2E 測試用（jimmy_scripts/e2e/）：指向假資料，測試時不讀會員摘要
PUB = Path(os.environ.get("YT_SERVE_PUB") or BASE / "yt_summaries").resolve()
PRIV = Path(os.environ.get("YT_SERVE_PRIV") or BASE / ".yt_private_summaries").resolve()
DEFAULT_PORT = 8767      # 8765＝買進紀錄輸入、8766＝跌幅查詢，往後排


# ----------------------------------------------------------------- 索引資料
def pub_entries() -> list:
    try:
        return json.loads((PUB / "summaries.json").read_text(encoding="utf-8"))
    except Exception as e:
        print(f"⚠ 讀公開庫索引失敗（{type(e).__name__}）")
        return []


def priv_entries() -> list:
    """會員影片刻意沒有索引檔（免得被誤部署），改成每次掃目錄。"""
    out = []
    if not PRIV.is_dir():
        return out
    for f in sorted(PRIV.glob("*.html"), reverse=True):
        txt = f.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"<title>(.*?)(?:｜影片摘要)?</title>", txt, re.S)
        title = html.unescape(m.group(1).strip()) if m else f.stem
        m = re.search(r"https://www\.youtube\.com/watch\?v=([A-Za-z0-9_-]{11})", txt)
        d = f.stem.split("_")[0]
        date = f"{d[:4]}-{d[4:6]}-{d[6:8]}" if len(d) == 8 and d.isdigit() else ""
        out.append({"title": title, "file": f.name, "date": date,
                    "channel": "", "one_line": "",
                    "video_id": m.group(1) if m else "", "private": True})
    return out


def render_index() -> str:
    pub, priv = pub_entries(), priv_entries()
    for e in pub:
        e["private"] = False
    # 合併後一律日期新到舊：這是「我最近看了什麼」的介面,
    # 與公開庫按頻道分組、集數排序的用途不同。
    items = sorted(pub + priv, key=lambda e: (e.get("date", ""), e.get("title", "")),
                   reverse=True)

    def card(e):
        base = "/priv/" if e["private"] else "/pub/"
        tag = '<span class="lock">🔒會員</span>' if e["private"] else ""
        thumb = (f'https://i.ytimg.com/vi/{e["video_id"]}/hqdefault.jpg'
                 if e.get("video_id") else "")
        img = f'<img src="{thumb}" alt="" loading="lazy">' if thumb else '<div class="noimg"></div>'
        return (f'<a class="item" href="{base}{html.escape(e["file"])}">{img}'
                f'<div class="pad"><b>{html.escape(e["title"])}</b>'
                f'<p>{html.escape(e.get("one_line") or "")}</p>'
                f'<div class="meta">{tag}{html.escape(e.get("channel") or "")}　'
                f'{html.escape(e.get("date") or "")}</div></div></a>')

    return f"""<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>摘要庫（私有）</title><style>
:root{{--bg:#0f1115;--card:#171a21;--fg:#e8eaed;--dim:#9aa0a6;--accent:#8ab4f8}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--fg);
font:16px/1.6 -apple-system,"PingFang TC",sans-serif;padding:16px}}
h1{{font-size:20px;margin:4px 0 2px}}
.sub{{color:var(--dim);font-size:13px;margin-bottom:14px}}
.grid{{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(280px,1fr))}}
.item{{display:flex;gap:10px;background:var(--card);border-radius:10px;
overflow:hidden;text-decoration:none;color:inherit}}
.item img,.noimg{{width:112px;height:84px;object-fit:cover;flex:0 0 112px;background:#222}}
.pad{{padding:8px 10px 10px;min-width:0}}
.pad b{{font-size:14px;display:block;margin-bottom:3px}}
.pad p{{margin:0;color:var(--dim);font-size:12px;
display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}}
.meta{{color:var(--dim);font-size:11px;margin-top:5px}}
.lock{{color:#f6c85f;margin-right:6px}}
.nav a{{color:var(--accent);font-size:13px;margin-right:14px}}
</style></head><body>
<h1>🎬 摘要庫（私有）</h1>
<div class="sub">共 {len(items)} 部，其中會員影片 {len(priv)} 部　·
更新 {datetime.now():%Y-%m-%d %H:%M}</div>
<div class="nav"><a href="/pub/index.html">公開庫（依頻道與集數排序）→</a></div>
<div class="grid" style="margin-top:14px">{"".join(card(e) for e in items)}</div>
</body></html>"""


# -------------------------------------------------------------------- 伺服器
class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/", "/index.html"):
            body = render_index().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/healthz":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
            return
        return super().do_GET()

    def translate_path(self, path):
        """只開放 /pub/ 與 /priv/ 兩個前綴，其餘一律 404。"""
        clean = path.split("?", 1)[0].split("#", 1)[0]
        for prefix, root in (("/pub/", PUB), ("/priv/", PRIV)):
            if clean.startswith(prefix):
                rel = clean[len(prefix):]
                # ⚠ 用 resolve() 關住 ../：解析後必須仍在 root 底下
                target = (root / rel).resolve() if rel else (root / "index.html")
                try:
                    target.relative_to(root.resolve())
                except ValueError:
                    return str(root / "__forbidden__")
                return str(target)
        return str(BASE / "__forbidden__")

    def log_message(self, fmt, *args):
        pass        # 不要每個請求印一行,日誌會被縮圖洗掉


def main():
    ap = argparse.ArgumentParser(description="摘要庫私有閱讀站")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--any", action="store_true",
                    help="綁 0.0.0.0（同一區網都能連）。預設只綁 127.0.0.1")
    a = ap.parse_args()

    # 2026-12-12 起只綁 127.0.0.1（Tailscale 已移除）。
    # 要從手機看,走的是另一條路（雲端私有託管），不是這支。
    # ⚠ 刻意不預設 0.0.0.0:會員影片摘要在這裡面,咖啡廳 Wi-Fi 不該看得到。
    host = "0.0.0.0" if a.any else "127.0.0.1"
    httpd = ThreadingHTTPServer((host, a.port), Handler)

    print(f"🔒 摘要庫私有站：http://{host}:{a.port}/")
    print(f"   公開庫 {len(pub_entries())} 部、會員庫 {len(priv_entries())} 部")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()
