#!/usr/bin/env python3
"""「推書」：把內容轉成適合 7 吋電子紙的 PDF，經 Wi-Fi ADB 推到 BOOX 閱讀器。

來源（v1）：
  yt    YouTube 摘要庫（yt_summaries/summaries.json 列出的每一部）→ 淺色、7 吋版面 PDF，
        依頻道分資料夾：Books/YouTube摘要/<頻道>/<日期 標題>.pdf
  push  任意檔案（pdf/epub/…）原樣推送

指令：
  python3 boox_push.py yt [--limit N] [--dry-run]   # 只推「沒推過或內容有變」的
  python3 boox_push.py push 檔案… [--dir 子資料夾]
  python3 boox_push.py status                        # 列出待推數量（不連線）

設計：
- 增量：以「推送時的 PDF md5」記在 .boox_push_state.json，內容沒變就不重推。
- 驗證：推完以閱讀器上的 md5sum 對本機 md5（兩邊獨立計算），不符就不登記、下次重推。
- 閱讀器不在線（休眠／重開機後 5555 沒開）：印原因、exit 3，**不登記**，下次自動補推。
- 產生的 PDF 快取在 .boox_push_cache/（不進版控）。
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import boox

HERE = Path(__file__).resolve().parent
YT_DIR = HERE / "yt_summaries"
CACHE = HERE / ".boox_push_cache"
STATE_FILE = HERE / ".boox_push_state.json"
REMOTE_ROOT = "/sdcard/Books"
YT_REMOTE = "YouTube摘要"

# 摘要頁原為深色主題；電子紙改淺色、高對比，並縮小留白
EINK_CSS = """
:root { --bg:#fff; --card:#fff; --card2:#f2f2f2; --fg:#000; --muted:#444;
        --accent:#000; --accent2:#000; --line:#999; }
body { padding:0 !important; font-size:15px; }
.card { border-radius:6px !important; padding:10px 12px !important; margin-bottom:10px !important;
 }
.chapter, .quote, li { break-inside:avoid; }
.thumb { display:none !important; }
a { text-decoration:underline; }
"""
PAGE = {"width": "105mm", "height": "140mm"}   # 1264×1680 螢幕的 3:4 比例
MARGIN = {"top": "5mm", "bottom": "5mm", "left": "4mm", "right": "4mm"}


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_state():
    return json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}


def save_state(st):
    STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=1) + "\n")


def safe_name(s, limit=70):
    s = re.sub(r'[\\/:*?"<>|\n\r\t]', " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit].rstrip()


# ---------- 連線 ----------

def connect():
    """回傳 adb 目標 'IP:5555'，連不上則 exit 3（不登記，下次補推）。"""
    cfg = boox.load_cfg()
    ip = boox.find(cfg, verbose=False)
    if not ip:
        print("✗ 閱讀器不在線（休眠或沒連 Wi-Fi）：請喚醒螢幕後再跑一次；這輪什麼都沒推、也沒登記。")
        sys.exit(3)
    target = boox.adb_target(ip)
    if not target:
        print(f"✗ 閱讀器在線（{ip}）但 ADB 5555 沒開——多半是重開機過。"
              "請插 USB 線後執行：adb -s <USB序號> tcpip 5555")
        sys.exit(3)
    boox.adb("connect", target)
    return target


def remote_md5(target, rpath):
    r = boox.adb("-s", target, "shell", f"md5sum '{rpath}'")
    m = re.match(r"([0-9a-f]{32})", r.stdout.strip())
    return m.group(1) if m else None


def push_one(target, local, subdir):
    """推一個檔，驗 md5，回傳 (成功?, 遠端路徑)。"""
    rdir = f"{REMOTE_ROOT}/{subdir}" if subdir else REMOTE_ROOT
    rpath = f"{rdir}/{Path(local).name}"
    boox.adb("-s", target, "shell", f"mkdir -p '{rdir}'")
    r = boox.adb("-s", target, "push", str(local), rpath, timeout=300)
    if r.returncode != 0:
        print(f"  ✗ 推送失敗：{(r.stderr or r.stdout).strip()}")
        return False, rpath
    lm, rm = md5(local), remote_md5(target, rpath)
    if lm != rm:
        print(f"  ✗ md5 不符（本機 {lm}／閱讀器 {rm}），不登記")
        return False, rpath
    # 通知媒體庫，讓書庫看得到（失敗不影響檔案本身）
    boox.adb("-s", target, "shell", "am", "broadcast", "-a",
             "android.intent.action.MEDIA_SCANNER_SCAN_FILE", "-d", f"file://{rpath}")
    return True, rpath


# ---------- YouTube 摘要 ----------

def yt_items(fetch=True):
    items = json.loads((YT_DIR / "summaries.json").read_text(encoding="utf-8"))
    for i, it in enumerate(items):
        it["_seq"] = i          # 摘要庫登記順序：同一天多部時，後登記的視為較新
    items = [it for it in items if (YT_DIR / it["file"]).exists()]
    load_upload_dates(items, fetch=fetch)
    items.sort(key=lambda it: (yt_date(it), it["_seq"]), reverse=True)
    return items


UPLOAD_DATES = CACHE / "yt_upload_dates.json"


def load_upload_dates(items, fetch=True):
    """影片上架日（yt-dlp 取得、快取）；抓不到的不快取，下次再試，期間退回摘要日。"""
    cache = json.loads(UPLOAD_DATES.read_text()) if UPLOAD_DATES.exists() else {}
    missing = [it["video_id"] for it in items if it["video_id"] not in cache]
    if fetch and missing:
        print(f"查影片上架日：{len(missing)} 部")

        def one(vid):
            try:
                r = subprocess.run(["yt-dlp", "--skip-download", "--no-warnings", "--print", "%(upload_date)s",
                                    f"https://www.youtube.com/watch?v={vid}"],
                                   capture_output=True, text=True, timeout=90)
                d = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
                return vid, (f"{d[:4]}-{d[4:6]}-{d[6:8]}" if re.fullmatch(r"\d{8}", d) else None)
            except Exception:  # noqa: BLE001
                return vid, None

        with ThreadPoolExecutor(3) as ex:
            for vid, d in ex.map(one, missing):
                if d:
                    cache[vid] = d
        CACHE.mkdir(parents=True, exist_ok=True)
        UPLOAD_DATES.write_text(json.dumps(cache, indent=1) + "\n")
        n_fail = sum(1 for v in missing if v not in cache)
        if n_fail:
            print(f"  ⚠ {n_fail} 部抓不到上架日，暫用摘要日（下次再試）")
    for it in items:
        it["_upload"] = cache.get(it["video_id"])


def yt_date(it):
    """檔名與排序用的日期＝影片上架日；抓不到才退回摘要日。"""
    return it.get("_upload") or it.get("date") or ""


def yt_channel(it):
    """頻道名當資料夾名（閱讀器上 YouTube摘要/<頻道>/）。"""
    return safe_name(it.get("channel") or "未分類", 40)


def yt_pdf_name(it):
    # 頻道已是資料夾，檔名只留「日期 標題」
    return safe_name(f"{yt_date(it)} {it.get('title','')}") + ".pdf"


def yt_key(it):
    return f"yt/{yt_channel(it)}/{yt_pdf_name(it)}"


def yt_cache(it):
    return CACHE / "yt" / yt_channel(it) / yt_pdf_name(it)


def yt_mtime(it):
    """閱讀器上的檔案修改時間＝影片上架日（同日依登記順序錯開 1 分鐘），讓「依日期排序」＝依上架日。"""
    seq = it.get("_seq", 0) % 900
    return f"{yt_date(it) or '2026-01-01'} {8 + seq // 60:02d}:{seq % 60:02d}:00"


def set_mtimes(target, items):
    """一次 shell 把全部檔案的修改時間設好（冪等；adb push 會帶本機轉檔時間，故推完要重設）。"""
    cmds = []
    for it in items:
        rpath = f"{REMOTE_ROOT}/{YT_REMOTE}/{yt_channel(it)}/{yt_pdf_name(it)}".replace("'", "'\\''")
        cmds.append(f"[ -f '{rpath}' ] && touch -m -d '{yt_mtime(it)}' '{rpath}'")
    for i in range(0, len(cmds), 40):          # 分批，避免指令列過長
        boox.adb("-s", target, "shell", "; ".join(cmds[i:i + 40]) + "; true", timeout=60)


def prune_stale(target, items, st):
    """檔名規則改變（或標題被改）後，舊名的檔案會留在閱讀器上。
    只刪「狀態檔記載為本工具推過、且現在已無對應摘要」的路徑，從不碰其他檔案。"""
    live = {yt_key(it) for it in items}
    stale = [k for k in st if k.startswith("yt/") and k not in live]
    for k in stale:
        rpath = f"{REMOTE_ROOT}/{YT_REMOTE}/{k[3:]}"
        r = boox.adb("-s", target, "shell", f"rm -f '{rpath}'")
        if r.returncode == 0:
            st.pop(k)
            old = CACHE / "yt" / k[3:]
            if old.is_file():
                old.unlink()
    if stale:
        save_state(st)
        print(f"清除舊檔名：{len(stale)} 份")


def render_pdfs(items):
    """HTML → 7 吋淺色 PDF；HTML 沒比 PDF 新就沿用快取。回傳 [(item, pdf_path)]。"""
    from playwright.sync_api import sync_playwright
    todo, result = [], []
    for it in items:
        src, pdf = YT_DIR / it["file"], yt_cache(it)
        pdf.parent.mkdir(parents=True, exist_ok=True)
        result.append((it, pdf))
        if not pdf.exists() or pdf.stat().st_mtime < src.stat().st_mtime:
            todo.append((src, pdf))
    if todo:
        print(f"轉 PDF：{len(todo)} 份")
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(channel="chrome")
            except Exception:
                browser = p.chromium.launch()
            page = browser.new_page()
            for src, pdf in todo:
                page.goto(src.as_uri(), wait_until="load")
                page.add_style_tag(content=EINK_CSS)
                page.evaluate("document.fonts.ready")
                page.emulate_media(media="print", color_scheme="light")
                page.pdf(path=str(pdf), print_background=True, margin=MARGIN, **PAGE)
            browser.close()
    return result


def cmd_yt(args):
    all_items = yt_items()
    items = all_items[: args.limit] if args.limit else all_items
    pairs = render_pdfs(items)
    st = load_state()
    pending = [(it, pdf) for it, pdf in pairs if st.get(yt_key(it)) != md5(pdf)]
    print(f"摘要 {len(pairs)} 部，待推 {len(pending)} 部")
    if args.dry_run:
        for it, pdf in pending[:20]:
            print(f"  · {pdf.name}")
        return 0
    if not pending and not args.retime:
        return 0
    target = connect()
    ok = 0
    for it, pdf in pending:
        good, _ = push_one(target, pdf, f"{YT_REMOTE}/{yt_channel(it)}")
        if good:
            st[yt_key(it)] = md5(pdf)
            save_state(st)          # 逐筆登記：中途斷線也不會重推已成功的
            ok += 1
            print(f"  ✓ {yt_channel(it)}/{pdf.name}")
    # 清舊檔一律以「全部摘要」比對（--limit 只限制推送範圍），且只在這輪全數成功時才清
    if ok == len(pending):
        prune_stale(target, all_items, st)
    set_mtimes(target, all_items)
    print(f"完成：成功 {ok}／{len(pending)}，閱讀器路徑 {REMOTE_ROOT}/{YT_REMOTE}/")
    return 0 if ok == len(pending) else 1


def cmd_push(args):
    files = [Path(f) for f in args.files]
    missing = [str(f) for f in files if not f.is_file()]
    if missing:
        sys.exit(f"找不到檔案：{missing}")
    target = connect()
    fails = 0
    for f in files:
        good, rpath = push_one(target, f, args.dir)
        print(f"  {'✓' if good else '✗'} {f.name} → {rpath}")
        fails += not good
    return 1 if fails else 0


def cmd_status(_args):
    st = load_state()
    items = yt_items(fetch=False)
    n_pending = sum(1 for it in items
                    if not yt_cache(it).exists() or st.get(yt_key(it)) != md5(yt_cache(it)))
    print(f"YouTube 摘要：{len(items)} 部，已推 {len(items) - n_pending}，待推 {n_pending}")
    return 0


def push_yt_best_effort():
    """給 yt_summary／yt_auto_summary 收尾時呼叫：推不成功只印一行，絕不拋例外。

    閱讀器不在線（exit 3）是常態，待推的會留在狀態檔裡，下次任何一次推書都會補上。
    """
    try:
        r = subprocess.run([sys.executable, str(HERE / "boox_push.py"), "yt"],
                           capture_output=True, text=True, timeout=900)
    except Exception as e:  # noqa: BLE001 — 推書失敗不可拖垮摘要流程
        print(f"📚 推書略過：{e}")
        return
    last = (r.stdout.strip().splitlines() or [""])[-1]
    if r.returncode == 3:
        print("📚 閱讀器不在線，摘要 PDF 留待下次推書時補上")
    elif r.returncode == 0:
        print(f"📚 {last}")
    else:
        print(f"⚠️ 推書有失敗：{last} {r.stderr.strip()[:200]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("yt"); p.add_argument("--limit", type=int); p.add_argument("--dry-run", action="store_true")
    p.add_argument("--retime", action="store_true", help="沒有待推也重設閱讀器上的檔案時間")
    p = sub.add_parser("push"); p.add_argument("files", nargs="+"); p.add_argument("--dir", default="推送")
    sub.add_parser("status")
    args = ap.parse_args()
    return {"yt": cmd_yt, "push": cmd_push, "status": cmd_status}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
