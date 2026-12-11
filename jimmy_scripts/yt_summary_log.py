#!/usr/bin/env python3
"""Wealth OS xlsm 的「00_摘要紀錄」分頁：建立與寫入 YouTube 摘要執行紀錄。

用途：手機丟網址 → Mac 取件 → 跑 yt_summary.py → 把結果寫回這張分頁。
分頁名稱刻意用 `00_` 開頭（Jimmy 2026-12-12 指示），排在所有分頁最前面。

指令
----
    python3 yt_summary_log.py init            # 一次性：建立分頁（已存在則不動）
    python3 yt_summary_log.py show            # 印出現有紀錄
    python3 yt_summary_log.py log --url … --status 成功 [--title …] […]

⚠ 為什麼不寫進「股價試算」而是 xlsm：Jimmy 要在 Wealth OS 本檔看紀錄。
   但**手機寫不進 xlsm**（Drive 上的二進位檔，要下載→XML 手術→上傳），
   所以「佇列（收件匣）」仍在 Google Sheet，這張分頁只放**執行結果**。

⚠ 內容一律 inlineStr，不動 sharedStrings——那份索引被全部 22 張分頁共用。
⚠ 新紀錄插在列2（由新到舊），與 `16_資產歷史`／`02_每日漲跌` 同方向。
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime
from xml.dom import minidom
from xml.sax.saxutils import escape

import update_wealth_os as W

TAB = "00_摘要紀錄"
HEADERS = ["時間", "來源", "影片網址", "標題", "頻道", "狀態", "字幕來源", "摘要頁", "備註"]
# 欄寬（字元數）；只影響觀看，不影響資料
WIDTHS = [17, 8, 46, 42, 16, 10, 10, 34, 30]
COLS = "ABCDEFGHI"
MAX_ROWS = 500          # 超過就砍掉最舊的（這是紀錄，不是帳務資料）


# ------------------------------------------------------------------ XML 工具
def _cell(ref: str, text: str) -> str:
    """一格 inlineStr。空字串回空（不留空格子，省得列變胖）。"""
    if text is None or text == "":
        return ""
    return f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{escape(str(text))}</t></is></c>'


def _row(n: int, values: list) -> str:
    cells = "".join(_cell(f"{COLS[i]}{n}", v) for i, v in enumerate(values))
    return f'<row r="{n}">{cells}</row>'


def _blank_sheet_xml() -> str:
    """只有表頭的新分頁。"""
    cols = "".join(
        f'<col min="{i+1}" max="{i+1}" width="{w}" customWidth="1"/>'
        for i, w in enumerate(WIDTHS)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<dimension ref="A1:{COLS[-1]}1"/>'
        '<sheetViews><sheetView workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews>'
        '<sheetFormatPr defaultRowHeight="15.75"/>'
        f'<cols>{cols}</cols>'
        f'<sheetData>{_row(1, HEADERS)}</sheetData>'
        '</worksheet>'
    )


def _parse_rows(sheet_xml: str) -> list:
    """回傳 [(列號, 該列 XML)]，含表頭。"""
    return [(int(m.group(1)), m.group(0))
            for m in re.finditer(r'<row r="(\d+)".*?(?:/>|</row>)', sheet_xml, re.S)]


def _row_values(row_xml: str) -> list:
    """從一列 XML 取出 A~I 的文字（只支援 inlineStr，這張分頁只會有這種）。"""
    out = [""] * len(COLS)
    for m in re.finditer(r'<c r="([A-Z]+)\d+"[^>]*>(.*?)</c>', row_xml, re.S):
        col = m.group(1)
        if col in COLS:
            txt = re.sub(r"<[^>]+>", "", m.group(2))
            out[COLS.index(col)] = txt
    return out


# ------------------------------------------------------------ 建立／寫入分頁
def _sheet_part(zin: zipfile.ZipFile) -> str | None:
    try:
        return W._locate_sheet_part(zin, TAB)
    except SystemExit:
        return None


def _create_tab(zin: zipfile.ZipFile) -> dict:
    """回傳要寫入的 {元件路徑: bytes}，把新分頁插在最前面。"""
    wbxml = zin.read("xl/workbook.xml").decode("utf-8")
    rels = zin.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    ct = zin.read("[Content_Types].xml").decode("utf-8")

    used_nums = [int(n) for n in re.findall(r"worksheets/sheet(\d+)\.xml", rels)]
    part_num = max(used_nums) + 1
    part = f"xl/worksheets/sheet{part_num}.xml"
    if part in zin.namelist():
        sys.exit(f"元件 {part} 已存在，停止（檔案結構與預期不同）。")

    rid_nums = [int(n) for n in re.findall(r'Id="rId(\d+)"', rels)]
    rid = "rId%d" % (max(rid_nums) + 1)
    sheet_id = max(int(n) for n in re.findall(r'sheetId="(\d+)"', wbxml)) + 1

    # workbook.xml：插在 <sheets> 最前面 → 分頁排在最左
    tag = (f'<sheet state="visible" name="{escape(TAB)}" '
           f'sheetId="{sheet_id}" r:id="{rid}"/>')
    assert "<sheets>" in wbxml, "workbook.xml 找不到 <sheets>"
    wbxml = wbxml.replace("<sheets>", "<sheets>" + tag, 1)

    rels = rels.replace(
        "</Relationships>",
        f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/'
        f'officeDocument/2006/relationships/worksheet" '
        f'Target="worksheets/sheet{part_num}.xml"/></Relationships>', 1)

    ct = ct.replace(
        "</Types>",
        '<Override ContentType="application/vnd.openxmlformats-officedocument.'
        f'spreadsheetml.worksheet+xml" PartName="/{part}"/></Types>', 1)

    return {
        part: _blank_sheet_xml().encode("utf-8"),
        "xl/workbook.xml": wbxml.encode("utf-8"),
        "xl/_rels/workbook.xml.rels": rels.encode("utf-8"),
        "[Content_Types].xml": ct.encode("utf-8"),
    }, part


def _prepend(sheet_xml: str, new_rows: list) -> str:
    """把 new_rows（每筆 9 欄）插在列2，舊列整批往下推。"""
    rows = _parse_rows(sheet_xml)
    header = next((x for n, x in rows if n == 1), _row(1, HEADERS))
    body = [x for n, x in rows if n != 1]

    out, n = [], 2
    for vals in new_rows:
        out.append(_row(n, vals))
        n += 1
    for old in body:
        if n > MAX_ROWS + 1:
            break
        out.append(W._renumber_row_xml(old, n))
        n += 1

    data = header + "".join(out)
    sheet_xml = re.sub(r"<sheetData>.*?</sheetData>",
                       f"<sheetData>{data}</sheetData>", sheet_xml, flags=re.S)
    return re.sub(r'<dimension ref="[^"]*"/>',
                  f'<dimension ref="A1:{COLS[-1]}{n-1}"/>', sheet_xml)


# ------------------------------------------------------------------- 驗證
def _validate(orig: str, out: str, expected_changed: set, new_part: str | None):
    zin, zout = zipfile.ZipFile(orig), zipfile.ZipFile(out)
    a, b = zin.namelist(), zout.namelist()
    want = set(a) | ({new_part} if new_part else set())
    if set(b) != want:
        sys.exit(f"元件清單不符：多 {set(b)-want}、少 {want-set(b)}")

    changed = {n for n in a if zin.read(n) != zout.read(n)}
    if not changed <= expected_changed:
        sys.exit(f"改到預期外的元件：{changed - expected_changed}")

    for n in b:
        if n.endswith(".xml") or n.endswith(".rels"):
            try:
                minidom.parseString(zout.read(n))
            except Exception as e:
                sys.exit(f"XML 不合法：{n} — {e}")

    part = _sheet_part(zout)
    sx = zout.read(part).decode("utf-8")
    rows = _parse_rows(sx)
    nums = [n for n, _ in rows]
    if nums != sorted(nums):
        sys.exit(f"列號未遞增：{nums[:12]}…")
    if len(nums) != len(set(nums)):
        sys.exit("列號重複")
    for n, rx in rows:
        refs = re.findall(r'<c r="([A-Z]+\d+)"', rx)
        if len(refs) != len(set(refs)):
            sys.exit(f"列{n} 有重複儲存格編號")
        for ref in refs:
            if not ref.endswith(str(n)):
                sys.exit(f"列{n} 出現他列的儲存格 {ref}")
    for bad in ("#REF!", "#VALUE!", "#NAME?"):
        if bad in sx:
            sys.exit(f"分頁含錯誤字串 {bad}")
    print(f"  [自檢] 元件 {len(b)} 個、變動 {sorted(changed)}"
          f"{'＋新增 ' + new_part if new_part else ''}；"
          f"{TAB} {len(rows)-1} 筆紀錄，XML 全部合法")
    return len(rows) - 1


# -------------------------------------------------------------------- 主流程
def _rewrite(orig: str, out: str, repl: dict):
    zin = zipfile.ZipFile(orig)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for info in zin.infolist():
            data = repl.get(info.filename, zin.read(info.filename))
            zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr
            zo.writestr(zi, data)
        for name, data in repl.items():
            if name not in zin.namelist():
                zo.writestr(name, data)


def write_rows(new_rows: list, *, create_ok=True, dry_run=False) -> int:
    """把紀錄寫進雲端 xlsm（分頁不存在時順便建立）。回傳總筆數。"""
    creds = W.get_creds()
    workdir = tempfile.mkdtemp()
    drive, meta, path, backup = W.download_xlsm(creds, workdir)
    before = hashlib.sha256(open(path, "rb").read()).hexdigest()
    print(f"📥 {meta['name']}（{meta['modifiedTime']}）")

    zin = zipfile.ZipFile(path)
    part = _sheet_part(zin)
    repl, new_part = {}, None
    if part is None:
        if not create_ok:
            sys.exit(f"找不到分頁「{TAB}」，請先跑 init。")
        print(f"🆕 建立分頁「{TAB}」（插在最前面）")
        repl, part = _create_tab(zin)
        new_part = part
        sheet_xml = repl[part].decode("utf-8")
    else:
        sheet_xml = zin.read(part).decode("utf-8")

    if new_rows:
        sheet_xml = _prepend(sheet_xml, new_rows)
    repl[part] = sheet_xml.encode("utf-8")
    zin.close()

    out = os.path.join(workdir, "out.xlsm")
    _rewrite(path, out, repl)
    expected = set(repl) - {new_part} if new_part else set(repl)
    total = _validate(path, out, expected, new_part)

    if dry_run:
        print(f"🔸 dry-run，未上傳。產出：{out}")
        return total

    # 上傳前確認雲端沒被別人動過（比對下載時的 sha256）
    cur = drive.files().get(fileId=W.XLSM_FILE_ID, fields="md5Checksum,modifiedTime"
                            ).execute(num_retries=W.DRIVE_RETRIES)
    if cur["modifiedTime"] != meta["modifiedTime"]:
        sys.exit(f"雲端檔案在期間被修改（{meta['modifiedTime']} → {cur['modifiedTime']}），"
                 "為免蓋掉別人的變更而中止，請重跑。")
    shutil.copy2(out, path)
    res = W.upload_xlsm(drive, path)
    print(f"☁️  已上傳：{res['name']} v{res['version']}（備份 {backup}，"
          f"原檔 sha256 {before[:12]}…）")
    return total


def main():
    ap = argparse.ArgumentParser(description=f"Wealth OS「{TAB}」分頁維護")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="建立分頁（已存在則不動）")
    p.add_argument("--dry-run", action="store_true")

    sub.add_parser("show", help="印出現有紀錄")

    p = sub.add_parser("log", help="寫入一筆紀錄")
    # url 可空:建立分頁這類「非影片」的操作也要留一筆
    p.add_argument("--url", default="")
    p.add_argument("--status", required=True, help="成功／失敗／跳過…")
    p.add_argument("--source", default="手動", help="來源（手機捷徑／手動／排程）")
    p.add_argument("--title", default="")
    p.add_argument("--channel", default="")
    p.add_argument("--transcript", default="", help="字幕來源：caption／whisper")
    p.add_argument("--page", default="", help="摘要頁網址或檔名")
    p.add_argument("--note", default="")
    p.add_argument("--dry-run", action="store_true")

    a = ap.parse_args()

    if a.cmd == "show":
        creds = W.get_creds()
        workdir = tempfile.mkdtemp()
        _, meta, path, _ = W.download_xlsm(creds, workdir)
        zin = zipfile.ZipFile(path)
        part = _sheet_part(zin)
        if part is None:
            sys.exit(f"找不到分頁「{TAB}」，請先跑 init。")
        rows = _parse_rows(zin.read(part).decode("utf-8"))
        print(f"📄 {TAB}（{meta['modifiedTime']}）共 {len(rows)-1} 筆")
        for n, rx in rows:
            v = _row_values(rx)
            print(f"  {n:>3} | " + " | ".join(x[:28] for x in v[:6]))
        return

    rows = []
    if a.cmd == "log":
        rows = [[datetime.now().strftime("%Y-%m-%d %H:%M"), a.source, a.url,
                 a.title, a.channel, a.status, a.transcript, a.page, a.note]]

    total = write_rows(rows, create_ok=True, dry_run=a.dry_run)
    print(f"✅ {TAB} 現有 {total} 筆紀錄")


if __name__ == "__main__":
    main()
