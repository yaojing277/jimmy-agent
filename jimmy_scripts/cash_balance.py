#!/usr/bin/env python3
"""「更新現金」：各帳戶現金餘額存「股價試算／現金明細」分頁，合計寫進 Wealth OS `12_設定` B6。

為什麼要有這張分頁（2026-11-30 起）
  `12_設定` B6 原本只有一個手填的總數，**看不出由哪幾個帳戶組成、何時更新**——
  某個帳戶的餘額久未更新，總數也看不出來。這裡逐帳戶留下「餘額＋該餘額的日期」，
  每次記錄整批保留（由新到舊），B6 永遠等於**最新一批的合計**。

用法
  python3 cash_balance.py show                        # 看最新一批與 12_設定 B6 現值
  python3 cash_balance.py record --date 2026/11/30 \\
      "帳戶A=123,456@11/30" "帳戶B=78,900" ...   # 寫入一批（@日期省略＝記錄日；數值為示範）
  python3 cash_balance.py push                        # 預覽：最新一批合計 → 12_設定 B6
  python3 cash_balance.py push --yes                  # 實際寫入雲端 xlsm（zip 手術，檔案 ID 不變）

之後要讓各分頁的快取跟上，跑「更新所有分頁」（update_wealth_os.py update --date … --yes --full）
與 loan_funding.py（信貸負債比率的分母含現金）。

⚠ 金額只存在試算表與 xlsm，本檔（公開 repo）不寫任何金額。
⚠ 「餘額日期」早於記錄日超過 30 天的帳戶會印警告——那代表總數裡有一塊是舊資料，
  不是錯，但回報時要說清楚（判斷鐵律 5：靜默失效比報錯危險）。
"""
import argparse
import datetime as dt
import hashlib
import io
import os
import re
import sys
import tempfile
import zipfile

import update_stock_price as usp
import update_wealth_os as uwo

SHEET_ID = "1UiqAHT2GUhKiviSz5NaLNclttlLVP3ujQMxJUn7Jyr8"
TAB = "現金明細"
HEADER = ["記錄日", "帳戶", "餘額", "餘額日期", "備註"]
TITLE = "現金明細｜各帳戶現金餘額（由新到舊；最新一批合計＝Wealth OS 12_設定 B6）"
STALE_DAYS = 30
SETTINGS_CASH_CELL = "B6"
SETTINGS_DATE_CELL = "B20"      # 12_設定「資料更新日」
SUBTOTAL = "合計"


# ---------------------------------------------------------------- 試算表
def _svc():
    return usp.get_service()


def _ensure_tab(svc):
    meta = svc.spreadsheets().get(spreadsheetId=SHEET_ID).execute()
    for s in meta["sheets"]:
        if s["properties"]["title"] == TAB:
            return s["properties"]["sheetId"], False
    r = svc.spreadsheets().batchUpdate(spreadsheetId=SHEET_ID, body={"requests": [
        {"addSheet": {"properties": {"title": TAB, "gridProperties": {"frozenRowCount": 2}}}}]}).execute()
    sid = r["replies"][0]["addSheet"]["properties"]["sheetId"]
    svc.spreadsheets().values().update(
        spreadsheetId=SHEET_ID, range=f"{TAB}!A1:E2", valueInputOption="RAW",
        body={"values": [[TITLE], HEADER]}).execute()
    svc.spreadsheets().batchUpdate(spreadsheetId=SHEET_ID, body={"requests": [
        {"repeatCell": {"range": {"sheetId": sid, "startRowIndex": 0, "endRowIndex": 2},
                        "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}},
                        "fields": "userEnteredFormat.textFormat.bold"}},
        {"repeatCell": {"range": {"sheetId": sid, "startRowIndex": 2, "startColumnIndex": 2, "endColumnIndex": 3},
                        "cell": {"userEnteredFormat": {"numberFormat": {"type": "NUMBER", "pattern": "#,##0"}}},
                        "fields": "userEnteredFormat.numberFormat"}},
        {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "COLUMNS",
                                                 "startIndex": 0, "endIndex": 5},
                                       "properties": {"pixelSize": 130}, "fields": "pixelSize"}},
        {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "COLUMNS",
                                                 "startIndex": 4, "endIndex": 5},
                                       "properties": {"pixelSize": 360}, "fields": "pixelSize"}},
    ]}).execute()
    return sid, True


