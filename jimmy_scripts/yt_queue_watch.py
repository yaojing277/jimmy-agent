#!/usr/bin/env python3
"""手機丟網址 → 自動產出 YouTube 摘要：佇列與取件程式。

為什麼要佇列：摘要**必須在本機跑**（claude CLI 走訂閱登入，雲端 Actions 沒有
那組憑證），但手機只能寫 Google Sheet。所以手機 append 一列，本機定時取件。

    手機（捷徑／Siri）→「股價試算／摘要佇列」→ 本機取件 → yt_summary.py
      → 部署摘要庫 → 寫 Wealth OS「00_摘要紀錄」→ LINE 回報

指令
----
    python3 yt_queue_watch.py init                 # 一次性：建立佇列分頁
    python3 yt_queue_watch.py add <網址>           # 手動排入（等同手機那一步）
    python3 yt_queue_watch.py run [--limit 3]      # 取件並處理（Hammerspoon 定時呼叫這個）
    python3 yt_queue_watch.py show

狀態機（C 欄）
--------------
    空白／待處理 → 處理中 → 完成｜失敗
                        └→ 退回「待處理」（用量用罄或字幕端點被擋）

⚠ 三類外部錯誤要分開處理，混用都會壞（整頻道批次踩過）：
   ① per-video 可重試 → 標失敗，下次人工決定
   ② 全域封鎖（字幕端點 IpBlocked）→ **退回待處理**，整輪收工，晚點自動再試
   ③ claude 用量用罄（固定時刻才重置）→ **退回待處理**，整輪收工，重試與冷卻都沒用
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import traceback
from datetime import datetime
from pathlib import Path

# ⚠ Sheets 服務一律從 update_stock_price import（走 SA、永不過期）。
#   從 sheets_writer import 會偷偷變成 OAuth，約 7 天就過期。
from update_stock_price import SPREADSHEET_ID, get_service, get_sheet_props

# Sheets 的暫時性錯誤要重試,否則一次抖動就讓整輪取件崩掉。
# 2026-12-19 實測:讀佇列收到 HttpError 503(The service is currently unavailable),
# 整個 run 當場 traceback——當下佇列是空的所以沒有損失,但有待處理項目時撞上就整輪跳過,
# 而 Hammerspoon 看守只會記一行日誌,不會有人發現(靜默失效)。
# ⚠ 用 googleapiclient 內建的 num_retries,不自己寫退避迴圈:它已處理 5xx、429、
#   403-rateLimit(但**不**重試 403 權限不足)與連線層中斷,並做隨機化指數退避。
# ⚠ 這裡刻意**每一個** execute() 都帶:只補讀取那一個,寫回狀態時撞 503 一樣會讓
#   「處理中」卡死在分頁上(摘要其實做完了),那種不一致比直接失敗更難查。
SHEETS_RETRIES = 5

QUEUE_TAB = "摘要佇列"
HEADERS = ["加入時間", "影片網址", "狀態", "處理時間", "備註"]
RANGE = f"{QUEUE_TAB}!A:E"
PENDING = ("", "待處理")
BASE_DIR = Path(__file__).resolve().parent
PAGES_BASE = "https://yaojing277.github.io/yt-summaries/"


# ------------------------------------------------------------------ 佇列存取
def _read(service) -> list:
    """回傳 [(列號, [A..E])]，不含表頭。"""
    res = service.spreadsheets().values().get(
        spreadsheetId=SPREADSHEET_ID, range=RANGE,
        valueRenderOption="FORMATTED_VALUE").execute(num_retries=SHEETS_RETRIES)
    rows = res.get("values", [])
    out = []
    for i, r in enumerate(rows[1:], start=2):
        r = (r + [""] * 5)[:5]
        out.append((i, r))
    return out


def _set(service, row: int, status: str, note: str = None):
    """更新 C（狀態）、D（處理時間），note 不是 None 時連 E 一起寫。"""
    vals = [status, datetime.now().strftime("%Y-%m-%d %H:%M")]
    rng = f"{QUEUE_TAB}!C{row}:D{row}"
    if note is not None:
        vals.append(note)
        rng = f"{QUEUE_TAB}!C{row}:E{row}"
    service.spreadsheets().values().update(
        spreadsheetId=SPREADSHEET_ID, range=rng,
        valueInputOption="USER_ENTERED",
        body={"values": [vals]}).execute(num_retries=SHEETS_RETRIES)


def init_tab(service):
    props = get_sheet_props(service)
    if QUEUE_TAB in props:
        print(f"分頁「{QUEUE_TAB}」已存在，不動。")
        return
    service.spreadsheets().batchUpdate(
        spreadsheetId=SPREADSHEET_ID,
        body={"requests": [{"addSheet": {"properties": {
            "title": QUEUE_TAB, "index": 0,
            "gridProperties": {"frozenRowCount": 1},
        }}}]}).execute(num_retries=SHEETS_RETRIES)
    service.spreadsheets().values().update(
        spreadsheetId=SPREADSHEET_ID, range=f"{QUEUE_TAB}!A1:E1",
        valueInputOption="RAW",
        body={"values": [HEADERS]}).execute(num_retries=SHEETS_RETRIES)
    print(f"✅ 已建立分頁「{QUEUE_TAB}」（手機捷徑只要 append 一列 A:B）")


def add(service, url: str, when: str = None):
    service.spreadsheets().values().append(
        spreadsheetId=SPREADSHEET_ID, range=RANGE,
        valueInputOption="USER_ENTERED", insertDataOption="INSERT_ROWS",
        body={"values": [[when or datetime.now().strftime("%Y-%m-%d %H:%M"),
                          url, "待處理", "", ""]]}
    ).execute(num_retries=SHEETS_RETRIES)
    print(f"✅ 已排入佇列：{url}")


# -------------------------------------------------------------------- 處理
def _deploy():
    r = subprocess.run(["bash", str(BASE_DIR / "deploy_yt_summaries.sh")],
                       capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise RuntimeError(f"部署失敗（rc={r.returncode}）：{r.stderr.strip()[-200:]}")


def _needs_login(exc) -> bool:
    """claude CLI 不能用（未登入／OAuth 過期／根本找不到）？

    ⚠ 這與「用量用罄」同屬第③類（固定事件才恢復），**不是** per-video 可重試:
      要等 Jimmy 本人在終端機跑一次 /login。標成「失敗」會讓這筆被當成已處理,
      登入後不會自動補跑——2026-12-12 實測第一次跑就踩到。
    """
    m = str(exc)
    return ("未登入或登入已過期" in m or "OAuth session expired" in m
            or "Not logged in" in m
            # 環境問題（PATH 沒有 claude）也是「重試無用、要人處理」:
            # 標成失敗會把這筆當成已處理,修好環境後不會自動補跑。
            or "找不到 claude CLI" in m)


def _line(*msgs):
    """推 LINE；沒金鑰或推失敗都只印一行，不讓整輪失敗。"""
    try:
        from line_push import push
        push(*msgs)
    except Exception as e:
        print(f"⚠ LINE 未推播（{type(e).__name__}：{e}）")


def run(service, limit: int, dry_run: bool) -> int:
    """處理待辦。回傳處理成功的筆數。"""
    import yt_summary as Y
    from yt_channel_summary import quota_exhausted

    todo = [(n, r) for n, r in _read(service) if r[2].strip() in PENDING and r[1].strip()]
    if not todo:
        print("佇列沒有待處理項目。")
        return 0
    print(f"📋 待處理 {len(todo)} 筆，本輪最多做 {limit} 筆")

    log_rows, ok = [], 0
    for n, r in todo[:limit]:
        url = r[1].strip()
        src = "手機捷徑" if r[0].strip() else "手動"
        print(f"\n── 列{n}：{url}")
        if dry_run:
            print("   （dry-run，不處理）")
            continue

        _set(service, n, "處理中")
        try:
            out_file = Y.summarize_video(url)
        except Exception as e:
            exhausted, reset = quota_exhausted(e)
            blocked = isinstance(e, Y.TranscriptBlocked)
            login = _needs_login(e)
            if exhausted or blocked or login:
                # 第②③類：退回待處理，整輪收工（重試與冷卻都沒用／要等解封或登入）
                if login:
                    why = ("claude CLI 不可用：" + str(e).splitlines()[0][:120])
                elif exhausted:
                    why = f"claude 用量用罄（重置 {reset}）"
                else:
                    why = "字幕端點被擋"
                _set(service, n, "待處理", f"{why}，稍後自動重試")
                print(f"   ⏸ {why} → 退回待處理，本輪收工")
                if login:
                    # 這一類非人工處理不會好,主動通知(其餘兩類會自己恢復,不吵)
                    _line(f"⚠ 摘要佇列暫停：{why}\n佇列還有 {len(todo)} 筆等著")
                break
            msg = f"{type(e).__name__}：{e}"[:300]
            _set(service, n, "失敗", msg)
            log_rows.append([datetime.now().strftime("%Y-%m-%d %H:%M"), src, url,
                             "", "", "失敗", "", "", msg])
            print(f"   ❌ {msg}")
            traceback.print_exc()
            continue

        # 成功：部署、記錄、通知
        page = PAGES_BASE + Path(out_file).name
        meta = _entry(Path(out_file).name)
        try:
            _deploy()
            deployed = True
        except Exception as e:
            deployed = False
            print(f"   ⚠ {e}")
        _set(service, n, "完成", meta["title"][:200])
        log_rows.append([datetime.now().strftime("%Y-%m-%d %H:%M"), src, url,
                         meta["title"], meta["channel"], "完成",
                         meta["source"], page if deployed else Path(out_file).name,
                         "" if deployed else "摘要已產出，但部署失敗"])
        _line(f"✅ 摘要完成\n{meta['title']}\n{meta['channel']}\n\n"
              f"{meta['one_line']}\n\n{page if deployed else '（本機，部署失敗）'}")
        ok += 1
        print(f"   ✅ {page}")

    if log_rows:
        # 一輪只開一次 xlsm（下載＋上傳約 270 KB，逐筆開太浪費）
        import yt_summary_log as L
        L.write_rows(log_rows, create_ok=True)
    return ok


def _entry(filename: str) -> dict:
    """從摘要庫索引取這部的標題／頻道／一句話／字幕來源。"""
    import json
    out = {"title": filename, "channel": "", "one_line": "", "source": ""}
    try:
        idx = json.loads((BASE_DIR / "yt_summaries" / "summaries.json")
                         .read_text(encoding="utf-8"))
        for e in idx:
            if e.get("file") == filename:
                out.update(title=e.get("title", filename),
                           channel=e.get("channel", ""),
                           one_line=e.get("one_line", ""))
                break
    except Exception as e:
        print(f"⚠ 讀摘要庫索引失敗（{type(e).__name__}）")
    return out


# -------------------------------------------------------------------- CLI
def main():
    ap = argparse.ArgumentParser(description="YouTube 摘要佇列（手機丟網址用）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="建立佇列分頁")
    p = sub.add_parser("add", help="手動排入一個網址")
    p.add_argument("url")
    p = sub.add_parser("run", help="取件並處理")
    p.add_argument("--limit", type=int, default=3,
                   help="本輪最多處理幾筆（預設 3；claude 用量每個重置週期約 12~13 部）")
    p.add_argument("--dry-run", action="store_true")
    sub.add_parser("show", help="印出佇列")
    a = ap.parse_args()

    service = get_service()
    if a.cmd == "init":
        init_tab(service)
    elif a.cmd == "add":
        add(service, a.url)
    elif a.cmd == "show":
        rows = _read(service)
        print(f"📋 {QUEUE_TAB} 共 {len(rows)} 列")
        for n, r in rows:
            print(f"  {n:>3} | {r[2] or '待處理':<4} | {r[1][:46]:<46} | {r[4][:30]}")
    else:
        n = run(service, a.limit, a.dry_run)
        print(f"\n本輪完成 {n} 筆")


if __name__ == "__main__":
    main()