def _read_rows(svc):
    v = svc.spreadsheets().values().get(spreadsheetId=SHEET_ID, range=f"{TAB}!A3:E2000",
                                        valueRenderOption="FORMATTED_VALUE").execute()
    # 用顯示值讀：日期欄寫入時被轉成日期序列，顯示值才是 YYYY/MM/DD；金額去掉千分位再轉 int
    return v.get("values", [])


def _num(x):
    return int(round(float(str(x).replace(",", "")))) if str(x).strip() else 0


def _latest_batch(rows):
    """回傳 (記錄日, [(帳戶, 餘額, 餘額日期, 備註)], 合計列的值)。最新一批＝第一個記錄日。"""
    rows = [r + [""] * (5 - len(r)) for r in rows if r and str(r[0]).strip()]
    if not rows:
        return None, [], None
    d0 = str(rows[0][0])
    accts, total = [], None
    for r in rows:
        if str(r[0]) != d0:
            break
        if str(r[1]) == SUBTOTAL:
            total = _num(r[2])
        else:
            accts.append((str(r[1]), _num(r[2]), str(r[3]), str(r[4])))
    return d0, accts, total


def _parse_date(s, ref_year):
    s = s.strip()
    for fmt in ("%Y/%m/%d", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})", s)
    if m:
        return dt.date(ref_year, int(m.group(1)), int(m.group(2)))
    sys.exit(f"看不懂的日期：{s}")


def cmd_record(a):
    rec = _parse_date(a.date, dt.date.today().year)
    items = []
    for it in a.items:
        m = re.fullmatch(r"\s*(.+?)\s*=\s*([\d,]+)\s*(?:@\s*(\S+))?\s*", it)
        if not m:
            sys.exit(f"格式應為 帳戶=餘額[@餘額日期]：{it}")
        bal_d = _parse_date(m.group(3), rec.year) if m.group(3) else rec
        if bal_d > rec:     # 跨年：12/30 記 1/2 的餘額不會發生，反之 1/2 記 12/30 要退一年
            bal_d = bal_d.replace(year=bal_d.year - 1)
        items.append((m.group(1), int(m.group(2).replace(",", "")), bal_d))
    if a.expect_total is not None:
        tot = sum(b for _, b, _ in items)
        if tot != a.expect_total:
            sys.exit(f"各帳戶加總 {tot:,} ≠ 畫面合計 {a.expect_total:,}，停止寫入（可能漏打或打錯一個帳戶）。")

    svc = _svc()
    sid, created = _ensure_tab(svc)
    rows = _read_rows(svc)
    rec_s = rec.strftime("%Y/%m/%d")
    same = [i for i, r in enumerate(rows) if r and str(r[0]) == rec_s]
    if same and not a.replace:
        sys.exit(f"{rec_s} 已有一批紀錄（{len(same)} 列）；要覆蓋請加 --replace。")

    out = []
    for name, bal, bd in items:
        note = ""
        if (rec - bd).days > STALE_DAYS:
            note = f"⚠ 餘額日期較記錄日早 {(rec - bd).days} 天，可能未更新"
        out.append([rec_s, name, bal, bd.strftime("%Y/%m/%d"), note])
    n = len(out)
    first, last = 3, 3 + n - 1
    out.append([rec_s, SUBTOTAL, f"=SUM(C{first}:C{last})", "", a.note or ""])

    reqs = []
    if same:   # 同日覆蓋：先刪掉舊的那幾列（同一批必然相鄰）
        reqs.append({"deleteDimension": {"range": {"sheetId": sid, "dimension": "ROWS",
                                                   "startIndex": 2 + same[0], "endIndex": 2 + same[-1] + 1}}})
    reqs.append({"insertDimension": {"range": {"sheetId": sid, "dimension": "ROWS",
                                               "startIndex": 2, "endIndex": 2 + len(out)},
                                     "inheritFromBefore": False}})
    svc.spreadsheets().batchUpdate(spreadsheetId=SHEET_ID, body={"requests": reqs}).execute()
    svc.spreadsheets().values().update(
        spreadsheetId=SHEET_ID, range=f"{TAB}!A3:E{2 + len(out)}", valueInputOption="USER_ENTERED",
        body={"values": out}).execute()
    # 合計列加粗、各列金額千分位（插入的列不一定繼承格式）
    svc.spreadsheets().batchUpdate(spreadsheetId=SHEET_ID, body={"requests": [
        {"repeatCell": {"range": {"sheetId": sid, "startRowIndex": 2, "endRowIndex": 2 + len(out),
                                  "startColumnIndex": 0, "endColumnIndex": 5},
                        "cell": {"userEnteredFormat": {"textFormat": {"bold": False}}},
                        "fields": "userEnteredFormat.textFormat.bold"}},
        {"repeatCell": {"range": {"sheetId": sid, "startRowIndex": 1 + len(out), "endRowIndex": 2 + len(out),
                                  "startColumnIndex": 0, "endColumnIndex": 5},
                        "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}},
                        "fields": "userEnteredFormat.textFormat.bold"}},
        {"repeatCell": {"range": {"sheetId": sid, "startRowIndex": 2, "endRowIndex": 2 + len(out),
                                  "startColumnIndex": 2, "endColumnIndex": 3},
                        "cell": {"userEnteredFormat": {"numberFormat": {"type": "NUMBER", "pattern": "#,##0"}}},
                        "fields": "userEnteredFormat.numberFormat"}},
    ]}).execute()
    print(f"✓ {'建立分頁並' if created else ''}寫入「{TAB}」{rec_s}：{n} 個帳戶{'（覆蓋同日舊紀錄）' if same else ''}")
    cmd_show(a)


# ---------------------------------------------------------------- xlsm
def _settings_values(path):
    with zipfile.ZipFile(path) as z:
        part = uwo._locate_sheet_part(z, uwo.SETTINGS_TAB)
        xml = z.read(part).decode("utf-8")
    m = re.search(rf'<c r="{SETTINGS_CASH_CELL}"[^>]*?>\s*<v>([^<]*)</v>', xml)
    return part, xml, (float(m.group(1)) if m else None)


def _set_inline_str(xml, ref, text):
    pat = re.compile(rf'<c r="{ref}"([^>]*?)(?:/>|>.*?</c>)', re.S)
    m = pat.search(xml)
    if not m:
        sys.exit(f"12_設定 找不到 {ref}，版面可能已改，停止。")
    attrs = re.sub(r'\s*t="[^"]*"', "", m.group(1).rstrip("/").rstrip())
    return pat.sub(f'<c r="{ref}"{attrs} t="inlineStr"><is><t>{text}</t></is></c>', xml, count=1)


def cmd_push(a):
    svc = _svc()
    d0, accts, total = _latest_batch(_read_rows(svc))
    if not accts:
        sys.exit(f"「{TAB}」沒有任何紀錄，先跑 record。")
    s = sum(int(b) for _, b, _, _ in accts)
    if total is not None and total != s:
        sys.exit(f"合計列 {total} ≠ 各帳戶加總 {s:,}，停止。")

    work = tempfile.mkdtemp(prefix="cash_push_")
    drive, meta, path, backup = uwo.download_xlsm(uwo.get_creds(), work)
    sha0 = hashlib.sha256(open(path, "rb").read()).hexdigest()
    part, xml, old = _settings_values(path)
    print(f"[來源] 「{TAB}」{d0}：{len(accts)} 個帳戶，合計 {s:,}")
    print(f"[目標] 12_設定 {SETTINGS_CASH_CELL}：{old:,.0f} → {s:,}（差 {s - (old or 0):+,.0f}）；"
          f"{SETTINGS_DATE_CELL} 資料更新日 → {d0}")
    if not a.yes:
        print("（預覽；加 --yes 才寫入）")
        return
    new_xml = uwo._set_cell(xml, SETTINGS_CASH_CELL, s)
    new_xml = _set_inline_str(new_xml, SETTINGS_DATE_CELL, d0)
    out = os.path.join(work, "out.xlsm")
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = new_xml.encode("utf-8") if info.filename == part else zin.read(info.filename)
            zout.writestr(info, data)
    # 驗證：元件清單一致、只改了 12_設定、XML 合法、讀回值正確
    import xml.dom.minidom as md
    with zipfile.ZipFile(path) as z1, zipfile.ZipFile(out) as z2:
        assert z1.namelist() == z2.namelist(), "元件清單不一致"
        diff = [n for n in z1.namelist() if z1.read(n) != z2.read(n)]
        assert diff == [part], f"預期只改 {part}，實際 {diff}"
        md.parseString(z2.read(part))
    _, _, back = _settings_values(out)
    assert back == s, f"讀回 {back} ≠ {s}"
    # 上傳前確認雲端在這段期間沒被改過
    now = drive.files().get(fileId=uwo.XLSM_FILE_ID, fields="modifiedTime").execute(num_retries=uwo.DRIVE_RETRIES)
    if now["modifiedTime"] != meta["modifiedTime"]:
        sys.exit("雲端檔案在下載後被改過，停止上傳（請重跑）。")
    assert hashlib.sha256(open(path, "rb").read()).hexdigest() == sha0
    r = uwo.upload_xlsm(drive, out)
    print(f"✅ 已寫入 12_設定 {SETTINGS_CASH_CELL}={s:,}、{SETTINGS_DATE_CELL}={d0}"
          f"（版本 {r.get('version')}；備份 {backup}）")
    print("   下一步：update_wealth_os.py update --date <最新交易日> --yes --full、loan_funding.py")


def cmd_show(a):
    svc = _svc()
    d0, accts, total = _latest_batch(_read_rows(svc))
    if not accts:
        print(f"「{TAB}」沒有紀錄。")
        return
    rec = _parse_date(d0, dt.date.today().year)
    print(f"\n最新一批：{d0}")
    for name, bal, bd, _ in accts:
        stale = (rec - _parse_date(bd, rec.year)).days if bd else 0
        flag = f"  ⚠ 餘額日期 {bd}，早 {stale} 天" if stale > STALE_DAYS else ""
        print(f"  {name:<10}{int(bal):>14,}  {bd}{flag}")
    print(f"  {'合計':<10}{sum(int(b) for _, b, _, _ in accts):>14,}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("record")
    r.add_argument("--date", required=True, help="記錄日 YYYY/MM/DD")
    r.add_argument("--expect-total", type=lambda s: int(s.replace(",", "")),
                   help="畫面上的合計；與各帳戶加總不符就不寫（防漏打）")
    r.add_argument("--replace", action="store_true", help="覆蓋同一記錄日的舊紀錄")
    r.add_argument("--note", help="寫在合計列的備註")
    r.add_argument("items", nargs="+", help="帳戶=餘額[@餘額日期 MM/DD]")
    pu = sp.add_parser("push")
    pu.add_argument("--yes", action="store_true")
    sp.add_parser("show")
    a = p.parse_args()
    {"record": cmd_record, "push": cmd_push, "show": cmd_show}[a.cmd](a)


if __name__ == "__main__":
    main()
