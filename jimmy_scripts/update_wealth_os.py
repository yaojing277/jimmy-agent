#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""update_wealth_os.py — 同步「股價試算」最新 Jimmy_YYMMDD 分頁 → 雲端 Wealth OS xlsm(就地更新)

觸發語:「更新 Wealth OS」

流程:
  1. Sheets API 讀「股價試算」最新 Jimmy_YYMMDD 分頁(自動挑日期最大者)
  2. Drive API 下載 Jimmy_Wealth_OS_Master_V4.4_Google.xlsm(先留本機備份)
  3. zip 手術式更新「04_持股總表」:只重寫該分頁 XML、sharedStrings、workbook.xml(calcPr),
     其餘元件(drawings/巨集按鈕、VBA、metadata、圖表)位元組原封不動
       C買進價/D股數/I~K歷史價/L現價/M購入數/N購入成本/O平均股價 + 標頭日期 + A1 標題
       E/F/G/H/P/Q/R/S 為公式,不動;設 fullCalcOnLoad 讓 Excel 開檔重算
  4. Drive API files().update 就地覆蓋(檔案 ID 不變,Drive 保留版本歷史)

⚠ 寫入絕不可走 openpyxl 的 wb.save():它重存會遺失 drawings 等 19 個元件,
  Excel 會判定檔案損毀打不開(2026-07-11 實際發生過)。openpyxl 只拿來「讀」。

用法:
  python3 update_wealth_os.py update            # 預覽差異後輸入 yes 寫入
  python3 update_wealth_os.py update --yes      # 不詢問直接寫入
  python3 update_wealth_os.py update --dry-run  # 只預覽
  python3 update_wealth_os.py update --yes --full
      # 同步後加做「全分頁快取刷新」:以 02 現值重算 01/03/04/13/14/16/17/安全指數
      # 的公式快取(讓 Drive 預覽也正確),並更新 Dashboard 日期、AI 摘要、07 路線圖
      # 股數、09 建議文字、14 現價快照等模板內容;各分頁動刀前檢查格位,版面變了即中止

前置:token.json 需含 Drive 權限;不足時先跑:
  python3 reauth_sheets.py --drive

清單差異原則:以股價試算為準。若兩邊清單出現增減,本腳本列出差異但不自動增刪列
(公式列增刪牽動 SUM 範圍,需人工處理),其餘一致的股票照常更新。
"""
import os
import sys
import io
import re
import shutil
import tempfile
import zipfile
import warnings
import calendar as _calendar_mod
import datetime as _dtmod
from datetime import datetime
from xml.sax.saxutils import escape

warnings.filterwarnings("ignore")

try:
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaIoBaseDownload, MediaFileUpload
    import openpyxl
except ImportError:
    sys.exit("缺少套件,請先執行:\n  pip3 install --upgrade "
             "google-api-python-client google-auth-httplib2 google-auth-oauthlib openpyxl")

# 共用「股價試算」ID、最新分頁挑選與名稱→代號對照
from update_stock_price import ALIAS, resolve_latest_sheet, SPREADSHEET_ID

HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILE = os.path.join(HERE, "token.json")
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive"

XLSM_FILE_ID = "1WCx7vav1olLNs8WJ7EQ4nr6zqG9csCGj"   # Jimmy_Wealth_OS_Master_V4.4_Google.xlsm
XLSM_MIME = "application/vnd.ms-excel.sheet.macroenabled.12"
TARGET_TAB = "04_持股總表"

# ===== 賺賠口徑:扣「假設現在全部賣出」的交易成本(2026-10-28 Jimmy 指示) =====
# 讓 03 的 G 欄與元大 App 的「損益」同口徑。實測 00675L/00685L/00878 三檔逐元吻合。
# ⚠ 手續費用**全額 0.1425%**,不是 Jimmy 實際的 6 折——那是 App 的保守估法,照抄才對得上。
# ⚠ 兩者都**無條件捨去**(INT),不是四捨五入。
SELL_FEE_RATE = 0.001425
SELL_TAX_STOCK = 0.003            # 個股證交稅 0.3%
SELL_TAX_ETF = 0.001              # ETF 證交稅 0.1%
NOTE_ROW = 30                     # 04_持股總表 口徑說明的起始列


def sell_cost(mv, cat):
    """假設現在全部賣出的交易成本;與下方 G 欄公式(IF(B=\"個股\",…))同口徑。"""
    tax = SELL_TAX_STOCK if str(cat).strip() == "個股" else SELL_TAX_ETF
    return int(mv * SELL_FEE_RATE) + int(mv * tax)
HEADER_ROW = 2          # A2=股票
DATA_START_ROW = 3

# 12_設定:全檔唯一事實來源(2026-07-24 起;原為 11_設定,2026-10-04 新增 11_投資日誌 後整體後移)。房屋/房貸/信貸/現金/門檻/目標股數都以此為準,
# 各分頁公式已改為跨表引用它;本腳本亦一律讀這裡,不再從 Dashboard 讀(Dashboard 現在是引用公式)。
SETTINGS_TAB = "12_設定"
SETTINGS_MAP = {          # 鍵名 -> 12_設定 的列號(B 欄)
    "house": 3, "mortgage": 4, "loan": 5, "cash": 6, "cash_target": 7,
    "salary": 8, "living": 9, "mortgage_pay": 10, "loan_pay": 11, "dividend": 12,
    "lev_max": 13, "hi_max": 14, "mkt_min": 15, "single_max": 16,
    "t0050": 17, "t00662": 18, "ttsmc": 19,
}
# 後加的選用門檻:缺格或非數值時退回預設值並印警告,**不中止**。
# (SETTINGS_MAP 那組是舊有必填項,缺了代表版面被改壞,維持 sys.exit 的嚴格行為;
#  但新門檻若因故被清空就讓整個每日排程掛掉並不合理,故分開處理。)
OPTIONAL_SETTINGS_MAP = {
    "lev_exp_max": (21, 0.70),   # 正二曝險上限:正二x2 ÷ 總曝險(原型+正二x2+現金)
    # 信貸負債比率門檻(loan_funding.py 用):信貸餘額 ÷ 投資淨資產
    # 來源:A8 阿吧 EP132「30% 以內還算合理、保守 20%、40% 以上效果就爛」
    # 2026-10-13 已寫進「12_設定」:A33/B33=信貸負債上限/0.4、A34/B34=信貸負債保守線/0.3。
    #   改門檻直接改那兩格;清空會退回下面的預設值並印一行提示(不影響排程)。
    "debt_max":  (33, 0.40),   # 2026-10-13 Jimmy 定為 0.4(EP132 原話:40% 以上效果就爛)
    "debt_warn": (34, 0.30),   # 保守線 0.3 = EP132 的「合理上限」
    # 質押借款餘額(2026-10-28 Jimmy 指示納入負債比率):拿投資部位去借的錢,
    # 性質與信貸相同都是投資槓桿,故進分子、並從分母扣除。
    # ⚠ 自住房房貸刻意**不**計入(與投資無關),這條界線沒有改變。
    # 預設 0 → 這格留空時行為與納入前完全相同,不會驚動既有結果。
    "pledge": (35, 0.0),
}
# 設定表沒有對應項目、維持字面值的門檻
LEV_LOWER = 0.20          # 正二下緣(低於此顯示「可分批增加」)
STOCK_MAX = 0.40          # 個股合計上限

# 單一持股集中度的豁免清單(2026-10-17 Jimmy 指示):這三檔不受 12_設定 B16「單一持股上限」約束。
#   00631L／00685L 本來就因類別「正二ETF」被排除,列在這裡是為了與指示逐字對應、
#   且日後若類別改動仍然豁免;**真正改變判定的是 00878**(高股息ETF,當時 21.1%)。
#   理由:這三檔是 Jimmy 的核心配置方向(正二加碼＋00878 當配息底倉),集中度本就是刻意的,
#   由 B13 正二占股票市值上限、B21 正二曝險上限、B14 高股息上限分別把關,不需再被單股上限重複警告。
# ⚠ 這份清單同時產生 15_安全指數 B8 與 18_投資規則檢查 B9 的 MAXIFS 公式(每次 --full 重寫),
#   所以 Python 判定與表內公式永遠同口徑。**不要只改一邊**——
#   只改 Python 會變成「快取值說 OK、Excel 重算說偏高」,而那種不一致不會報錯。
SINGLE_MAX_EXEMPT = ("00878", "00631L", "00685L")

# 02_每日漲跌:每次 --full 依 16_資產歷史 重建;公式參照歷史,快取一併刷新(Drive 預覽也正確)
DAILY_TAB = "02_每日漲跌"

# 00_正二分析:每次 --full 由 lev2_analysis 抓 TWSE 收盤重建(00631L vs 00685L,標的定義在 lev2_analysis)
# 資料源在 TWSE 而非表內,故全部寫死為數值,不寫公式。
# 抓取失敗只警告不中斷 —— wealth_sync.yml 每日排程會跑 --full,不能因外部 API 抖動整批失敗。
LEV2_TAB = "00_正二分析"
# 2026-12-04 起停用:Jimmy 指示刪除 00_正二分析 分頁、不再計算(_refresh_lev2 保留,改回 True 並重建分頁即可恢復)。
#   網頁版 https://yaojing277.github.io/leverage-etf/ 由 workflow 另一步 lev2_analysis.py --html 產生,不受此開關影響。
LEV2_ENABLED = False
# 00_正二分析的資料區間:2026-10-20 Jimmy 指示改為**固定起日**(原為滾動近 60 個交易日)。
# 固定起日的好處是每天看到的是同一段期間的累積比較,不會因為視窗往前滑而讓
# 「累積差」這類指標無聲改變;代價是列數隨時間成長(分頁為資料驅動,不需改版面)。
# ⚠ 這是寫死的年份,不是「每年 7/1」。要換區間只改這一行。
LEV2_SINCE = datetime(2026, 7, 1).date()
LEV2_DAYS = 60            # 僅 lev2_analysis CLI 的預設值;本腳本一律走 LEV2_SINCE

# 07_阿良資產負債表:每次 --full 由 lev2_balance 以 03 現值 + 12_設定 參數整張重建(數值寫死)
# 12_設定 缺參數只警告不中斷,理由同上
LEV2BAL_TAB = "07_阿良資產負債表"
# 2026-09-16 起停用:Jimmy 改回手動維護範本版面(D9 改引用 04_持股總表 合計),重建會覆蓋手動公式
LEV2BAL_ENABLED = False

# 11_投資日誌:2026-10-04 起每次同步由「股價試算/股票買賣紀錄」整張重建(一張委託一列、實際成交價、
# 金額＝實際扣款/實收)。買賣紀錄才是事實來源——要改日誌數字請改買賣紀錄;日誌只保留人寫的 G 原因/H 欄。
# 同步偵測到的股數變動若在買賣紀錄找不到,才照舊以含費均價補一列並標 LOG_MISSING_TAG,補上後下次同步自動消失。
LOG_TAB = "11_投資日誌"
TRADE_REC_TAB = "股票買賣紀錄"
TRADE_LOG_SINCE = "2026/01/01"          # 日誌收錄起點(更早的紀錄格式混雜,不收)
LOG_MISSING_TAG = "⚠ 買賣紀錄缺"
LOG_ORPHAN_TAG = "⚠ 買賣紀錄無此筆"
LOG_SAME = "(同上)"
# 股票分割辨識(2026-11-19,00662 1拆5 時發現):分割讓股數變 N 倍、成本不變,
# 同步的「股數變動偵測」把它當成一筆買進、價格 0.0,補一列「⚠ 買賣紀錄缺」——
# 而分割不是交易,買賣紀錄**永遠補不上**,那列只會因 covered() 的 ±14 天窗口剛好
# 有同代號買進才被碰巧移除。辨識條件見 _is_split_change()。
SPLIT_TAB = "股票分割"
SPLIT_DETECT_DAYS = 30                  # 分割恢復交易日落在同步日往前幾天內才採計
# 配股辨識(2026-11-19,台新新光金 07/21 權息配 20 股、系統漏記):見 _is_stock_dividend_change()
STOCKDIV_DETECT_DAYS = 400              # 除權日落在同步日往前幾天內才採計(配股常是事後對帳才補)
STOCKDIV_MAX_RATIO = 0.5                # 股數增幅上限;超過就不是配股
# 買賣紀錄 A 欄的名稱→代號補充對照(ALIAS 沒有的)
REC_ALIAS = {"穎崴": "6515", "台積電": "2330", "統一超": "2912", "寶成": "9904", "940": "00940"}

# 16_資產歷史:每次同步附加一列凍結快照(同日期重跑則覆寫該列)
HIST_TAB = "16_資產歷史"
HIST_HOUSE = 9_000_000               # 房屋市值(沿用原 F 欄公式常數)
HIST_DEBT = 8_400_000 + 5_000_000    # 負債備援值;實際以 12_設定 的房貸+信貸+質押動態讀取為準
HIST_CASH = 4_598_541                # 現金池備援值;實際以 01_Dashboard!B6 動態讀取為準(2026-07-15 Jimmy 確認)

# xlsm 用中文全名,股價試算部分用英文;統一經代號比對
ALIAS_XLSM = dict(ALIAS)
ALIAS_XLSM["台積電"] = "2330"


def to_code(label):
    return ALIAS_XLSM.get(str(label).strip(), str(label).strip())


def read_settings(wb):
    """讀 12_設定 B3~B19,回傳參數字典。缺格或非數值即中止(版面被改過)。"""
    if SETTINGS_TAB not in wb.sheetnames:
        sys.exit(f"找不到分頁「{SETTINGS_TAB}」。")
    ws = wb[SETTINGS_TAB]
    out = {}
    for key, row in SETTINGS_MAP.items():
        v = ws.cell(row, 2).value
        if isinstance(v, str):
            v = v.lstrip("=")
        try:
            out[key] = float(v)
        except (TypeError, ValueError):
            sys.exit(f"「{SETTINGS_TAB}」B{row}({ws.cell(row, 1).value})不是數值:{v!r},停止。")
    for key, (row, default) in OPTIONAL_SETTINGS_MAP.items():
        v = ws.cell(row, 2).value
        if isinstance(v, str):
            v = v.lstrip("=")
        try:
            out[key] = float(v)
        except (TypeError, ValueError):
            out[key] = default
            print(f"⚠ 「{SETTINGS_TAB}」B{row}({key})缺值或非數值:{v!r},改用預設 {default}")
    return out


def num(s):
    """'1,234.5' -> 1234.5;空字串 -> None;整數值回傳 int。"""
    s = str(s).replace(",", "").strip()
    if s == "":
        return None
    v = float(s)
    return int(v) if v == int(v) else v


def get_creds():
    # 無人環境(GitHub Actions):Service Account 優先,永不過期
    from update_stock_price import get_sa_creds
    sa = get_sa_creds()
    if sa:
        return sa
    if not os.path.exists(TOKEN_FILE):
        sys.exit(f"找不到 {TOKEN_FILE},請先執行:python3 reauth_sheets.py --drive")
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    if DRIVE_SCOPE not in (creds.scopes or []):
        sys.exit("token.json 沒有 Drive 權限,請先執行:python3 reauth_sheets.py --drive")
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            sys.exit("憑證已失效,請執行:python3 reauth_sheets.py --drive")
    return creds


# ========================= 來源:股價試算 =========================
def read_source(creds):
    """回傳 (分頁名, 日期標頭[4], {代號: {...}}, 代號順序)"""
    svc = build("sheets", "v4", credentials=creds)
    sheet_name = resolve_latest_sheet(svc)
    rows = svc.spreadsheets().values().get(
        spreadsheetId=SPREADSHEET_ID,
        range=f"{sheet_name}!A1:Q60").execute().get("values", [])
    if not rows:
        sys.exit(f"{sheet_name} 讀不到資料。")
    header = rows[0] + [""] * (17 - len(rows[0]))
    date_headers = header[7:11]            # H..K:如 7/1, 7/2, 7/6, 7/9
    data = {}
    order = []
    for r in rows[1:]:
        r = list(r) + [""] * (17 - len(r))
        label = str(r[0]).strip()
        if not label:                      # 合計列 A 欄為空,之後不再有資料
            break
        code = to_code(label)
        shares = num(r[2])
        # ⚠ 買進價一律由「D 持有成本 ÷ 股數」還原,不要直接用 B 欄(2026-10-28)。
        #   B 欄只存到小數 2 位,而 xlsm 的 E 欄公式是 =C*D——等於拿四捨五入後的
        #   均價再乘一次股數,成本被系統性地截掉。實測全表合計少 1,157 元
        #   (00631L −336、00878 −466、00685L −291),`16_資產歷史` 的持有成本同源。
        #   C 欄格式是 #,##0.00,存完整精度顯示仍是兩位小數,畫面不變。
        #   這是 2026-10-20「滾動均價進位誤差」的下游,當時只修到快照沒往下追。
        cost = num(r[3])                   # D 持有成本(精確,非 B×C)
        buy = num(r[1])
        if cost is not None and shares:
            buy = cost / shares
        data[code] = {
            "label": label,
            "buy":    buy,                 # C 買進價(完整精度)
            "shares": shares,              # C 持有股數
            "hist":   [num(r[7]), num(r[8]), num(r[9])],   # H,I,J 歷史價
            "price":  num(r[10]),          # K 現今價
            "add_qty":  num(r[11]),        # L 購入數
            "add_cost": num(r[12]),        # M 購入成本
            "avg":      num(r[13]),        # N 平均股價
        }
        order.append(code)
    return sheet_name, date_headers, data, order


# ========================= 目標:xlsm =========================
# Drive 的暫時性錯誤要重試,否則一次抖動就讓整天的排程報銷。
# 2026-11-05 實測:下載收到 HttpError 503,download_xlsm 直接拋出 →「同步股價」整步失敗 →
# 連帶 國泰漲跌／除息日曆／跌幅查詢頁／正二分析／資金來源／國泰報酬 **6 步被連坐跳過**。
# ⚠ 用 googleapiclient 內建的 num_retries,不自己寫退避迴圈:它已經處理
#   5xx、429、403-rateLimit(但**不**重試 403 權限不足)與連線層中斷,並做隨機化指數退避。
#   自己寫很容易把「重試再多次也一樣」的錯誤(權限、檔案不存在)也拖著空轉。
# ⚠ 重試訊息由 googleapiclient 以 logging WARNING 印出,會進 workflow log,方便事後查。
DRIVE_RETRIES = 5


def download_xlsm(creds, workdir):
    drive = build("drive", "v3", credentials=creds)
    meta = drive.files().get(fileId=XLSM_FILE_ID,
                             fields="name,mimeType,modifiedTime"
                             ).execute(num_retries=DRIVE_RETRIES)
    buf = io.BytesIO()
    dl = MediaIoBaseDownload(buf, drive.files().get_media(fileId=XLSM_FILE_ID))
    done = False
    while not done:
        _, done = dl.next_chunk(num_retries=DRIVE_RETRIES)
    path = os.path.join(workdir, meta["name"])
    with open(path, "wb") as f:
        f.write(buf.getvalue())
    # 就地覆蓋前先留一份時間戳備份(Drive 本身另有版本歷史)
    backup = os.path.join(tempfile.gettempdir(),
                          f"wealth_os_backup_{datetime.now():%y%m%d_%H%M%S}.xlsm")
    shutil.copy2(path, backup)
    return drive, meta, path, backup


def upload_xlsm(drive, path):
    media = MediaFileUpload(path, mimetype=XLSM_MIME, resumable=True)
    # resumable=True 時 execute() 內部會分塊上傳,num_retries 一併套用到每一塊。
    return drive.files().update(fileId=XLSM_FILE_ID, media_body=media,
                                fields="id,name,size,version,modifiedTime"
                                ).execute(num_retries=DRIVE_RETRIES)


# ========================= zip 手術式寫入 =========================
def _locate_sheet_part(zin, tab=TARGET_TAB):
    """由 workbook.xml + rels 找指定分頁對應的 worksheet XML 路徑。"""
    wbxml = zin.read("xl/workbook.xml").decode("utf-8")
    m = re.search(rf'<sheet [^>]*name="{tab}"[^>]*r:id="(rId\d+)"', wbxml)
    if not m:
        m = re.search(rf'<sheet [^>]*r:id="(rId\d+)"[^>]*name="{tab}"', wbxml)
    if not m:
        sys.exit(f"workbook.xml 找不到分頁「{tab}」。")
    rid = m.group(1)
    rels = zin.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    m = re.search(rf'Id="{rid}"[^>]*Target="(worksheets/[^"]+)"', rels)
    if not m:
        m = re.search(rf'Target="(worksheets/[^"]+)"[^>]*Id="{rid}"', rels)
    return "xl/" + m.group(1)


def _locate_chart_parts(zin, sheet_tab):
    """分頁 → sheetN.xml → sheetN.xml.rels 找 drawing 檔 → drawingM.xml.rels 找每個 rId 對應的
    chart 檔。回傳 dict(sheet_part, drawing_path, drawing_rels_path, chart_by_rid)。
    ⚠ chart 檔名(chartN.xml 的 N)會隨 Excel 重新存檔而被重新編號(已實測發生過,原本 chart5
    漂移成 chart2),不可假設固定檔名——凡是要覆寫既有圖表內容,一律先呼叫此函式动态定位,
    再用 _find_chart_by_marker() 靠內容指紋(而非檔名/rId 順序)辨識是哪張圖。"""
    sheet_part = _locate_sheet_part(zin, sheet_tab)
    sheet_file = sheet_part.split("/")[-1]
    rels_path = f"xl/worksheets/_rels/{sheet_file}.rels"
    if rels_path not in zin.namelist():
        sys.exit(f"「{sheet_tab}」({sheet_part}) 沒有 rels 檔,不存在圖表關聯。")
    srels = zin.read(rels_path).decode("utf-8")
    m = re.search(r'Type="[^"]*/drawing"[^>]*Target="\.\./(drawings/[^"]+)"', srels)
    if not m:
        m = re.search(r'Target="\.\./(drawings/[^"]+)"[^>]*Type="[^"]*/drawing"', srels)
    if not m:
        sys.exit(f"「{sheet_tab}」rels 找不到 drawing 關聯。")
    drawing_path = "xl/" + m.group(1)
    drawing_file = drawing_path.split("/")[-1]
    drawing_rels_path = f"xl/drawings/_rels/{drawing_file}.rels"
    chart_by_rid = {}
    if drawing_rels_path in zin.namelist():
        drels = zin.read(drawing_rels_path).decode("utf-8")
        for rm in re.finditer(r'<Relationship Id="(rId\d+)"[^>]*Target="\.\./(charts/[^"]+)"', drels):
            chart_by_rid[rm.group(1)] = "xl/" + rm.group(2)
    return dict(sheet_part=sheet_part, drawing_path=drawing_path,
                drawing_rels_path=drawing_rels_path, chart_by_rid=chart_by_rid)


def _find_chart_by_marker(zin, chart_by_rid, marker, unique=False):
    """逐一讀取 chart_by_rid 的 chart XML,回傳第一個內容含 marker 字串的路徑;找不到回傳 None。
    用內容指紋而非檔名/rId 判斷,完全免疫於 Excel 重新編號 part 的問題。
    unique=True:命中超過一張就印 ⚠ 並回傳 None(呼叫端會跳過)——「第一個」取決於 rels 順序,
    多張命中時挑第一張等於靜默猜錯(2026-12-12 月損益表被排進折線圖底下就是這樣)。"""
    hits = [path for path in chart_by_rid.values()
            if marker in zin.read(path).decode("utf-8")]
    if unique and len(hits) > 1:
        print(f"⚠⚠ 圖表指紋「{marker}」命中 {len(hits)} 張圖({', '.join(h.split('/')[-1] for h in hits)}),"
              f"無法判斷是哪一張,本輪跳過(折線圖不重畫、月損益表不產生)")
        return None
    return hits[0] if hits else None


def _set_cell(xml, ref, val=None, string_idx=None):
    """改一格:保留樣式屬性,val=None 且無 string_idx 時清空。"""
    pat = re.compile(rf'<c r="{ref}"([^>]*?)(?:/>|>.*?</c>)', re.S)
    m = pat.search(xml)
    if not m:
        sys.exit(f"worksheet XML 找不到儲存格 {ref},版面可能已改,停止以免寫壞。")
    attrs = re.sub(r'\s*t="s"', "", m.group(1).rstrip("/").rstrip())
    if string_idx is not None:
        new = f'<c r="{ref}"{attrs} t="s"><v>{string_idx}</v></c>'
    elif val is None:
        new = f'<c r="{ref}"{attrs}/>'
    else:
        # ⚠ 不可用 "{:g}":它只給 **6 位有效數字**(2026-10-28 發現)。
        #   小數會被截(11.0536375 → 11.0536,乘上股數就少算成本),
        #   而 ≥100 萬的浮點數會變成科學記號且失真(2033466.0 → 2.03347e+06,
        #   憑空少 1,466 元)。目前多數值經 num() 轉成 int 才僥倖沒出事。
        #   .12g 保留同樣的「不留贅餘 .0」風格,但精度足夠且不會誤入科學記號。
        v = f"{val:.12g}" if isinstance(val, float) else str(val)
        new = f'<c r="{ref}"{attrs}><v>{v}</v></c>'
    return pat.sub(new.replace("\\", "\\\\"), xml, count=1)


def _hist_row_xml(n, styles, date_str, m):
    """組 16_資產歷史 一列:日期用 inlineStr(不動 sharedStrings)。"""
    def c(col, inner):
        return f'<c r="{col}{n}" s="{styles.get(col, "0")}"' + \
               (f'>{inner}</c>' if inner else '/>')
    ret = 0 if m["cost"] == 0 else (m["mv"] - m["cost"]) / m["cost"]
    debt = m.get("debt", HIST_DEBT)
    house = m.get("house", HIST_HOUSE)
    net = m["mv"] + house - debt + m.get("cash", HIST_CASH)
    return (f'<row r="{n}">'
            + f'<c r="A{n}" s="{styles.get("A", "0")}" t="inlineStr">'
              f'<is><t>{escape(date_str)}</t></is></c>'
            + c("B", f"<v>{m['mv']:.0f}</v>")
            + c("C", f"<v>{m['cost']:.1f}</v>")
            + c("D", f"<v>{m['mv'] - m['cost']:.1f}</v>")
            + c("E", f"<v>{ret:.10f}</v>")
            + c("F", f"<v>{house:.0f}</v>")
            + c("G", f"<v>{debt:.0f}</v>")
            + c("H", f"<v>{net:.0f}</v>")
            + "</row>")


def _renumber_row_xml(row_xml, n):
    """把一整列的 XML 重新編號成第 n 列(<row r=> 與每個 <c r="X##"> 一起換)。
    只能用在「純靜態值」的列——含公式的列重編號會讓相對參照失準,呼叫端要先確認。"""
    row_xml = re.sub(r'(<row\b[^>]*?\br=")\d+(")', rf'\g<1>{n}\g<2>', row_xml, count=1)
    return re.sub(r'(<c r="[A-Z]+)\d+(")', rf'\g<1>{n}\g<2>', row_xml)


def _hist_sort_key(date_txt):
    """歷史資料表的日期一律是 YYYY/MM/DD 或 YYYY-MM-DD 文字,統一成可比較的字串。"""
    return str(date_txt).replace("-", "/")[:10]


def _update_history(hxml, sis, date_str, metrics):
    """凍結舊活公式列、同日覆寫、否則插入最上面(列2)。回傳 (新xml, 動作說明)。

    2026-10-01 起「16_資產歷史」改成日期由新到舊儲存(列2=最新一天),跟 02_每日漲跌／
    03_國泰漲跌 的表格方向一致,手機打開歷史表也是最新的在最上面。所以新的一天不再附加
    到最後一列,而是插進列2、既有資料列整批往下推一列(_renumber_row_xml 重編號)。
    這張表全是靜態快照值(沒有公式),重編號不會動到任何相對參照。"""
    data_rows = []          # (列號, 日期文字, 是否含公式, row原文)
    for m in re.finditer(r'<row r="(\d+)"[^>]*>(.*?)</row>', hxml, re.S):
        rn, content = int(m.group(1)), m.group(2)
        if rn < 2:
            continue
        a = re.search(rf'<c r="A{rn}"[^>]*?(?:t="s"[^>]*>.*?<v>(\d+)</v>|t="inlineStr"[^>]*>.*?<t>(.*?)</t>)',
                      content, re.S)
        if not a:
            continue
        date_txt = sis[int(a.group(1))] if a.group(1) else a.group(2)
        data_rows.append((rn, date_txt, "<f" in content, m.group(0)))
    if not data_rows:
        sys.exit(f"「{HIST_TAB}」找不到資料列,版面可能已改。")

    styles = {col: s for col, _r, s in
              re.findall(r'<c r="([A-H])(\d+)" s="(\d+)"', data_rows[0][3])}

    legacy = next((r for r in data_rows if r[2]), None)          # 含公式的舊活列
    same_day = next((r for r in data_rows if r[1] == date_str), None)
    if legacy:
        new_row = _hist_row_xml(legacy[0], styles, date_str, metrics)
        return hxml.replace(legacy[3], new_row, 1), f"凍結原活公式列(列{legacy[0]})為 {date_str} 靜態快照"
    if same_day:
        new_row = _hist_row_xml(same_day[0], styles, date_str, metrics)
        return hxml.replace(same_day[3], new_row, 1), f"同日重跑,覆寫列{same_day[0]}({date_str})"
    # 新日期與既有列一起依日期由新到舊重排(每日同步時新日期最新→落在列2,與舊行為相同;
    # 補登過去缺漏的交易日時則落在正確位置。2026-10-09 補 07/03、07/07、07/08 時改成通用排序)
    if any(r[2] for r in data_rows):
        sys.exit(f"「{HIST_TAB}」還有含公式的資料列,不能重編號,請先人工處理。")
    entries = [(r[1], r[3]) for r in data_rows] + [(date_str, None)]
    ordered = sorted(entries, key=lambda e: _hist_sort_key(e[0]), reverse=True)
    doc_order = sorted(data_rows, key=lambda r: r[0])
    start = hxml.index(doc_order[0][3])
    end = hxml.index(doc_order[-1][3]) + len(doc_order[-1][3])
    block = "".join(_hist_row_xml(i, styles, date_str, metrics) if xml is None
                    else _renumber_row_xml(xml, i)
                    for i, (_d, xml) in enumerate(ordered, start=2))
    pos = next(i for i, (_d, xml) in enumerate(ordered, start=2) if xml is None)
    return (hxml[:start] + block + hxml[end:],
            f"插入 {date_str} 至列{pos}(日期由新到舊),其後 {len(ordered) - pos + 1} 列往下推一列")


def _append_trade_log(lxml, date_str, trades):
    """在 11_投資日誌 最後一筆之後附加自動偵測的買賣紀錄。"""
    import datetime as _dt
    data_rows = [int(m.group(1)) for m in
                 re.finditer(r'<row r="(\d+)"[^>]*>(?=.*?<c r="A\1"[^>]*><v>)', lxml)]
    data_rows = [r for r in data_rows if r >= 4]
    if not data_rows:
        sys.exit(f"「{LOG_TAB}」找不到資料列,版面可能已改。")
    last = max(data_rows)
    row_last = re.search(rf'<row r="{last}"[^>]*>.*?</row>', lxml, re.S).group(0)
    st = {c: s for c, _r, s in re.findall(r'<c r="([A-H])(\d+)" s="(\d+)"', row_last)}
    y, mo, d = (int(x) for x in date_str.split("/"))
    ser = (_dt.date(y, mo, d) - _dt.date(1899, 12, 30)).days
    inl = lambda t: f'<is><t>{escape(t)}</t></is>'
    prev = row_last
    for i, t in enumerate(trades):
        n = last + 1 + i
        rowx = (f'<row r="{n}">'
                f'<c r="A{n}" s="{st.get("A", "0")}"><v>{ser}</v></c>'
                f'<c r="B{n}" s="{st.get("B", "0")}" t="inlineStr">{inl(t["label"])}</c>'
                f'<c r="C{n}" s="{st.get("C", "0")}" t="inlineStr">{inl(t["act"])}</c>'
                f'<c r="D{n}" s="{st.get("D", "0")}"><v>{_xnum(t["qty"])}</v></c>'
                f'<c r="E{n}" s="{st.get("E", "0")}"><v>{_xnum(t["px"])}</v></c>'
                f'<c r="F{n}" s="{st.get("F", "0")}"><v>{_xnum(t["amt"])}</v></c>'
                f'<c r="G{n}" s="{st.get("G", "0")}" t="inlineStr">{inl("同步自動記錄(含費均價)")}</c>'
                f'<c r="H{n}" s="{st.get("H", "0")}" t="inlineStr">{inl("✅")}</c>'
                f'</row>')
        m = re.search(rf'<row r="{n}"[^>]*>.*?</row>|<row r="{n}"[^>]*/>', lxml, re.S)
        if m:
            lxml = lxml.replace(m.group(0), rowx, 1)
        else:
            lxml = lxml.replace(prev, prev + rowx, 1)
        prev = rowx
    return lxml


def _xnum(v):
    """數值寫進 <v>:整數不帶小數點,也不能用 :g(超過 6 位有效數字會變科學記號,4268468→4.26847e+06)。"""
    v = float(v)
    return str(int(v)) if v.is_integer() else repr(round(v, 4))


def _parse_rec_date(s):
    """買賣紀錄日期:2026/10/01、2026/9/29、2026-07-01;兩位數年(24/07/26)與缺年(7/27)只出現在
    2024 以前的舊列,回傳 None 讓呼叫端略過。"""
    import datetime as _dt
    parts = re.split(r"[/-]", str(s).strip())
    if len(parts) != 3 or len(parts[0]) != 4:
        return None
    try:
        return _dt.date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        return None


def _rec_code(name):
    name = str(name).strip()
    return REC_ALIAS.get(name) or ALIAS_XLSM.get(name, name)


def read_splits(creds):
    """讀「股價試算/股票分割」→ {代號: [(恢復交易日 date, 倍數), ...]};只認『1拆N』。
    與 since_date_pnl / rebuild_cost_basis 讀同一張分頁(同一組事實)。"""
    import datetime as _dt
    svc = build("sheets", "v4", credentials=creds)
    rows = svc.spreadsheets().values().get(
        spreadsheetId=SPREADSHEET_ID, range=f"{SPLIT_TAB}!A2:C50",
        valueRenderOption="UNFORMATTED_VALUE").execute().get("values", [])
    out = {}
    for r in rows:
        if len(r) < 3 or not str(r[0]).strip():
            continue
        m = re.search(r"1拆(\d+)", str(r[2]))
        if not m:
            continue
        v = r[1]
        d = (_dt.date(1899, 12, 30) + _dt.timedelta(days=int(v))) if isinstance(v, (int, float)) \
            else _parse_rec_date(str(v))
        if d:
            out.setdefault(to_code(str(r[0]).strip()), []).append((d, int(m.group(1))))
    return out


def _is_split_change(splits, code, d_now, old_sh, new_sh, dcost):
    """股數變動是否**完全**由分割解釋:回傳 (恢復交易日, 倍數) 或 None。
    三個條件缺一不可——
      ① 該代號在「股票分割」有一列,恢復交易日落在 [d_now−SPLIT_DETECT_DAYS, d_now]
      ② 新股數 ＝ 舊股數 × 倍數(整數相等)
      ③ 成本幾乎不變(|Δ成本| < 5 元;真實買賣一定會讓成本變動)
    ⚠ 同一個同步區間內「分割＋買賣」都發生時三條不會同時成立 → 照舊走「⚠ 買賣紀錄缺」
      大聲補登,讓人去看(寧可多一列警示,不要把真交易默默吞掉)。"""
    import datetime as _dt
    for sd, ratio in splits.get(code, []):
        if not (d_now - _dt.timedelta(days=SPLIT_DETECT_DAYS) <= sd <= d_now):
            continue
        if old_sh and round(old_sh * ratio) == round(new_sh) and abs(dcost) < 5:
            return sd, ratio
    return None


def _is_stock_dividend_change(code, d_now, old_sh, new_sh, dcost):
    """股數增加是否為**配股**(股票股利):回傳 (除權日 date, 種類) 或 None。
    (2026-11-19 對元大 App 庫存時發現:台新新光金 2026/07/21 權息配了 20 股,系統一直記 2,000 股)
    條件缺一不可——
      ① 股數增加,且增幅 ≤ STOCKDIV_MAX_RATIO(配股不會讓股數翻倍;翻倍是分割的事)
      ② 成本幾乎不變(|Δ成本| < 5 元;配股不花錢,真實買進一定讓成本變動)
      ③ TWSE TWT49U 在 [d_now−STOCKDIV_DETECT_DAYS, d_now] 有該代號的「權」或「權息」
    ⚠ 失敗方向偏大聲:查詢失敗或查無除權 → None → 照舊補「⚠ 買賣紀錄缺」讓人去看。
      (`_fetch_exright` 失敗時回空 list,與「真的沒除權」分不出來——兩者都走大聲那條,所以安全。)
    ⚠ 窗口刻意放寬到約一年:配股多半是對帳時才發現,距除權日往往已經幾個月。
      ①② 已經是很強的指紋(白拿股數、成本不動),只有分割(另有辨識)會長得一樣。"""
    import datetime as _dt
    if not (old_sh and new_sh > old_sh and abs(dcost) < 5):
        return None
    if (new_sh - old_sh) / old_sh > STOCKDIV_MAX_RATIO:
        return None
    if not re.fullmatch(r"\d{4}", str(code)):      # TWT49U 只收上市個股的四位數代號
        return None
    try:
        import twse_hist as _th
        start = d_now - _dt.timedelta(days=STOCKDIV_DETECT_DAYS)
        hits, seg = [], start
        while seg <= d_now:                        # TWT49U 依年分段查,與基準配息同作法
            seg_end = min(_dt.date(seg.year, 12, 31), d_now)
            hits += [(dt, kind) for dt, c, kind, _v in _th._fetch_exright(seg, seg_end)
                     if c == str(code) and "權" in str(kind)]
            seg = _dt.date(seg.year + 1, 1, 1)
    except Exception as e:
        print(f"⚠ 查 TWSE 除權失敗({e}),{code} 的股數增加照舊當成「買賣紀錄缺」")
        return None
    return max(hits) if hits else None


def read_trade_records(creds, since=TRADE_LOG_SINCE):
    """讀「股價試算/股票買賣紀錄」,回傳 since 之後的逐筆成交(依日期、列號由舊到新)。
    欄位:A股票 F買進日 G價 H股數 I手續費 J買進成本 | K賣出日 L價 M股數 N價金 O手續費 P交易稅 Q應收付 | Z備註。
    金額口徑:買進＝J(含手續費的實際扣款),賣出＝Q(扣費稅後的實收)。"""
    since_d = _parse_rec_date(since)
    svc = build("sheets", "v4", credentials=creds)
    rows = svc.spreadsheets().values().get(
        spreadsheetId=SPREADSHEET_ID, range=f"{TRADE_REC_TAB}!A1:Z1000",
        valueRenderOption="UNFORMATTED_VALUE",
        dateTimeRenderOption="FORMATTED_STRING").execute().get("values", [])

    def f(v):
        try:
            return float(str(v).replace(",", ""))
        except ValueError:
            return None

    out = []
    for i, r in enumerate(rows, start=1):
        r = list(r) + [""] * (26 - len(r))
        name = str(r[0]).strip()
        if not name or name.endswith("_刪"):
            continue
        if str(r[5]).strip():
            d, act, px, qty = _parse_rec_date(r[5]), "買進", f(r[6]), f(r[7])
            gross = (px or 0) * (qty or 0)
            amt = f(r[9])
            if amt is None and px and qty:
                amt = round(gross + (f(r[8]) or 0))
            no_fee = f(r[8]) is None and amt is not None and abs(amt - gross) < 1
        elif str(r[10]).strip():
            d, act, px, qty = _parse_rec_date(r[10]), "賣出", f(r[11]), f(r[12])
            gross = f(r[13]) or (px or 0) * (qty or 0)
            amt = f(r[16])
            if amt is None and px and qty:
                amt = round(gross - (f(r[14]) or 0) - (f(r[15]) or 0))
            no_fee = f(r[14]) is None and f(r[15]) is None and amt is not None and abs(amt - gross) < 1
        else:
            continue                       # 「開始質押」「從這開始」等註記列
        if d is None or d < since_d or not qty or px is None or amt is None:
            continue
        out.append({"row": i, "date": d, "name": name, "code": _rec_code(name), "act": act,
                    "qty": qty, "px": px, "amt": amt, "note": str(r[25]).strip(), "no_fee": no_fee})
    out.sort(key=lambda t: (t["date"], t["row"]))
    return out


HIST_FLOW_COL = "I"            # 16_資產歷史 淨投入欄(2026-10-10 起,每次同步依買賣紀錄整欄重寫)
_EXCEL_EPOCH = _dtmod.date(1899, 12, 30)   # Excel 序號日期原點(與 update_cathay_daily.EXCEL_EPOCH 相同)
HIST_FLOW_HEADER = "淨投入"


HIST_DIV_COL = "J"             # 16_資產歷史 配息欄(2026-10-10 起)
HIST_DIV_HEADER = "配息"
DIV_BASE_SNAPSHOT = "Jimmy_251231"   # 回推歷史持股的起點快照(＝16_資產歷史 最早那天)


def _hold_code(label):
    """持股標籤 -> 代號。快照 A 欄的 0050/0052/0056 會被當數字吃掉前導零(存成 50/52/56),
    所以純數字且不足 4 碼時補零;中文名稱走 REC_ALIAS/ALIAS_XLSM。"""
    c = _rec_code(label)
    return c.zfill(4) if c.isdigit() and len(c) < 4 else c


def compute_daily_dividends(creds, records, base_sheet=DIV_BASE_SNAPSHOT):
    """{"YYYY/MM/DD": 當日配息總額},按**除息日**認列(不是發放日)。

    為什麼要認列:16_資產歷史 的市值＝Σ股數×收盤價,除息當天股價扣掉股息、市值就少一塊,
    而配息現金流到 12_設定 的現金欄、不在市值裡——不認列的話,配息會被記成「下跌」。
    認列後單日損益＝市值變化−淨投入+配息,除息當天不再被誤判為虧損。

    為什麼用除息日而非發放日:價值是在除息日轉移的(股價當天就扣)。用發放日會變成
    除息日先記一筆虧損、發放日再記一筆獲利,兩邊都失真。

    持股回推:以 base_sheet 快照為起點 + 買賣紀錄逐日累加。除息日當天的「有權股數」
    ＝成交日**嚴格早於**除息日的買進-賣出(台股除息前一交易日收盤仍持有才有權),
    與 since_date_pnl 同一條規則。

    ⚠ 配息資料涵蓋上市(TWT49U)＋上櫃(櫃買 exDailyQ),由 since_date_pnl.cash_dividends 提供。
    ⚠ 期間內若有「會配息的標的」發生分割,這裡沒做股數換算(現有標的 00631L/00685L 不配息,
      暫不受影響);日後若有,要比照 since_date_pnl 依「股票分割」分頁換算。
    失敗一律回 None(呼叫端就不寫 J 欄、沿用舊算法),不讓每日排程因外部 API 掛掉。"""
    import datetime as _dt
    import collections as _c
    try:
        import since_date_pnl as _sp
        from googleapiclient.discovery import build as _build
        svc = _build("sheets", "v4", credentials=creds)
        rows = svc.spreadsheets().values().get(
            spreadsheetId=SPREADSHEET_ID, range=f"{base_sheet}!A1:C60").execute().get("values", [])
        start = _c.defaultdict(float)
        for r in rows[1:]:
            if not (r and str(r[0]).strip()):
                continue
            q = num(str(r[2])) if len(r) > 2 and str(r[2]).strip() else None
            if q:
                start[_hold_code(r[0])] += q
        if not start:
            print(f"⚠ 讀不到起點快照 {base_sheet} 的持股,配息欄跳過")
            return None
        tx = _c.defaultdict(list)
        for t in records:
            tx[_hold_code(t["name"])].append(
                (t["date"], t["qty"] if t["act"] == "買進" else -t["qty"]))
        first = min(_dt.date(*map(int, _hist_sort_key(f"{d:%Y/%m/%d}").split("/")))
                    for d in [min((x[0] for v in tx.values() for x in v),
                                  default=_dt.date.today())])
        divs = _sp.cash_dividends(_dt.date(first.year, 1, 1), _dt.date.today())
        out = _c.defaultdict(float)
        for code, lst in divs.items():
            for exd, cash in lst:
                q = start.get(code, 0) + sum(d for dd, d in tx.get(code, []) if dd < exd)
                if q > 0:
                    out[f"{exd:%Y/%m/%d}"] += round(q * cash)
        return dict(out)
    except Exception as e:
        print(f"⚠ 計算配息失敗({e}),16_資產歷史 配息欄跳過,單日損益沿用不含息算法")
        return None


def compute_daily_flows(records):
    """{"YYYY/MM/DD": 當日淨投入} ＝ Σ買進實際扣款(J) − Σ賣出實收(Q)。
    02_每日漲跌 的「單日損益(真實)」＝ 市值變化 − 淨投入。舊算法用「成本變化」當淨投入,
    賣出時只扣掉平均成本、把已實現獲利算成下跌(2026 上半年穎崴賣出約 250 萬,4 月被算成 −43 萬,
    實際 +274 萬);改用現金流就不受成本口徑影響。
    員工認股(備註含「員工認股」)不是用錢買的,以當日收盤價計入,讓當天不被算成上漲。"""
    import twse_hist as _th
    out = {}
    for t in records:
        if "員工認股" in t.get("note", ""):
            px, _note = _th.close_on(t["code"], t["date"])
            amt = (px or t["px"]) * t["qty"]
        else:
            amt = t["amt"] if t["act"] == "買進" else -t["amt"]
        k = f"{t['date']:%Y/%m/%d}"
        out[k] = out.get(k, 0.0) + amt
    return out


def _write_hist_flows(hxml, sis, flows, col=HIST_FLOW_COL, header=HIST_FLOW_HEADER):
    """16_資產歷史 指定欄整欄重寫(預設 I 淨投入;配息欄傳 col="J")。
    表頭寫 header,每個資料列填該日數值(當天沒有就 0)。
    以買賣紀錄／除權息資料為準每次重算,晚一天登錄也會在下次同步自動更正。

    ⚠ **日期落在歷史表沒有的那天時,累加到「之後最近的一列」**,不可直接丟掉。
      實例:中信金 2891 除息日 2026/07/10,但 16_資產歷史 沒有 07/10 這列(非交易日),
      2,500 元配息原本會憑空消失。交易日同理(補登的成交日可能不在歷史表裡)。
      比歷史表最後一天還晚的(今天剛發生、歷史還沒記到)則留著不寫,下次同步自然會進來。"""

    def put(row_xml, rn, cell_xml):
        row_xml = re.sub(rf'<c r="{col}{rn}"[^>]*?(?:/>|>.*?</c>)', "", row_xml, flags=re.S)
        return row_xml.replace("</row>", cell_xml + "</row>")

    def row_date(row_xml, rn):
        """該列 A 欄的日期(YYYY/MM/DD),取不到回 None。兩種存法都要認:
        16_資產歷史 的 A 欄是 sharedString／inlineStr 字串日期;
        **21_國泰資產歷史 的 A 欄是真日期數值(Excel 序號)**,只有 <v>46330</v>。"""
        a = re.search(rf'<c r="A{rn}"[^>]*?(?:t="s"[^>]*>.*?<v>(\d+)</v>|t="inlineStr"[^>]*>.*?<t>(.*?)</t>)',
                      row_xml, re.S)
        if a:
            return _hist_sort_key(sis[int(a.group(1))] if a.group(1) else a.group(2))
        n = re.search(rf'<c r="A{rn}"(?![^>]*t=")[^>]*>\s*<v>([\d.]+)</v>', row_xml)
        if n:
            d = _EXCEL_EPOCH + _dtmod.timedelta(days=int(float(n.group(1))))
            return d.strftime("%Y/%m/%d")
        return None

    # 先收集歷史表實際有的日期,把對不上的日期併到「之後最近的一列」
    have = []
    for m in re.finditer(r'<row r="(\d+)"[^>]*>.*?</row>', hxml, flags=re.S):
        rn = int(m.group(1))
        if rn == 1:
            continue
        d0 = row_date(m.group(0), rn)
        if d0:
            have.append(d0)
    have_sorted = sorted(set(have))
    merged = {}
    for k, v in (flows or {}).items():
        key = _hist_sort_key(k)
        if key not in have_sorted:
            later = [d for d in have_sorted if d > key]
            if not later:            # 比歷史表最後一天還晚:先不寫,下次同步會涵蓋
                continue
            key = later[0]
        merged[key] = merged.get(key, 0.0) + v
    flows = merged

    def fix(m):
        rn, row = int(m.group(1)), m.group(0)
        if rn == 1:
            return put(row, 1, f'<c r="{col}1" t="inlineStr"><is><t>{header}</t></is></c>')
        d = row_date(row, rn)
        if d is None:
            return row
        st = re.search(rf'<c r="C{rn}" s="(\d+)"', row)
        style = f' s="{st.group(1)}"' if st else ""
        return put(row, rn, f'<c r="{col}{rn}"{style}><v>{flows.get(d, 0.0):.0f}</v></c>')

    return re.sub(r'<row r="(\d+)"[^>]*>.*?</row>', fix, hxml, flags=re.S)


def _rec_default_reason(t):
    """買賣紀錄本身沒有「原因」;只把需要提醒的狀態帶進日誌。"""
    note = t["note"]
    if "【待確認】" in note:
        return note[note.index("【待確認】"):]
    if "員工認股" in note:
        return "員工認股贖回(非一般市場買進)"
    if t["no_fee"]:
        return "原始紀錄未列手續費" if t["act"] == "買進" else "原始紀錄未扣手續費與交易稅"
    return ""


def _clean_log_reason(text):
    """舊日誌原因的清理:同步自動記錄的機器字樣丟掉;2026-10-03 的補費/更正註記已被買賣紀錄的實際金額取代。"""
    t = str(text or "").strip()
    if t.startswith("同步自動記錄"):
        return ""
    if t.startswith(LOG_ORPHAN_TAG):           # 買賣紀錄後來補上了,拿掉警示外框
        t = t[len(LOG_ORPHAN_TAG):].strip().removeprefix("(").removesuffix(")")
    return re.split(r"。?2026-10-03 (?:依 Jimmy 提供|補入手續費)", t)[0].strip()


def read_trade_log(wb):
    """讀目前 11_投資日誌 的資料列(列4起)。"""
    ws = wb[LOG_TAB]
    out = []
    for r in range(4, ws.max_row + 1):
        a = ws.cell(r, 1).value
        if a in (None, ""):
            continue
        d = a.date() if hasattr(a, "date") else _parse_rec_date(a)
        if d is None:
            continue
        g = lambda c: ws.cell(r, c).value
        out.append({"date": d, "label": str(g(2)).strip(), "code": _rec_code(g(2)), "act": str(g(3)).strip(),
                    "qty": float(g(4) or 0), "px": float(g(5) or 0), "amt": float(g(6) or 0),
                    "reason": str(g(7) or "").strip(), "ok": str(g(8) or "").strip()})
    return out


def build_trade_log(records, existing, held_labels, detected=None, prev_date=None, date_str=None,
                    splits=None):
    """以買賣紀錄重建日誌列。
    records: read_trade_records();existing: read_trade_log();held_labels: {代號: 03 的顯示名稱}。
    detected: 本次同步偵測到的股數變動 [{"code","label","act","qty","px","amt"}](px 為含費均價)。
    人寫的 G 原因/H 欄依 (日期, 代號, 買賣) 分組、按順序對回;一筆拆成多筆時,後面幾列寫「(同上)」。
    回傳 (rows, stats)。"""
    import datetime as _dt
    from collections import defaultdict
    since_d = _parse_rec_date(TRADE_LOG_SINCE)
    label_of = lambda code, name: held_labels.get(code) or ("00940" if name == "940" else name)

    old = defaultdict(list)
    missing_old = []
    for e in existing:
        if e["reason"].startswith(LOG_MISSING_TAG):
            missing_old.append(e)
        elif e["date"] >= since_d:
            old[(e["date"], e["code"], e["act"])].append(e)

    rows, rec_keys, used = [], set(), defaultdict(int)
    for t in records:
        key = (t["date"], t["code"], t["act"])
        rec_keys.add(key)
        i = used[key]
        used[key] += 1
        prev = old.get(key, [])
        default = _rec_default_reason(t)
        if i < len(prev):
            reason = _clean_log_reason(prev[i]["reason"]) or default
            ok = prev[i]["ok"] or "—"
        elif prev and len(prev) == 1:     # 舊日誌把多張委託合併成一列 → 拆開後沿用
            first = _clean_log_reason(prev[0]["reason"])
            reason = LOG_SAME if first else default
            ok = prev[0]["ok"] or "—"
        else:
            reason, ok = default, ("⚠" if "【待確認】" in t["note"] else "—")
        if "【待確認】" in t["note"] and "待確認" not in reason:
            reason = f"{default};{reason}" if reason else default
        rows.append({"date": t["date"], "label": label_of(t["code"], t["name"]), "act": t["act"],
                     "qty": t["qty"], "px": t["px"], "amt": t["amt"], "reason": reason, "ok": ok,
                     "_k": (0, t["row"])})

    # 舊日誌有、買賣紀錄卻完全沒有的列:不默默刪掉,保留並標記讓人檢查
    orphans = 0
    for key, lst in old.items():
        if key in rec_keys:
            continue
        for e in lst:
            orphans += 1
            reason = e["reason"] if e["reason"].startswith(LOG_ORPHAN_TAG) else \
                f"{LOG_ORPHAN_TAG}({e['reason']})" if e["reason"] else LOG_ORPHAN_TAG
            rows.append({**e, "reason": reason, "_k": (1, 0)})

    def covered(code, act, d):
        return any(t["code"] == code and t["act"] == act and
                   d - _dt.timedelta(days=14) <= t["date"] <= d + _dt.timedelta(days=3)
                   for t in records)

    # 舊的「買賣紀錄缺」列裡,分割被誤記成的買進:價格 0(成本不變的指紋)＋該代號在列日期往前
    # SPLIT_DETECT_DAYS 天內有分割 → 移除。不交給 covered():那是看附近有沒有同代號買進,
    # 分割永遠不會有對應紀錄,能不能被移除全看運氣。
    def split_artifact(e):
        if e["act"] != "買進" or (e.get("px") or 0) != 0:
            return False
        return any(e["date"] - _dt.timedelta(days=SPLIT_DETECT_DAYS) <= sd <= e["date"]
                   for sd, _ in (splits or {}).get(e["code"], []))
    split_dropped = [e for e in missing_old if split_artifact(e)]
    missing_old = [e for e in missing_old if not split_artifact(e)]

    # 舊的「買賣紀錄缺」列:買賣紀錄補上了就移除,否則保留
    kept_missing = [e for e in missing_old if not covered(e["code"], e["act"], e["date"])]
    for e in kept_missing:
        rows.append({**e, "_k": (2, 0)})

    # 本次偵測:扣掉買賣紀錄在 (上一個歷史日, 本次日期] 已記的淨股數,剩下的才補登
    new_missing = []
    if detected and date_str:
        d_now = _parse_rec_date(date_str)
        d_prev = prev_date or (d_now - _dt.timedelta(days=7))
        for x in detected:
            net = sum((t["qty"] if t["act"] == "買進" else -t["qty"]) for t in records
                      if t["code"] == x["code"] and d_prev < t["date"] <= d_now)
            dq = x["qty"] if x["act"] == "買進" else -x["qty"]
            resid = dq - net
            if abs(resid) < 1:
                continue
            if any(e["code"] == x["code"] and e["date"] == d_now for e in kept_missing):
                continue                   # 同日重跑,已補過
            qty = abs(resid)
            row = {"date": d_now, "label": x["label"], "code": x["code"],
                   "act": "買進" if resid > 0 else "賣出", "qty": qty, "px": x["px"],
                   "amt": round(x["px"] * qty), "ok": "⚠",
                   "reason": f"{LOG_MISSING_TAG}:同步偵測股數變動,價格為含費均價;請補進股票買賣紀錄",
                   "_k": (2, 1)}
            new_missing.append(row)
            rows.append(row)

    rows.sort(key=lambda x: (x["date"], x["_k"]))
    stats = {"records": len(records), "orphans": orphans, "missing_kept": len(kept_missing),
             "missing_new": new_missing, "missing_dropped": len(missing_old) - len(kept_missing),
             "split_dropped": len(split_dropped)}
    return rows, stats


def _write_trade_log(lxml, rows):
    """整張重寫 11_投資日誌 列4以後:資料列依 rows,其後原有資料位置補回空白樣板列,更下面的列原封不動。"""
    import datetime as _dt
    row_re = re.compile(r'<row r="(\d+)"(?:[^>]*/>|[^>]*>.*?</row>)', re.S)
    found = [(int(m.group(1)), m) for m in row_re.finditer(lxml)]
    st = {"A": "75", "B": "42", "C": "42", "D": "23", "E": "22", "F": "23", "G": "42", "H": "42"}
    r4 = next((m.group(0) for n, m in found if n == 4), "")
    st.update({c: s for c, _r, s in re.findall(r'<c r="([A-H])(\d+)" s="(\d+)"', r4)})
    old_last = max([n for n, m in found if n >= 4 and re.search(rf'<c r="A{n}"[^>]*><v>', m.group(0))],
                   default=3)
    keep = {n: m.group(0) for n, m in found if n > old_last}
    inl = lambda c, n, t: f'<c r="{c}{n}" s="{st[c]}" t="inlineStr"><is><t>{escape(t)}</t></is></c>'
    num = lambda c, n, v: f'<c r="{c}{n}" s="{st[c]}"><v>{_xnum(v)}</v></c>'
    out = []
    for i, x in enumerate(rows):
        n = 4 + i
        ser = (x["date"] - _dt.date(1899, 12, 30)).days
        out.append(f'<row r="{n}">' + num("A", n, ser) + inl("B", n, x["label"]) + inl("C", n, x["act"])
                   + num("D", n, x["qty"]) + num("E", n, x["px"]) + num("F", n, x["amt"])
                   + inl("G", n, x["reason"]) + inl("H", n, x["ok"]) + '</row>')
    last_new = 3 + len(rows)
    for n in range(last_new + 1, old_last + 1):          # 舊資料多出來的位置 → 空白樣板列
        out.append(f'<row r="{n}" ht="15.75" customHeight="1"><c r="A{n}" s="{st["A"]}"/>'
                   f'<c r="D{n}" s="{st["D"]}"/><c r="E{n}" s="{st["E"]}"/><c r="F{n}" s="{st["F"]}"/></row>')
    out += [keep[n] for n in sorted(keep) if n > last_new]
    first4 = next((m for n, m in found if n >= 4), None)
    if first4 is None:
        start = end = lxml.index("</sheetData>")
    else:
        start, end = first4.start(), found[-1][1].end()
    new = lxml[:start] + "".join(out) + lxml[end:]
    nums = [int(n) for n in re.findall(r'<row r="(\d+)"', new)]
    assert nums == sorted(set(nums)), f"{LOG_TAB} 列號重複或亂序,中止!"
    return new


def surgical_write(orig_path, out_path, num_cells, str_cells, hist=None, trades=None, log_rows=None,
                   divs=None,
                   flows=None):
    """只重寫 worksheet XML / sharedStrings / workbook.xml(/資產歷史),其餘元件原樣複製。
    num_cells: {ref: 數值或 None}; str_cells: {ref: 文字}; hist: (日期字串, metrics)。"""
    zin = zipfile.ZipFile(orig_path)
    sheet_part = _locate_sheet_part(zin)
    sheet = zin.read(sheet_part).decode("utf-8")
    sst = zin.read("xl/sharedStrings.xml").decode("utf-8")
    wbxml = zin.read("xl/workbook.xml").decode("utf-8")

    for ref, val in num_cells.items():
        sheet = _set_cell(sheet, ref, val)

    # 字串:先在 sharedStrings 找同字,找到沿用索引,否則追加
    sis = [re.sub(r"<[^>]+>", "", s) for s in re.findall(r"<si>(.*?)</si>", sst, re.S)]
    appended = []
    for ref, text in str_cells.items():
        if text in sis:
            idx = sis.index(text)
        else:
            idx = len(sis)
            sis.append(text)
            appended.append(text)
        sheet = _set_cell(sheet, ref, string_idx=idx)
    if appended:
        add = "".join(f"<si><t>{escape(t)}</t></si>" for t in appended)
        sst = sst.replace("</sst>", add + "</sst>")
        m = re.search(r'uniqueCount="(\d+)"', sst)
        if m:
            sst = sst.replace(m.group(0), f'uniqueCount="{int(m.group(1)) + len(appended)}"')

    # 16_資產歷史:凍結/覆寫/附加一列
    hist_part, hist_note = None, None
    if hist is not None:
        date_str, metrics = hist
        hist_part = _locate_sheet_part(zin, HIST_TAB)
        hxml = zin.read(hist_part).decode("utf-8")
        hxml, hist_note = _update_history(hxml, sis, date_str, metrics)
    if flows is not None:                   # 淨投入欄:依買賣紀錄整欄重寫
        if hist_part is None:
            hist_part = _locate_sheet_part(zin, HIST_TAB)
            hxml = zin.read(hist_part).decode("utf-8")
        hxml = _write_hist_flows(hxml, sis, flows)
    if divs is not None:                    # 配息欄:依除權息資料整欄重寫
        if hist_part is None:
            hist_part = _locate_sheet_part(zin, HIST_TAB)
            hxml = zin.read(hist_part).decode("utf-8")
        hxml = _write_hist_flows(hxml, sis, divs, col=HIST_DIV_COL, header=HIST_DIV_HEADER)

    # 11_投資日誌:有 log_rows 就依買賣紀錄整張重建;讀不到買賣紀錄時退回舊行為(只附加偵測到的買賣)
    log_part = None
    if log_rows is not None or trades:
        log_part = _locate_sheet_part(zin, LOG_TAB)
        lxml = zin.read(log_part).decode("utf-8")
        lxml = (_write_trade_log(lxml, log_rows) if log_rows is not None
                else _append_trade_log(lxml, hist[0], trades))

    # 公式快取值已過期 → 開檔強制重算
    if "fullCalcOnLoad" not in wbxml:
        if "<calcPr" in wbxml:
            wbxml = re.sub(r"<calcPr([^>/]*)/>", r'<calcPr\1 fullCalcOnLoad="1"/>', wbxml, count=1)
        else:
            wbxml = wbxml.replace("</workbook>", '<calcPr fullCalcOnLoad="1"/></workbook>')

    repl = {sheet_part: sheet.encode("utf-8"),
            "xl/sharedStrings.xml": sst.encode("utf-8"),
            "xl/workbook.xml": wbxml.encode("utf-8")}
    if hist_part:
        repl[hist_part] = hxml.encode("utf-8")
    if log_part:
        repl[log_part] = lxml.encode("utf-8")
    with zipfile.ZipFile(out_path, "w") as zout:
        for info in zin.infolist():
            data = repl.get(info.filename)
            if data is None:
                data = zin.read(info.filename)
            zout.writestr(info, data, compress_type=info.compress_type)
    zin.close()
    return sheet_part, hist_part, hist_note, log_part


def verify_output(orig_path, out_path, sheet_part, spot_checks, hist_part=None, log_part=None):
    """自檢:元件清單一致、僅預期元件變動、XML 合法、抽查值正確。"""
    from xml.dom import minidom
    za, zb = zipfile.ZipFile(orig_path), zipfile.ZipFile(out_path)
    assert za.namelist() == zb.namelist(), "元件清單與原檔不一致,中止!"
    changed = [n for n in za.namelist() if za.read(n) != zb.read(n)]
    allowed = {sheet_part, "xl/sharedStrings.xml", "xl/workbook.xml"}
    if hist_part:
        allowed.add(hist_part)
    if log_part:
        allowed.add(log_part)
    assert set(changed) <= allowed, f"意外變動元件 {set(changed) - allowed},中止!"
    for n in changed:
        minidom.parseString(zb.read(n))
    za.close(); zb.close()

    wb = openpyxl.load_workbook(out_path, keep_vba=True)   # 只讀,驗證可開
    ws = wb[TARGET_TAB]
    for (row, col), want in spot_checks.items():
        got = ws.cell(row, col).value
        assert got == want, f"抽查失敗 ({row},{col}):{got} != {want}"
    return changed


# 02_每日漲跌 欄寬(A日期 / B~E 金額 / F 金額 / G 報酬率)
DAILY_COLS = ('<cols><col customWidth="1" min="1" max="1" width="11.5"/>'
              '<col customWidth="1" min="2" max="4" width="13.5"/>'
              '<col customWidth="1" min="5" max="6" width="15.0"/>'
              '<col customWidth="1" min="7" max="7" width="11.5"/></cols>')


def _hist_modes(hist):
    """回傳 (flow_mode, div_mode):hist 有沒有淨投入欄(I)／配息欄(J)。

    ⚠ **每日表、報酬日曆、折線圖、長條圖必須共用這一個判斷**,否則會像 2026-11-05
      抓到的那樣悄悄分歧:每日表早就「市值變化−淨投入+配息」,日曆與折線圖卻漏了配息,
      同一天兩個數字不一樣、而且**任何一步都不會失敗**。
      國泰 21_國泰資產歷史 沒有這兩欄,兩者自動為 False、維持舊算法(XML 位元組不變)。"""
    N = len(hist)
    flow = N > 1 and all(len(h) > 4 and h[4] is not None for h in hist[1:])
    # ⚠ div **刻意不依賴 flow**(2026-11-05 改):國泰 21_國泰資產歷史 沒有淨投入欄,
    #   但它可以有配息欄。原本寫成 `flow and ...` 會讓國泰的 div 永遠是 False,
    #   加了配息欄也認列不到。三種組合都要能走:
    #     flow+div = 主帳戶(市值變化−淨投入+配息)
    #     只有 div = 國泰(損益變化+配息)
    #     兩者皆無 = 舊算法(損益變化)
    div = N > 1 and all(len(h) > 5 and h[5] is not None for h in hist[1:])
    return flow, div


def _build_daily_sheetdata(hist, pct_style="11"):
    """⚠ 已棄用(2026-10-01):這是「日期由舊到新、起點列在第3列」的舊版面,而且假設歷史
    資料表也是舊到新。兩個假設現在都不成立,目前沒有任何呼叫端,保留只為對照舊版行為。
    現行版面請用 _build_daily_sheetdata_desc()。

    組 02_每日漲跌 的 <cols>+<sheetData>:公式參照 16_資產歷史,快取一併寫入。
    hist: [(日期, 市值, 成本, 損益), ...](順序＝資產歷史列序,對應歷史列 2,3,4...)。
    欄:A日期 B總市值 C未實現損益 D單日損益漲跌(真實) E淨投入資金(成本變化) F單日市值漲跌 G單日報酬率。
    pct_style: 百分比(0.00%)樣式索引,由呼叫端動態取自 16_資產歷史 報酬率欄(索引會隨 styles 漂移,勿寫死)。"""
    H = f"'{HIST_TAB}'!"
    ST_TITLE, ST_TXT, ST_NUM, ST_PCT = "58", "5", "9", str(pct_style)

    def esc(f):
        return (f.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))

    def cell(ref, s, *, f=None, v=None, is_str=False):
        if f is not None:
            t = ' t="str"' if is_str else ''
            vv = (f'<v>{esc(str(v))}</v>' if (is_str and v is not None)
                  else (f'<v>{v}</v>' if v is not None else ''))
            return f'<c r="{ref}" s="{s}"{t}><f>{esc(f)}</f>{vv}</c>'
        if v is None:
            return f'<c r="{ref}" s="{s}"/>'
        if is_str:
            return f'<c r="{ref}" s="{s}" t="inlineStr"><is><t>{esc(str(v))}</t></is></c>'
        return f'<c r="{ref}" s="{s}"><v>{v}</v></c>'

    rows = ['<row r="1">' + cell("A1", ST_TITLE,
            v="02_每日漲跌｜每日總市值與損益變化", is_str=True) + '</row>']
    hdr = ['日期', '總市值', '未實現損益', '單日損益漲跌(真實)', '淨投入資金', '單日市值漲跌', '單日報酬率']
    rows.append('<row r="2">' + ''.join(
        cell(f"{c}2", ST_TXT, v=h, is_str=True) for c, h in zip("ABCDEFG", hdr)) + '</row>')

    for i, (dt, mv, cost, pl) in enumerate(hist):
        dr = 3 + i          # 每日漲跌列號
        hr = 2 + i          # 對應歷史列號(A日期 B市值 C成本 D損益)
        hrp = hr - 1
        A = f'IF({H}A{hr}="","",{H}A{hr})'
        B = f'IF({H}A{hr}="","",{H}B{hr})'
        C = f'IF({H}A{hr}="","",{H}D{hr})'
        parts = [cell(f"A{dr}", ST_TXT, f=A, v=dt, is_str=True),
                 cell(f"B{dr}", ST_NUM, f=B, v=f"{mv:.0f}"),
                 cell(f"C{dr}", ST_NUM, f=C, v=f"{pl:.0f}")]
        if i == 0:          # 起點列(無前一日):D/E/F/G 改為整欄總計 SUM(x4:x末列)
            if len(hist) > 1:
                # 整欄範圍 x4:x1048576(從第4列到欄底最大列;列數成長自動涵蓋,不寫死末列,
                # 亦不含 D3 故不循環。用明確上界而非 D4:D 開放語法,Excel/Google 皆通用)
                END = 1048576
                sD = sum(hist[k][3] - hist[k - 1][3] for k in range(1, len(hist)))     # Σ損益Δ
                sE = sum(hist[k][2] - hist[k - 1][2] for k in range(1, len(hist)))     # Σ淨投入資金
                sF = sum(hist[k][1] - hist[k - 1][1] for k in range(1, len(hist)))     # Σ市值Δ
                sG = sD / hist[0][1] if hist[0][1] else 0    # 累計報酬率=Σ損益Δ/起始市值(D3/B3)
                parts += [cell(f"D{dr}", ST_NUM, f=f"SUM(D4:D{END})", v=f"{sD:.0f}"),
                          cell(f"E{dr}", ST_NUM, f=f"SUM(E4:E{END})", v=f"{sE:.0f}"),
                          cell(f"F{dr}", ST_NUM, f=f"SUM(F4:F{END})", v=f"{sF:.0f}"),
                          cell(f"G{dr}", ST_PCT, f=f"D{dr}/B{dr}", v=f"{sG:.10g}")]
            else:
                parts += [cell(f"D{dr}", ST_NUM), cell(f"E{dr}", ST_NUM),
                          cell(f"F{dr}", ST_NUM), cell(f"G{dr}", ST_PCT)]
        else:
            pmv, pcost, ppl = hist[i - 1][1], hist[i - 1][2], hist[i - 1][3]
            buy, dmv, dpl = cost - pcost, mv - pmv, pl - ppl
            D = f'IF({H}A{hr}="","",{H}D{hr}-{H}D{hrp})'          # 單日損益漲跌(真實)
            E = f'IF({H}A{hr}="","",{H}C{hr}-{H}C{hrp})'          # 淨投入資金=成本變化
            F = f'IF({H}A{hr}="","",{H}B{hr}-{H}B{hrp})'          # 單日市值漲跌
            G = f'IF(OR({H}A{hr}="",{H}B{hrp}=0),"",({H}D{hr}-{H}D{hrp})/{H}B{hrp})'
            parts += [cell(f"D{dr}", ST_NUM, f=D, v=f"{dpl:.0f}"),
                      cell(f"E{dr}", ST_NUM, f=E, v=f"{buy:.0f}"),
                      cell(f"F{dr}", ST_NUM, f=F, v=f"{dmv:.0f}"),
                      cell(f"G{dr}", ST_PCT, f=G, v=(f"{dpl/pmv:.10g}" if pmv else None))]
        rows.append(f'<row r="{dr}">' + ''.join(parts) + '</row>')
    return DAILY_COLS + '<sheetData>' + ''.join(rows) + '</sheetData>'


def _build_daily_chart_xml(hist):
    """⚠ 已棄用(2026-10-01):搭配舊版 _build_daily_sheetdata 的升冪列序,目前無呼叫端。
    現行版面請用 _build_daily_chart_xml_desc()。

    組 02_每日漲跌 的雙軸折線圖 chart5.xml(自足、快取內嵌、範圍隨歷史成長)。
    hist 同 _build_daily_sheetdata:[(日期,市值,成本,損益),...]。圖只繪每日資料列(i>=1,
    即每日漲跌列4起,跳過起點列3——起點的 D/E/F 是整欄 SUM 總計非當日值,會讓折線爆衝)。
    主軸左:總市值(B)＋未實現損益(C);副軸右:單日損益漲跌(真實,D)。三者量級差百倍,需雙軸。"""
    from xml.sax.saxutils import escape as _esc
    T = TAB = DAILY_TAB
    r0, rlast = 4, len(hist) + 2          # 每日資料列 4..(len+2)
    dates = [hist[i][0] for i in range(1, len(hist))]
    tot   = [hist[i][1] for i in range(1, len(hist))]                 # B 總市值
    pnl   = [hist[i][3] for i in range(1, len(hist))]                 # C 未實現損益(損益)
    dpl   = [hist[i][3] - hist[i - 1][3] for i in range(1, len(hist))]  # D 單日損益漲跌(真實,排除買賣)

    def numc(vals, fmt="General"):
        pts = "".join(f'<c:pt idx="{i}"><c:v>{v:.0f}</c:v></c:pt>' for i, v in enumerate(vals))
        return (f'<c:numCache><c:formatCode>{fmt}</c:formatCode>'
                f'<c:ptCount val="{len(vals)}"/>{pts}</c:numCache>')

    def strc(vals):
        pts = "".join(f'<c:pt idx="{i}"><c:v>{_esc(str(v))}</c:v></c:pt>' for i, v in enumerate(vals))
        return f'<c:strCache><c:ptCount val="{len(vals)}"/>{pts}</c:strCache>'

    catf = f"'{T}'!$A${r0}:$A${rlast}"
    CAT = f'<c:cat><c:strRef><c:f>{_esc(catf)}</c:f>{strc(dates)}</c:strRef></c:cat>'

    def ser(idx, name_cell, name_txt, col, vals, rgb):
        txf = f"'{T}'!${name_cell}$2"
        valf = f"'{T}'!${col}${r0}:${col}${rlast}"
        return (f'<c:ser><c:idx val="{idx}"/><c:order val="{idx}"/>'
                f'<c:tx><c:strRef><c:f>{_esc(txf)}</c:f>'
                f'<c:strCache><c:ptCount val="1"/><c:pt idx="0"><c:v>{_esc(name_txt)}</c:v></c:pt></c:strCache>'
                f'</c:strRef></c:tx>'
                f'<c:spPr><a:ln w="28575"><a:solidFill><a:srgbClr val="{rgb}"/></a:solidFill></a:ln></c:spPr>'
                f'<c:marker><c:symbol val="circle"/><c:size val="5"/>'
                f'<c:spPr><a:solidFill><a:srgbClr val="{rgb}"/></a:solidFill></c:spPr></c:marker>'
                f'{CAT}<c:val><c:numRef><c:f>{_esc(valf)}</c:f>{numc(vals)}</c:numRef></c:val>'
                f'<c:smooth val="0"/></c:ser>')

    AXC1, AXV1, AXV2, AXC2 = 111111111, 222222222, 333333333, 444444444
    line1 = (f'<c:lineChart><c:grouping val="standard"/><c:varyColors val="0"/>'
             + ser(0, "B", "總市值", "B", tot, "2E75B6")
             + ser(1, "C", "未實現損益", "C", pnl, "548235")
             + f'<c:marker val="1"/><c:axId val="{AXC1}"/><c:axId val="{AXV1}"/></c:lineChart>')
    line2 = (f'<c:lineChart><c:grouping val="standard"/><c:varyColors val="0"/>'
             + ser(2, "D", "單日損益漲跌(真實)", "D", dpl, "ED7D31")
             + f'<c:marker val="1"/><c:axId val="{AXC2}"/><c:axId val="{AXV2}"/></c:lineChart>')
    catAx1 = (f'<c:catAx><c:axId val="{AXC1}"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
              f'<c:delete val="0"/><c:axPos val="b"/>'
              f'<c:txPr><a:bodyPr rot="-2700000" vert="horz"/><a:lstStyle/>'
              f'<a:p><a:pPr><a:defRPr sz="800"/></a:pPr><a:endParaRPr lang="zh-TW"/></a:p></c:txPr>'
              f'<c:crossAx val="{AXV1}"/><c:crosses val="autoZero"/><c:auto val="1"/>'
              f'<c:lblAlgn val="ctr"/><c:lblOffset val="100"/><c:noMultiLvlLbl val="0"/></c:catAx>')
    valAx1 = (f'<c:valAx><c:axId val="{AXV1}"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
              f'<c:delete val="0"/><c:axPos val="l"/><c:majorGridlines/>'
              f'<c:title><c:tx><c:rich><a:bodyPr rot="-5400000" vert="horz"/><a:lstStyle/>'
              f'<a:p><a:pPr><a:defRPr sz="900"/></a:pPr><a:r><a:rPr lang="zh-TW" sz="900"/>'
              f'<a:t>總市值 / 未實現損益</a:t></a:r></a:p></c:rich></c:tx><c:overlay val="0"/></c:title>'
              f'<c:numFmt formatCode="#,##0" sourceLinked="0"/><c:majorTickMark val="out"/>'
              f'<c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
              f'<c:crossAx val="{AXC1}"/><c:crosses val="autoZero"/><c:crossBetween val="between"/></c:valAx>')
    valAx2 = (f'<c:valAx><c:axId val="{AXV2}"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
              f'<c:delete val="0"/><c:axPos val="r"/>'
              f'<c:title><c:tx><c:rich><a:bodyPr rot="-5400000" vert="horz"/><a:lstStyle/>'
              f'<a:p><a:pPr><a:defRPr sz="900"/></a:pPr><a:r><a:rPr lang="zh-TW" sz="900"/>'
              f'<a:t>單日損益漲跌(真實)</a:t></a:r></a:p></c:rich></c:tx><c:overlay val="0"/></c:title>'
              f'<c:numFmt formatCode="#,##0" sourceLinked="0"/><c:majorTickMark val="out"/>'
              f'<c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
              f'<c:crossAx val="{AXC2}"/><c:crosses val="max"/><c:crossBetween val="between"/></c:valAx>')
    catAx2 = (f'<c:catAx><c:axId val="{AXC2}"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
              f'<c:delete val="1"/><c:axPos val="b"/>'
              f'<c:crossAx val="{AXV2}"/><c:crosses val="autoZero"/><c:auto val="1"/>'
              f'<c:lblAlgn val="ctr"/><c:lblOffset val="100"/><c:noMultiLvlLbl val="0"/></c:catAx>')
    title = ('<c:title><c:tx><c:rich><a:bodyPr/><a:lstStyle/>'
             '<a:p><a:pPr><a:defRPr sz="1200" b="1"/></a:pPr>'
             '<a:r><a:rPr lang="zh-TW" sz="1200" b="1"/><a:t>每日總市值與損益走勢</a:t></a:r></a:p>'
             '</c:rich></c:tx><c:overlay val="0"/></c:title>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<c:roundedCorners val="0"/><c:chart>'
            + title + '<c:autoTitleDeleted val="0"/><c:plotArea><c:layout/>'
            + line1 + line2 + catAx1 + valAx1 + valAx2 + catAx2
            + '</c:plotArea><c:legend><c:legendPos val="b"/><c:overlay val="0"/></c:legend>'
            '<c:plotVisOnly val="1"/><c:dispBlanksAs val="gap"/></c:chart></c:chartSpace>')


def _build_daily_sheetdata_desc(hist, pct_style, title_row=1, txt_style="5",
                               div_col=None):
    """跟 _build_daily_sheetdata 欄位定義完全一樣,但日期由新到舊排序(最新在最上面)。
    「加總列」(最早一天,沒有前一天可比,整欄總計=累計報酬率)固定釘在表頭正下方(agg_row),
    逐日資料從 agg_row 下一列(data_start)開始,一樣新到舊排序,每天新資料插進 data_start,
    把既有逐日列往下推,加總列本身位置不變(2026-08-28 Jimmy 要求,加總列比較像「合計」,
    釘在最上面比放在表格最後一列直覺)。SUM 用固定範圍(data_start~data_end,不能用開放式
    上界)。title_row:標題列列號,由呼叫端決定要放第幾列(報酬日曆可能搬到這個表格上面)。
    txt_style:A欄日期/表頭文字用的樣式(預設 "5",呼叫端可傳明確白底黑字的安全版本,
    避免手機暗色主題下「無填色」+主題相對字色看不到文字)。
    最早一天(orig_idx=0)的原始 A/B/C 值另外獨立放在表格最後一列(base_row,緊接在最舊
    逐日列下面),D/E/F/G 留空(沒有前一天可比);agg_row 的 A 改成「累計」說明文字,
    B/C 改成參照最新一天(data_start)的總市值/損益(2026-08-29 Jimmy 要求)。
    回傳(sheetData 內容,不含 <row> 外的 <sheetData> 包裝, dict(title_row,header_row,
    agg_row,data_start,data_end,base_row))。data_start/data_end 只涵蓋逐日列(不含加總列
    跟 base_row),呼叫端要把加總列/base_row 也套用同一套字色/格式修正時,請額外處理。"""
    H = f"'{HIST_TAB}'!"
    ST_TITLE, ST_TXT, ST_NUM, ST_PCT = "58", str(txt_style), "9", str(pct_style)
    N = len(hist)
    # 有淨投入欄(16_資產歷史 I 欄)時:單日損益＝市值變化−淨投入、淨投入資金＝I 欄;
    # 沒有(國泰 21_國泰資產歷史)時維持舊算法:損益變化／成本變化
    # 配息欄(J):有才把配息算進單日損益。除息當天股價扣掉股息、市值變少,但配息現金
    # 不在市值裡,不加回來的話除息會被誤記成虧損。判斷集中在 _hist_modes(),
    # 日曆與折線圖共用同一個,避免口徑分歧。
    flow_mode, div_mode = _hist_modes(hist)
    # div_col:配息欄的欄名。主帳戶 16_資產歷史 是 J;國泰 21_國泰資產歷史 只有 A~E,
    # 配息欄接在 F。不給就用主帳戶的預設。
    FL, DV = HIST_FLOW_COL, (div_col or HIST_DIV_COL)
    # 歷史資料表(16_資產歷史／21_國泰資產歷史)自 2026-10-01 起也改成「新到舊」儲存:
    # 列2 = 最新一天、列 N+1 = 最早一天。hist 這個 list 本身仍維持「舊到新」
    # (hist[0]=最早),只有「換算成歷史表列號」這一步要倒過來,其餘邏輯完全不動。
    def hrow(idx):
        """hist 的第 idx 筆(0=最早)對應歷史資料表的列號。"""
        return 2 + (N - 1 - idx)

    header_row = title_row + 1
    agg_row = header_row + 1
    data_start = agg_row + 1
    data_end = data_start + N - 2   # N-1 筆逐日列;N==1 時 data_end < data_start(空範圍)

    def esc(f):
        return (f.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))

    def cell(ref, s, *, f=None, v=None, is_str=False):
        if f is not None:
            t = ' t="str"' if is_str else ''
            vv = (f'<v>{esc(str(v))}</v>' if (is_str and v is not None)
                  else (f'<v>{v}</v>' if v is not None else ''))
            return f'<c r="{ref}" s="{s}"{t}><f>{esc(f)}</f>{vv}</c>'
        if v is None:
            return f'<c r="{ref}" s="{s}"/>'
        if is_str:
            return f'<c r="{ref}" s="{s}" t="inlineStr"><is><t>{esc(str(v))}</t></is></c>'
        return f'<c r="{ref}" s="{s}"><v>{v}</v></c>'

    rows = [f'<row r="{title_row}">' + cell(f"A{title_row}", ST_TITLE,
            v="02_每日漲跌｜每日總市值與損益變化", is_str=True) + '</row>']
    hdr = ['日期', '總市值', '未實現損益', '單日損益漲跌(真實)', '淨投入資金', '單日市值漲跌', '單日報酬率']
    rows.append(f'<row r="{header_row}">' + ''.join(
        cell(f"{c}{header_row}", ST_TXT, v=h, is_str=True) for c, h in zip("ABCDEFG", hdr)) + '</row>')

    # 加總列(agg_row,累計統計):固定釘在表頭正下方。A 欄「累計」說明文字。
    # B/C 改成「歷史新高」:逐日列範圍(data_start~data_end,即表格 B25:B67 這種樣式)裡
    # 總市值/未實現損益的最大值,而不是單純鏡射最新一天的數字(2026-09-02 Jimmy 要求)。
    # 範圍用動態算出的 data_start/data_end,不寫死列號,表格每天長一列時公式自動涵蓋新增列。
    # D/E/F 整欄加總逐日列(data_start~data_end,加總列不在這個範圍內,不用再排除自己)。
    # (2026-08-29 Jimmy 要求)
    # 2026-08-29 Jimmy 改成更精簡的「累計YY/MM至今」格式(手動示範過,例:2026/07/01→累計26/07至今)
    A0 = f"累計{hist[0][0][2:4]}/{hist[0][0][5:7]}至今"
    if N > 1:
        maxB = max(hist[j][1] for j in range(1, N))
        maxC = max(hist[j][3] for j in range(1, N))
        agg_parts = [cell(f"A{agg_row}", ST_TXT, v=A0, is_str=True),
                     cell(f"B{agg_row}", ST_NUM, f=f"MAX(B{data_start}:B{data_end})", v=f"{maxB:.0f}"),
                     cell(f"C{agg_row}", ST_NUM, f=f"MAX(C{data_start}:C{data_end})", v=f"{maxC:.0f}")]
    else:
        # 只有 base_row、還沒有任何逐日列時,MAX 範圍會反向(data_end<data_start),
        # 退回鏡射最新一天的舊行為,避免產生無效公式
        agg_parts = [cell(f"A{agg_row}", ST_TXT, v=A0, is_str=True),
                     cell(f"B{agg_row}", ST_NUM, f=f"B{data_start}", v=f"{hist[-1][1]:.0f}"),
                     cell(f"C{agg_row}", ST_NUM, f=f"C{data_start}", v=f"{hist[-1][3]:.0f}")]
    if N > 1:
        if flow_mode:
            sD = sum(hist[j][1] - hist[j - 1][1] - hist[j][4]
                     + (hist[j][5] if div_mode else 0) for j in range(1, N))
            sE = sum(hist[j][4] for j in range(1, N))
        else:
            sD = sum(hist[j][3] - hist[j - 1][3] for j in range(1, N))
            sE = sum(hist[j][2] - hist[j - 1][2] for j in range(1, N))
        sF = sum(hist[j][1] - hist[j - 1][1] for j in range(1, N))
        # G 欄的公式是 D{agg}/B{agg},而 B{agg} 是「歷史新高市值」(MAX),不是最早那天的
        # 市值。快取值要跟公式用同一個分母,否則試算表重算前/後會顯示兩個不同的數字
        # (2026-10-01 抓到:國泰帳戶快取成 540%,Google Sheets 重算後才變回正確的 21.7%)
        sG = sD / maxB if maxB else 0
        agg_parts += [cell(f"D{agg_row}", ST_NUM, f=f"SUM(D{data_start}:D{data_end})", v=f"{sD:.0f}"),
                      cell(f"E{agg_row}", ST_NUM, f=f"SUM(E{data_start}:E{data_end})", v=f"{sE:.0f}"),
                      cell(f"F{agg_row}", ST_NUM, f=f"SUM(F{data_start}:F{data_end})", v=f"{sF:.0f}"),
                      cell(f"G{agg_row}", ST_PCT, f=f"D{agg_row}/B{agg_row}", v=f"{sG:.10g}")]
    else:
        agg_parts += [cell(f"D{agg_row}", ST_NUM), cell(f"E{agg_row}", ST_NUM),
                      cell(f"F{agg_row}", ST_NUM), cell(f"G{agg_row}", ST_PCT)]
    rows.append(f'<row r="{agg_row}">' + ''.join(agg_parts) + '</row>')

    # 逐日列(orig_idx 1..N-1,新到舊):data_start 是最新一天,往下遞減到最舊的逐日列
    for k in range(max(N - 1, 0)):
        dr = data_start + k
        orig_idx = (N - 1) - k
        hr = hrow(orig_idx)        # 歷史資料表對應列號(新到舊:最新在列2)
        hrp = hrow(orig_idx - 1)    # 前一天在「下面」一列
        dt, mv, cost, pl = hist[orig_idx][:4]
        A = f'IF({H}A{hr}="","",{H}A{hr})'
        B = f'IF({H}A{hr}="","",{H}B{hr})'
        C = f'IF({H}A{hr}="","",{H}D{hr})'
        pmv, pcost, ppl = hist[orig_idx - 1][1], hist[orig_idx - 1][2], hist[orig_idx - 1][3]
        buy, dmv, dpl = cost - pcost, mv - pmv, pl - ppl
        D = f'IF({H}A{hr}="","",{H}D{hr}-{H}D{hrp})'
        E = f'IF({H}A{hr}="","",{H}C{hr}-{H}C{hrp})'
        F = f'IF({H}A{hr}="","",{H}B{hr}-{H}B{hrp})'
        G = f'IF(OR({H}A{hr}="",{H}B{hrp}=0),"",({H}D{hr}-{H}D{hrp})/{H}B{hrp})'
        if flow_mode:
            buy = hist[orig_idx][4]
            dpl = dmv - buy
            core = f'{H}B{hr}-{H}B{hrp}-{H}{FL}{hr}'
            if div_mode:                       # 單日損益＝市值變化−淨投入+配息
                div = hist[orig_idx][5]
                dpl += div
                core += f'+{H}{DV}{hr}'
            D = f'IF({H}A{hr}="","",{core})'
            E = f'IF({H}A{hr}="","",{H}{FL}{hr})'
            G = f'IF(OR({H}A{hr}="",{H}B{hrp}=0),"",({core})/{H}B{hrp})'
        elif div_mode:
            # 國泰:沒有淨投入欄,但有配息欄 → 單日損益＝損益變化 ＋ 配息。
            # 除息當天持股市值被扣掉股息,而配息現金不在市值裡,不加回來就記成虧損。
            div = hist[orig_idx][5]
            dpl += div
            core = f'{H}D{hr}-{H}D{hrp}+{H}{DV}{hr}'
            D = f'IF({H}A{hr}="","",{core})'
            G = f'IF(OR({H}A{hr}="",{H}B{hrp}=0),"",({core})/{H}B{hrp})'
        parts = [cell(f"A{dr}", ST_TXT, f=A, v=dt, is_str=True),
                 cell(f"B{dr}", ST_NUM, f=B, v=f"{mv:.0f}"),
                 cell(f"C{dr}", ST_NUM, f=C, v=f"{pl:.0f}"),
                 cell(f"D{dr}", ST_NUM, f=D, v=f"{dpl:.0f}"),
                 cell(f"E{dr}", ST_NUM, f=E, v=f"{buy:.0f}"),
                 cell(f"F{dr}", ST_NUM, f=F, v=f"{dmv:.0f}"),
                 cell(f"G{dr}", ST_PCT, f=G, v=(f"{dpl/pmv:.10g}" if pmv else None))]
        rows.append(f'<row r="{dr}">' + ''.join(parts) + '</row>')

    # base_row:最早一天(orig_idx=0)的原始資料,搬回它自己單獨一列(緊接在最舊逐日列下面),
    # D/E/F/G 留空(沒有前一天可比)。(2026-08-29 Jimmy 要求把 7/1 原始資料放回列表最底)
    base_row = data_end + 1
    dt0, mv0, cost0, pl0 = hist[0][:4]
    h0 = hrow(0)               # 最早一天:歷史表改新到舊後,它落在最後一列
    A0f = f'IF({H}A{h0}="","",{H}A{h0})'
    B0f = f'IF({H}A{h0}="","",{H}B{h0})'
    C0f = f'IF({H}A{h0}="","",{H}D{h0})'
    base_parts = [cell(f"A{base_row}", ST_TXT, f=A0f, v=dt0, is_str=True),
                  cell(f"B{base_row}", ST_NUM, f=B0f, v=f"{mv0:.0f}"),
                  cell(f"C{base_row}", ST_NUM, f=C0f, v=f"{pl0:.0f}"),
                  cell(f"D{base_row}", ST_NUM), cell(f"E{base_row}", ST_NUM),
                  cell(f"F{base_row}", ST_NUM), cell(f"G{base_row}", ST_PCT)]
    rows.append(f'<row r="{base_row}">' + ''.join(base_parts) + '</row>')

    return "".join(rows), dict(title_row=title_row, header_row=header_row, agg_row=agg_row,
                                data_start=data_start, data_end=data_end, base_row=base_row)


def _irr(bmv, emv, flows, days):
    """期間金額加權報酬率(MWR＝IRR)。以二分法解 r:

        BMV x (1+r) + Σ Fi x (1+r)^((T-ti)/T) = EMV

    bmv/emv:期初、期末市值;flows:[(ti, Fi)] ti＝距期初第幾天、Fi＝淨外部現金流
    (買進扣款 − 賣出實收 − 配息;配息是錢離開股票部位,算流出);days:期間總天數 T。
    與 TWR 的差別:TWR 把每段報酬等權連乘、忽略金額,MWR 則讓「投入較多錢的時段」
    佔較大權重,所以會把「加碼時機好不好」算進來。
    解不出來(資金流過大導致無實根、或期初為 0)回 None,呼叫端留白——
    寧可留白也不要給一個看似精確的錯數字。"""
    if days <= 0 or bmv <= 0:
        return None

    def npv(r):
        v = bmv * (1 + r)
        for t, f in flows:
            e = (days - t) / days
            base = 1 + r
            v += f * (base ** e if base > 0 else 0)
        return v - emv

    lo, hi = -0.9999, 10.0
    flo, fhi = npv(lo), npv(hi)
    if flo * fhi > 0:                     # 區間內沒有變號,無解
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        fm = npv(mid)
        if abs(fm) < 1e-6:
            return mid
        if flo * fm <= 0:
            hi, fhi = mid, fm
        else:
            lo, flo = mid, fm
    return (lo + hi) / 2


def _monthly_pnl(hist):
    """由 hist(舊到新,每筆 (日期, 市值, 成本, 損益[, 淨投入]))彙總「每月損益」。

    單日損益口徑必須與 02_每日漲跌 D 欄**完全一致**,否則月表加總對不上表格:
      有淨投入欄(16_資產歷史 I 欄) → 市值變化 − 淨投入
      沒有(國泰 21_國泰資產歷史)   → 損益(未實現)變化
    判斷方式照抄 _build_daily_sheetdata_desc 的 flow_mode,兩邊要一起改。

    ⚠ 最早一天(hist[0])沒有前一天可比,**不計入任何月份**——與每日表把它獨立放在
      base_row、D~G 留空的處理一致。所以第一個月是「部分月份」(從第二天算起)。

    月報酬率分母＝該月第一個資料日的**前一天**市值(＝上月月末市值,跨月銜接),
    與每日 G 欄同口徑。表格是新到舊排序,所以**分母就是下一列的「月末市值」**,
    使用者可以直接在表上對帳(2026-10-10 Jimmy 要求把欄位從月初市值改成月末市值,
    理由:月初市值已含當月第一天漲跌、不是分母,擺在表上反而讓人以為對不上)。
    另算 **TWR(時間加權報酬)**:把當月每日報酬連乘(逐日 r＝當日損益÷前一日市值,
    與每日 G 欄同一條式子),再減 1。與「月損益÷上月月末市值」的差別在於**資金投入的時點**
    ——月中大額加碼時,簡單報酬率拿月初資本當分母會失真(例:2026/07 加碼 283 萬後才回檔),
    TWR 不受金流時點影響,是比較「操作績效」的正確口徑。
    另算 **MWR(金額加權報酬率,即 IRR)**:把每筆現金流依「距期初天數」加權求解,
    **會把加碼時機算進去**。TWR 答「選股配置做得好不好」、MWR 答「考慮進出時機後
    這筆錢的報酬如何」,兩者並列才完整。解不出來時留白。
    回傳 [(y, m, pnl, flow, mv_end, ret, twr, div, mwr), ...] **由新到舊**。
    """
    N = len(hist)
    if N < 2:
        return []
    # 淨投入欄的判斷與每日表／日曆共用 _hist_modes(),避免又多一套寫法。
    # ⚠ 配息則刻意**逐日**取值(下面的 div),比 _hist_modes 的 div_mode 寬鬆:
    #   月彙總即使只有部分日子有 J 欄也該把那幾天算進去,不像單日損益需要全表同口徑。
    flow_mode = _hist_modes(hist)[0]
    out = []          # 由舊到新累積,最後反轉
    for j in range(1, N):
        dt = str(hist[j][0]).replace("-", "/")
        y, m = int(dt[0:4]), int(dt[5:7])
        mv, prev_mv = hist[j][1], hist[j - 1][1]
        if flow_mode:
            flow = hist[j][4]
            div = hist[j][5] if (len(hist[j]) > 5 and hist[j][5] is not None) else 0.0
            pnl = mv - prev_mv - flow + div          # 與每日表 D 欄同式(含配息)
        else:
            # 沒有淨投入欄(國泰):用損益變化,但**若有配息欄仍要把配息加回來**
            # (2026-11-05;原本這裡寫死 div = 0.0,國泰加了配息欄也認列不到)
            flow = hist[j][2] - hist[j - 1][2]
            div = hist[j][5] if (len(hist[j]) > 5 and hist[j][5] is not None) else 0.0
            pnl = hist[j][3] - hist[j - 1][3] + div
        day_r = (pnl / prev_mv) if prev_mv else 0.0      # 與每日 G 欄同一條式子
        d_cur = _parse_rec_date(_hist_sort_key(hist[j][0]))
        d_prv = _parse_rec_date(_hist_sort_key(hist[j - 1][0]))
        net_f = flow - div          # MWR 用的外部現金流:配息是錢離開股票部位,算流出
        if out and out[-1][0] == y and out[-1][1] == m:
            e = out[-1]
            fl = e[9] + ([((d_cur - e[8]).days, net_f)] if net_f else [])
            out[-1] = (y, m, e[2] + pnl, e[3] + flow, mv, e[5], e[6] * (1 + day_r),
                       e[7] + div, e[8], fl, d_cur)
        else:
            # 6:報酬率分母 7:TWR累乘 8:配息 9:期初日 10:現金流清單 11:期末日
            fl = [((d_cur - d_prv).days, net_f)] if net_f else []
            out.append((y, m, pnl, flow, mv, prev_mv, 1 + day_r, div, d_prv, fl, d_cur))
    res = []
    for (y, m, pnl, flow, mv_end, base, twr_f, dv, d0, fl, d1) in reversed(out):
        mwr = _irr(base, mv_end, fl, (d1 - d0).days) if (d0 and d1) else None
        res.append((y, m, pnl, flow, mv_end, (pnl / base if base else 0), twr_f - 1, dv, mwr))
    return res


# 月損益表:放在「每日總市值與損益走勢」折線圖正下方。折線圖浮在 I 欄(col=8,0-indexed),
# 所以這張表也從 I 欄開始;列號由折線圖底部動態算出,圖變高/每日表位移都會自動跟著走。
MONTHLY_COL0 = 8            # I 欄(0-indexed),與折線圖同欄
MONTHLY_GAP = 0             # 與折線圖底部之間空幾列(2026-12-12 Jimmy 指定:資料列從第 51 列起,
                            # 即標題緊接在圖下方的第 49 列;原為 2)
# 折線圖的內容指紋。⚠ 不可用「單日損益漲跌(真實)」:每張月份長條圖的數列名稱也是它
#   (_build_calendar_bar_chart_xml),_find_chart_by_marker 回傳「第一個」命中的圖,
#   誰排第一取決於 drawing rels 的順序——Google 重新存檔後順序變了,於是量到的是長條圖
#   (19 列)而非折線圖(27 列),月損益表被排進圖底下;折線圖本身也不再被重畫(2026-12-12 發現,
#   02 的圖停在 $A$244、資料已到 252)。標題字串只出現在折線圖,在 02/03 各僅一張。
LINE_CHART_MARKER = "每日總市值與損益走勢"
EMU_PER_POINT = 12700       # OOXML:1pt = 12700 EMU


def _chart_row_span(drawing_xml, rid, row_height_pt=15.0):
    """量出 rId=rid 的圖表在預設列高下佔幾列(無條件進位)。
    oneCellAnchor 的 <xdr:ext cy="..."> 是 EMU 高度,換算成列數才能把表格排在圖下方。
    找不到該錨點或 ext 時回傳 None,呼叫端自行決定退路(不要猜一個數字硬排)。"""
    m = re.search(rf'<xdr:oneCellAnchor>(?:(?!</xdr:oneCellAnchor>).)*?'
                  rf'<c:chart[^>]*r:id="{rid}"/>.*?</xdr:oneCellAnchor>', drawing_xml, re.S)
    if not m:
        return None
    ext = re.search(r'<xdr:ext[^>]*cy="(\d+)"', m.group(0))
    if not ext:
        return None
    per_row = row_height_pt * EMU_PER_POINT
    return int(-(-int(ext.group(1)) // per_row)) if per_row else None


# 月損益表的對照基準:0050 自己的月報酬(**價格報酬,不含息**)。
# 為什麼不含息:16_資產歷史 的市值＝Σ股數×收盤價,除息當天市值會掉、配息現金不在市值裡,
# 淨投入也只含買賣交割——所以組合這邊本來就是價格報酬。基準也用價格報酬才對等。
BENCHMARK_CODE = "0050"
# 分割還原:分割**之前**的收盤價要除以比例,才跟分割後同一個尺度。
# 與「股價試算/股票分割」分頁同一組事實,日後 0050 再分割要在這裡加一列。
BENCHMARK_SPLITS = {"0050": [("2025/06/18", 4)]}


def _benchmark_monthly_returns(months, code=BENCHMARK_CODE):
    """算 code 在 months 這些月份的月報酬,**預設含息(總報酬)**。months: [(y, m), ...]。

    月報酬 = (月末收盤 ＋ 當月除息金額) ÷ 上月末收盤 − 1
    ——即「配息在除息當月再投入」的總報酬指數作法,各月連乘後自動複利。

    回傳 **({(y, m): 報酬率}, basis)**;basis 是口徑字串,會寫進表頭:
      "含息" = 價格與配息都取到;"價格" = 配息抓不到,退回純價格報酬。
    ⚠ **口徑一定要回報給呼叫端,不可靜默退回**:組合 TWR 已認列配息,
      拿不含息的基準去比會讓超額虛高——2026 YTD 實測差 **2.44pp**,
      表上的「超額 +0.61pp」同口徑其實是 **−1.83pp**(已落後 0050)。
    需要多抓「最早月份的前一個月」當分母。抓不到價格就回 ({}, "價格"),呼叫端留白。
    ⚠ 對外部 API 失敗一律寬容(回空字典、呼叫端留白):這支會跑在每日排程裡,
      不能因為 TWSE 抖一下就讓整批同步失敗(與 _refresh_lev2 同樣的原則)。"""
    import datetime as _dt
    import twse_hist as _th
    if not months:
        return {}
    need = set(months)
    y0, m0 = min(months)
    need.add((y0 - 1, 12) if m0 == 1 else (y0, m0 - 1))
    splits = [(_dt.date(*map(int, d.split("/"))), r) for d, r in BENCHMARK_SPLITS.get(code, [])]
    last = {}
    try:
        for (y, m) in sorted(need):
            cl = _th.month_closes(code, y, m)
            if not cl:
                return {}
            d = max(cl)
            px = cl[d]
            for sd, ratio in splits:
                if d < sd:
                    px /= ratio
            last[(y, m)] = px
    except Exception as e:
        print(f"⚠ 取 {code} 月報酬失敗({e}),月損益表的基準欄留白")
        return {}, "價格"

    # 配息:只取 months 涵蓋的月份(那個「只當分母的前一個月」的配息屬於更早期間,不計入)。
    # ⚠ twse_hist.dividends() 內部把例外吞掉、抓不到回空 list,**與「真的沒配息」無法區分**。
    #   所以這裡直接看「全市場除息筆數」當 API 存活證據:台股任何一個月都有股票除息,
    #   全市場 0 筆就一定是 API 失敗 → 標示為「價格」口徑,不要假裝自己含息。
    divs, saw_market = {}, False
    y1, m1 = min(months)
    y2, m2 = max(months)
    d_start = _dt.date(y1, m1, 1)
    d_end = _dt.date(y2, m2, _calendar_mod.monthrange(y2, m2)[1])
    try:
        seg = d_start
        while seg <= d_end:                       # 跨年分段,與 twse_hist.dividends 同作法
            seg_end = min(_dt.date(seg.year, 12, 31), d_end)
            rows = _th._fetch_exright(seg, seg_end)
            if rows:
                saw_market = True
            for dt, c, kind, val in rows:
                # ⚠ 「息」的比對會一併納入「權息」。0050 是 ETF、不發股票股利,所以安全;
                #   若日後把基準換成個股,權息的「權值+息值」混有股票股利,需另外處理。
                if c != code or "息" not in str(kind):
                    continue
                amt = float(val)
                for sd, ratio in splits:          # 分割前的每股配息要同步換算,與價格同一套
                    if dt < sd:
                        amt /= ratio
                divs[(dt.year, dt.month)] = divs.get((dt.year, dt.month), 0.0) + amt
            seg = _dt.date(seg.year + 1, 1, 1)
    except Exception as e:
        print(f"⚠ 取 {code} 配息失敗({e}),基準欄退回價格報酬(不含息)")
        divs, saw_market = {}, False
    basis = "含息" if saw_market else "價格"
    if not saw_market:
        print(f"⚠ {code} 配息查無資料(全市場除息也是空的,應為 API 異常),"
              f"基準欄退回價格報酬;超額會因此虛高,表頭已標示口徑")

    out = {}
    for (y, m) in months:
        prev = (y - 1, 12) if m == 1 else (y, m - 1)
        if prev in last and last[prev]:
            out[(y, m)] = (last[(y, m)] + divs.get((y, m), 0.0)) / last[prev] - 1
    return out, basis


def _mwr_flows(hist):
    """MWR(IRR)用的外部現金流 [(距期初天數, 金額), ...]。

    金流定義與 _monthly_pnl() 的 net_f **必須一致**,否則各月 MWR 與合計 MWR 會是兩套口徑:
      有淨投入欄(主帳戶) → 用淨投入;沒有(國泰 21_國泰資產歷史)→ 用**持有成本變化**
      (加碼會讓成本增加,所以它就是該期間的資金投入)。
      配息一律算**流出**(錢離開股票部位)。
    """
    flow_mode, _ = _hist_modes(hist)
    if len(hist) < 2:
        return []
    d0 = _parse_rec_date(_hist_sort_key(hist[0][0]))
    out = []
    for j in range(1, len(hist)):
        flow = hist[j][4] if flow_mode else (hist[j][2] - hist[j - 1][2])
        div = hist[j][5] if (len(hist[j]) > 5 and hist[j][5] is not None) else 0.0
        nf = (flow or 0) - div
        if nf:
            out.append(((_parse_rec_date(_hist_sort_key(hist[j][0])) - d0).days, nf))
    return out


def _build_monthly_pnl_cells(months, start_row, styles, col0=MONTHLY_COL0, bench=None,
                             mwr_all=None, bench_basis="含息"):
    """組「月損益」表的儲存格,回傳 {列號: 該列要補的 <c> 字串} 與 (first_row, last_row)。

    欄位(自 col0 起 7 欄,預設 I~O):
      月份 / 月末市值 / 月損益 / 配息 / 淨投入 / 月報酬率 / TWR / MWR / 0050當月。
    TWR 忽略金額、答「選股配置好不好」;MWR(IRR)依金額與時點加權、答「考慮加碼時機後
    這筆錢的報酬」。跟 0050 比要用 TWR(0050 沒有資金進出問題)。
    「月損益」**已含配息**(除息日認列),「配息」欄單獨列出讓它可被稽核。
    「月報酬率」是簡單報酬(月損益÷上月月末市值),月中大額加碼會失真;
    「TWR」逐日連乘、不受金流時點影響,兩欄並列才看得出哪個月的差距是資金時點造成的。
    「0050含息」是 0050 自己的月報酬,**含息(配息於除息當月再投入)**,抓不到時整欄留白。
    ⚠ 表頭的後綴就是口徑:正常是「0050含息」,配息抓不到會退成「0050價格」。
      **看到「價格」就知道那天的超額是虛高的**(組合 TWR 含配息,基準不含,2026 差 2.44pp)。
    表格新到舊,所以**每列報酬率的分母就是下一列的「月末市值」**,可直接在表上對帳;
    同時 **本列月末 = 下一列月末 + 本列月損益 + 本列淨投入 − 本列配息** 也成立。
    ⚠ **那個「− 配息」不可省**:月損益已含配息,但配息現金**不在市值裡**,
      所以還原市值變化時要把它扣回去。2026-11-05 驗算時先照舊註解(沒有減配息)對帳,
      11 月那列就差了 1,380 ——**數字是對的,錯的是這行註解**。
    months 由 _monthly_pnl() 來,已是新到舊。最後補一列「合計」,其金額應等於每日表
    加總列的 D 欄——兩邊同一套口徑,對不上就是哪邊算錯了,可當線上自我驗算。
    全部寫死為數值(不寫公式):資料源是 16_資產歷史 的逐日列,要用公式得寫一長串
    SUMPRODUCT 依年月篩選,每月還要換範圍;這張表每次 --full 都整張重建,寫值即可。
    """
    def cl(i):
        """0-indexed 欄號 -> 欄名(只會用到 I~L,但照規矩處理進位)。"""
        s = ""
        n = i
        while True:
            s = chr(ord("A") + n % 26) + s
            n = n // 26 - 1
            if n < 0:
                break
        return s

    ST_TITLE, ST_TXT, ST_NUM, ST_PCT = (styles["title"], styles["txt"],
                                        styles["num"], styles["pct"])

    def cell(ref, s, *, v=None, is_str=False):
        if v is None:
            return f'<c r="{ref}" s="{s}"/>'
        if is_str:
            return (f'<c r="{ref}" s="{s}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>')
        return f'<c r="{ref}" s="{s}"><v>{v}</v></c>'

    C = [cl(col0 + k) for k in range(9)]
    bench = bench or {}
    out = {}
    r = start_row
    out[r] = cell(f"{C[0]}{r}", ST_TITLE, v="月損益", is_str=True)
    r += 1
    out[r] = "".join(cell(f"{c}{r}", ST_TXT, v=h, is_str=True)
                     for c, h in zip(C, ["月份", "月末市值", "月損益", "配息", "淨投入",
                                         "月報酬率", "TWR", "MWR", f"{BENCHMARK_CODE}{bench_basis}"]))
    for (y, m, pnl, flow, mv_end, ret, twr, dv, mwr) in months:
        r += 1
        b = bench.get((y, m))
        out[r] = (cell(f"{C[0]}{r}", ST_TXT, v=f"{y}/{m:02d}", is_str=True)
                  + cell(f"{C[1]}{r}", ST_NUM, v=f"{mv_end:.0f}")
                  + cell(f"{C[2]}{r}", ST_NUM, v=f"{pnl:.0f}")
                  + cell(f"{C[3]}{r}", ST_NUM, v=f"{dv:.0f}")
                  + cell(f"{C[4]}{r}", ST_NUM, v=f"{flow:.0f}")
                  + cell(f"{C[5]}{r}", ST_PCT, v=f"{ret:.10g}")
                  + cell(f"{C[6]}{r}", ST_PCT, v=f"{twr:.10g}")
                  + cell(f"{C[7]}{r}", ST_PCT, v=(None if mwr is None else f"{mwr:.10g}"))
                  + cell(f"{C[8]}{r}", ST_PCT, v=(None if b is None else f"{b:.10g}")))
    if months:
        # 合計列:月末市值不可加總(是時點值不是流量),留空
        r += 1
        # 報酬率欄位一律用**連乘**求期間累積,不可相加(加總會高估);
        # 0050 欄若有任一月缺值就留白,免得拿不完整的期間跟組合比
        twr_all = 1.0
        for x in months:
            twr_all *= (1 + x[6])
        bs = [bench.get((x[0], x[1])) for x in months]
        b_all = None
        if bs and all(v is not None for v in bs):
            b_all = 1.0
            for v in bs:
                b_all *= (1 + v)
            b_all -= 1
        out[r] = (cell(f"{C[0]}{r}", ST_TXT, v="合計", is_str=True)
                  + cell(f"{C[1]}{r}", ST_NUM)
                  + cell(f"{C[2]}{r}", ST_NUM, v=f"{sum(x[2] for x in months):.0f}")
                  + cell(f"{C[3]}{r}", ST_NUM, v=f"{sum(x[7] for x in months):.0f}")
                  + cell(f"{C[4]}{r}", ST_NUM, v=f"{sum(x[3] for x in months):.0f}")
                  + cell(f"{C[5]}{r}", ST_PCT)
                  + cell(f"{C[6]}{r}", ST_PCT, v=f"{twr_all - 1:.10g}")
                  + cell(f"{C[7]}{r}", ST_PCT, v=(None if mwr_all is None else f"{mwr_all:.10g}"))
                  + cell(f"{C[8]}{r}", ST_PCT, v=(None if b_all is None else f"{b_all:.10g}")))
    return out, (start_row, r)


def _merge_cells_into_sheetdata(sheetdata, cells_by_row):
    """把 {列號: <c>…} 併進既有 sheetData。

    ⚠ 前提:要補的欄位一律在該列既有欄位的**右邊**(本用途是 I~L,既有只到 G),
      所以直接接在 </row> 之前就符合 OOXML「同列儲存格欄號必須遞增」的規範。
      若日後要插在中間欄位,必須改成依欄號排序插入,不能沿用這個捷徑。
    該列不存在就新建,並插到第一個列號比它大的 <row> 前面(維持列號遞增)。"""
    spans = [(int(m.group(1)), m.start(), m.end())
             for m in re.finditer(r'<row r="(\d+)"(?:[^>]*/>|[^>]*>.*?</row>)', sheetdata, re.S)]
    existing = {n: (s, e) for n, s, e in spans}
    edits = []          # (插入位置, 要插入的字串, 取代長度)
    for n in sorted(cells_by_row):
        cells = cells_by_row[n]
        if n in existing:
            s, e = existing[n]
            blk = sheetdata[s:e]
            if blk.endswith("/>"):          # 自閉合空列 <row r="N"/> → 展開成一般列
                new = blk[:-2] + ">" + cells + "</row>"
            else:
                new = blk[:-len("</row>")] + cells + "</row>"
            edits.append((s, new, e - s))
        else:
            nxt = next((st for num, st, _ in spans if num > n), len(sheetdata))
            edits.append((nxt, f'<row r="{n}">{cells}</row>', 0))
    for pos, text, ln in sorted(edits, key=lambda t: -t[0]):
        sheetdata = sheetdata[:pos] + text + sheetdata[pos + ln:]
    nums = [int(x) for x in re.findall(r'<row r="(\d+)"', sheetdata)]
    assert nums == sorted(set(nums)), "月損益表併入後列號重複或亂序,中止!"
    return sheetdata


def _build_daily_chart_xml_desc(hist, tab, header_row, data_start, data_end):
    """跟 _build_daily_chart_xml 邏輯一致(雙軸折線圖:總市值/未實現損益/單日損益漲跌),但配合
    _build_daily_sheetdata_desc 的新列序(由新到舊):資料範圍是 data_start..data_end,兩者
    傳進來時已經是純逐日列範圍(加總列另外釘在表頭正下方,不在這個範圍內,不用再排除)。
    類別軸方向反轉(maxMin),讓圖表視覺上仍是「左舊右新」,讀圖習慣不受表格列序反轉影響。"""
    from xml.sax.saxutils import escape as _esc
    T = tab
    N = len(hist)
    order = list(range(N - 1, 0, -1))     # orig_idx 由新到舊,對應 row data_start..data_end
    r0, rlast = data_start, data_end
    dates = [hist[idx][0] for idx in order]
    tot   = [hist[idx][1] for idx in order]
    pnl   = [hist[idx][3] for idx in order]
    _flow_m, _div_m = _hist_modes(hist)
    if _flow_m:                           # 與表格 D 欄同口徑(含配息)
        dpl = [hist[idx][1] - hist[idx - 1][1] - hist[idx][4]
               + (hist[idx][5] if _div_m else 0) for idx in order]
    else:
        dpl = [hist[idx][3] - hist[idx - 1][3] for idx in order]

    def numc(vals, fmt="General"):
        pts = "".join(f'<c:pt idx="{i}"><c:v>{v:.0f}</c:v></c:pt>' for i, v in enumerate(vals))
        return (f'<c:numCache><c:formatCode>{fmt}</c:formatCode>'
                f'<c:ptCount val="{len(vals)}"/>{pts}</c:numCache>')

    def strc(vals):
        pts = "".join(f'<c:pt idx="{i}"><c:v>{_esc(str(v))}</c:v></c:pt>' for i, v in enumerate(vals))
        return f'<c:strCache><c:ptCount val="{len(vals)}"/>{pts}</c:strCache>'

    catf = f"'{T}'!$A${r0}:$A${rlast}"
    CAT = f'<c:cat><c:strRef><c:f>{_esc(catf)}</c:f>{strc(dates)}</c:strRef></c:cat>'

    def ser(idx, name_cell, name_txt, col, vals, rgb):
        txf = f"'{T}'!${name_cell}${header_row}"
        valf = f"'{T}'!${col}${r0}:${col}${rlast}"
        return (f'<c:ser><c:idx val="{idx}"/><c:order val="{idx}"/>'
                f'<c:tx><c:strRef><c:f>{_esc(txf)}</c:f>'
                f'<c:strCache><c:ptCount val="1"/><c:pt idx="0"><c:v>{_esc(name_txt)}</c:v></c:pt></c:strCache>'
                f'</c:strRef></c:tx>'
                f'<c:spPr><a:ln w="28575"><a:solidFill><a:srgbClr val="{rgb}"/></a:solidFill></a:ln></c:spPr>'
                f'<c:marker><c:symbol val="circle"/><c:size val="5"/>'
                f'<c:spPr><a:solidFill><a:srgbClr val="{rgb}"/></a:solidFill></c:spPr></c:marker>'
                f'{CAT}<c:val><c:numRef><c:f>{_esc(valf)}</c:f>{numc(vals)}</c:numRef></c:val>'
                f'<c:smooth val="0"/></c:ser>')

    AXC1, AXV1, AXV2, AXC2 = 111111111, 222222222, 333333333, 444444444
    line1 = (f'<c:lineChart><c:grouping val="standard"/><c:varyColors val="0"/>'
             + ser(0, "B", "總市值", "B", tot, "2E75B6")
             + ser(1, "C", "未實現損益", "C", pnl, "548235")
             + f'<c:marker val="1"/><c:axId val="{AXC1}"/><c:axId val="{AXV1}"/></c:lineChart>')
    line2 = (f'<c:lineChart><c:grouping val="standard"/><c:varyColors val="0"/>'
             + ser(2, "D", "單日損益漲跌(真實)", "D", dpl, "ED7D31")
             + f'<c:marker val="1"/><c:axId val="{AXC2}"/><c:axId val="{AXV2}"/></c:lineChart>')
    catAx1 = (f'<c:catAx><c:axId val="{AXC1}"/><c:scaling><c:orientation val="maxMin"/></c:scaling>'
              f'<c:delete val="0"/><c:axPos val="b"/>'
              f'<c:txPr><a:bodyPr rot="-2700000" vert="horz"/><a:lstStyle/>'
              f'<a:p><a:pPr><a:defRPr sz="800"/></a:pPr><a:endParaRPr lang="zh-TW"/></a:p></c:txPr>'
              f'<c:crossAx val="{AXV1}"/><c:crosses val="autoZero"/><c:auto val="1"/>'
              f'<c:lblAlgn val="ctr"/><c:lblOffset val="100"/><c:noMultiLvlLbl val="0"/></c:catAx>')
    valAx1 = (f'<c:valAx><c:axId val="{AXV1}"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
              f'<c:delete val="0"/><c:axPos val="l"/><c:majorGridlines/>'
              f'<c:title><c:tx><c:rich><a:bodyPr rot="-5400000" vert="horz"/><a:lstStyle/>'
              f'<a:p><a:pPr><a:defRPr sz="900"/></a:pPr><a:r><a:rPr lang="zh-TW" sz="900"/>'
              f'<a:t>總市值 / 未實現損益</a:t></a:r></a:p></c:rich></c:tx><c:overlay val="0"/></c:title>'
              f'<c:numFmt formatCode="#,##0" sourceLinked="0"/><c:majorTickMark val="out"/>'
              f'<c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
              f'<c:crossAx val="{AXC1}"/><c:crosses val="autoZero"/><c:crossBetween val="between"/></c:valAx>')
    valAx2 = (f'<c:valAx><c:axId val="{AXV2}"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
              f'<c:delete val="0"/><c:axPos val="r"/>'
              f'<c:title><c:tx><c:rich><a:bodyPr rot="-5400000" vert="horz"/><a:lstStyle/>'
              f'<a:p><a:pPr><a:defRPr sz="900"/></a:pPr><a:r><a:rPr lang="zh-TW" sz="900"/>'
              f'<a:t>單日損益漲跌(真實)</a:t></a:r></a:p></c:rich></c:tx><c:overlay val="0"/></c:title>'
              f'<c:numFmt formatCode="#,##0" sourceLinked="0"/><c:majorTickMark val="out"/>'
              f'<c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
              f'<c:crossAx val="{AXC2}"/><c:crosses val="max"/><c:crossBetween val="between"/></c:valAx>')
    catAx2 = (f'<c:catAx><c:axId val="{AXC2}"/><c:scaling><c:orientation val="maxMin"/></c:scaling>'
              f'<c:delete val="1"/><c:axPos val="b"/>'
              f'<c:crossAx val="{AXV2}"/><c:crosses val="autoZero"/><c:auto val="1"/>'
              f'<c:lblAlgn val="ctr"/><c:lblOffset val="100"/><c:noMultiLvlLbl val="0"/></c:catAx>')
    title = ('<c:title><c:tx><c:rich><a:bodyPr/><a:lstStyle/>'
             '<a:p><a:pPr><a:defRPr sz="1200" b="1"/></a:pPr>'
             '<a:r><a:rPr lang="zh-TW" sz="1200" b="1"/><a:t>每日總市值與損益走勢</a:t></a:r></a:p>'
             '</c:rich></c:tx><c:overlay val="0"/></c:title>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<c:roundedCorners val="0"/><c:chart>'
            + title + '<c:autoTitleDeleted val="0"/><c:plotArea><c:layout/>'
            + line1 + line2 + catAx1 + valAx1 + valAx2 + catAx2
            + '</c:plotArea><c:legend><c:legendPos val="b"/><c:overlay val="0"/></c:legend>'
            '<c:plotVisOnly val="1"/><c:dispBlanksAs val="gap"/></c:chart></c:chartSpace>')


def _month_seq_desc(hist_rows):
    """回傳(年,月)由新到舊的序列,涵蓋 hist_rows 全部月份。如果最早那筆資料不是從 1 號開始
    (通常是帳戶剛開戶、只有月中幾天零碎資料),排除那個月,避免產生一份幾乎全空的月曆;
    如果最早資料剛好是從 1 號開始(完整月),則保留,不會平白少算一個月。"""
    # 日期分隔符號容錯:16_資產歷史 存文字("2026/07/01")、21_國泰資產歷史 存真日期
    # (openpyxl 讀回來是 "2026-01-30"),兩種都要吃得下
    dates = [datetime.strptime(_hist_sort_key(r[0]), "%Y/%m/%d").date() for r in hist_rows]
    if not dates:
        return []
    latest, earliest = max(dates), min(dates)
    y, m = latest.year, latest.month
    seq = []
    while True:
        seq.append((y, m))
        if (y, m) == (earliest.year, earliest.month):
            break
        y, m = _prev_month(y, m)
    if earliest.day != 1 and len(seq) > 1:
        seq.pop()
    return seq


# ========================= 02_每日漲跌:報酬日曆(月曆熱力圖+長條圖) =========================
def _prev_month(year, month):
    """回傳(year,month)的上一個月,跨年正確處理(1月的上月=去年12月)。"""
    return (year - 1, 12) if month == 1 else (year, month - 1)


def _month_calendar_grid(hist, year=None, month=None):
    """依 hist(同 _build_daily_sheetdata 的 [(日期,市值,成本,損益),...],對應16_資產歷史全歷史列序)
    算出月曆結構。year/month 不給時預設抓 hist 最後一筆資料所在年月(不是系統當前日期,避免假日/
    收盤延遲資料誤判);呼叫端可明確指定其他月份(例如上個月),資料源仍是同一份全歷史 hist。
    回傳 dict(year,month,weeks(固定6週,每週=dict(days=[{day,amt,pct}|None ×5],week_amt,week_pct)),
    month_amt,month_pct,all_days([(date,amt|None),...]只含本月工作日,供長條圖用));hist 為空回傳 None。"""
    if not hist:
        return None
    by_date = {datetime.strptime(dt, "%Y/%m/%d").date(): i for i, (dt, *_r) in enumerate(hist)}
    if year is None or month is None:
        last_date = datetime.strptime(hist[-1][0], "%Y/%m/%d").date()
        year, month = last_date.year, last_date.month

    _flow_m, _div_m = _hist_modes(hist)

    def day_value(d):
        idx = by_date.get(d)
        if idx is None or idx == 0:
            return None, None
        pmv = hist[idx - 1][1]
        if _flow_m:                        # 有淨投入:市值變化 − 淨投入 + 配息(與每日表 D 欄同口徑)
            amt = (hist[idx][1] - pmv - hist[idx][4]
                   + (hist[idx][5] if _div_m else 0))
        else:                              # 國泰等沒有淨投入欄:損益變化(有配息欄就加回配息)
            amt = (hist[idx][3] - hist[idx - 1][3]
                   + (hist[idx][5] if _div_m else 0))
        return amt, (amt / pmv if pmv else None)

    weeks, all_days = [], []
    for week_dates in _calendar_mod.Calendar(firstweekday=0).monthdatescalendar(year, month):
        wdays, amts, base_idx = [], [], None
        for d in week_dates[:5]:
            if d.month != month or d.year != year:
                wdays.append(None)
                continue
            amt, pct = day_value(d)
            wdays.append({"day": d.day, "amt": amt, "pct": pct})
            all_days.append((d, amt))
            if amt is not None:
                amts.append(amt)
                if base_idx is None:
                    base_idx = by_date[d] - 1
        week_amt = sum(amts) if amts else None
        week_pct = (week_amt / hist[base_idx][1]) if (amts and hist[base_idx][1]) else None
        weeks.append({"days": wdays, "week_amt": week_amt, "week_pct": week_pct})
    while len(weeks) < 6:      # 固定6週骨架,讓長條圖錨點計算方式不隨月份週數變動
        weeks.append({"days": [None] * 5, "week_amt": None, "week_pct": None})

    month_amts = [a for _, a in all_days if a is not None]
    month_amt = sum(month_amts) if month_amts else None
    first_idx = next((by_date[d] - 1 for d, a in all_days if a is not None), None)
    month_pct = (month_amt / hist[first_idx][1]
                 if (month_amt is not None and first_idx is not None and hist[first_idx][1]) else None)
    return dict(year=year, month=month, weeks=weeks, month_amt=month_amt, month_pct=month_pct,
                all_days=all_days)


CAL_GRID_COLOR = "FFD1D5DB"           # 上月(次要)報酬日曆格線:細灰
CAL_GRID_COLOR_CURRENT = "FF000000"   # 本月(主要)報酬日曆格線:黑色(2026-08-22 Jimmy 要求加強本月可視性)
CAL_AMT_FMT = "#,##0"                 # 報酬日曆金額格數字格式:千分位(2026-09-30 Jimmy 要求,負值顯示 -1,234)
# 報酬日曆標題列(「YYYY年M月報酬日曆」那格,A:C 合併)的配色。2026-10-03 由純黃 FFFF00＋黑字改成這組:
#   FFF3C4 淡琥珀(亮度 0.893) + 1E3A8A 深藍(黃的補色) → 對比度 9.3:1,WCAG AAA。
# ⚠ 「更淡」反而更刺眼的反直覺點:純黃亮度已 0.928,再往白走(如 FFF8E1 為 0.938)在 iPhone
#   暗色主題下會變成更亮的白斑。所以這裡是**降飽和、略降亮度**,不是單純提高明度。
#   兩色都明確指定,暗色主題不會改寫(暗色只影響沒設顏色的儲存格),故亮/暗模式外觀一致。
CAL_TITLE_FILL = "FFFFF3C4"
CAL_TITLE_FONT = "FF1E3A8A"
CAL_TITLE_SIZE = 12        # 標題字級(原沿用內文的 10);2026-10-03 Jimmy 要求稍微放大


def _ensure_calendar_border(styles_xml, color=CAL_GRID_COLOR):
    """確保 xl/styles.xml 的 <borders> 有一組「四邊細框線(指定顏色)」,append-only、冪等(已存在
    就重用索引,不重複新增)。回傳 (styles_xml_可能不變, border_id)。"""
    target = (f'<border><left style="thin"><color rgb="{color}"/></left>'
              f'<right style="thin"><color rgb="{color}"/></right>'
              f'<top style="thin"><color rgb="{color}"/></top>'
              f'<bottom style="thin"><color rgb="{color}"/></bottom><diagonal/></border>')
    m = re.search(r'(<borders count=")(\d+)(">)(.*?)(</borders>)', styles_xml, re.S)
    count, body = int(m.group(2)), m.group(4)
    borders = re.findall(r'<border\b[^>]*/>|<border\b[^>]*>.*?</border>', body, re.S)
    for i, b in enumerate(borders):
        if b == target:
            return styles_xml, i
    new_xml = (styles_xml[:m.start()] + f'<borders count="{count + 1}">' + body + target
               + '</borders>' + styles_xml[m.end():])
    return new_xml, count


def _ensure_bordered_style(styles_xml, base_id, border_id):
    """複製 cellXfs[base_id] 的字型/填色/數字格式/對齊,只把 borderId 換成 border_id,append-only、
    冪等(styles.xml 裡已有一模一樣的 xf 就直接重用該索引,不重複新增)。
    回傳 (styles_xml_可能不變, 帶框線版本的新索引)。"""
    m = re.search(r'(<cellXfs count=")(\d+)(">)(.*?)(</cellXfs>)', styles_xml, re.S)
    count, body = int(m.group(2)), m.group(4)
    xfs = re.findall(r'<xf\b[^>]*/>|<xf\b[^>]*>.*?</xf>', body, re.S)
    base = xfs[base_id]
    target = re.sub(r'borderId="\d+"', f'borderId="{border_id}"', base)
    if 'applyBorder=' not in target:
        target = target.replace('<xf ', '<xf applyBorder="1" ', 1)
    for i, xf in enumerate(xfs):
        if xf == target:
            return styles_xml, i
    new_xml = (styles_xml[:m.start()] + f'<cellXfs count="{count + 1}">' + body + target
               + '</cellXfs>' + styles_xml[m.end():])
    return new_xml, count


def _ensure_calendar_grid_styles(styles_xml, base_ids, color=CAL_GRID_COLOR):
    """確保報酬日曆用的「帶格線」樣式版本都存在(指定顏色框線 + 每個 base_id 各一組帶框 cellXfs),
    全部 append-only、冪等。base_ids: 需要帶框版本的既有樣式索引 dict(如 {"title":58,"txt":5,
    "num":9,"pct":pct_style})。回傳 (styles_xml_可能不變, {角色名: 帶框樣式索引})。"""
    styles_xml, border_id = _ensure_calendar_border(styles_xml, color)
    style_map = {}
    for role, bid in base_ids.items():
        styles_xml, new_id = _ensure_bordered_style(styles_xml, bid, border_id)
        style_map[role] = new_id
    return styles_xml, style_map


def _build_calendar_rows(cal, start_row, style_map):
    """組月曆熱力圖的 <row> XML(標題+星期表頭+固定6週×3列)、mergeCells、conditionalFormatting。
    顏色直接複用 xl/styles.xml 既有 dxfId 4(粗體紅字+淺紅底,正值)/dxfId 0(粗體綠字+淺綠底,負值)。
    每格都加細灰框線(方便肉眼分隔,見 _ensure_calendar_grid_styles),樣式索引由呼叫端傳入的
    style_map(角色名→帶框樣式索引,由 _ensure_calendar_grid_styles 動態產生)決定,不寫死。
    start_row: 標題列列號(呼叫端傳「現有資料最後列+2」,中間留一列緩衝)。
    回傳 (rows_xml, merge_xml, condfmt_xml, last_row)。"""
    ST_TITLE, ST_TXT, ST_NUM, ST_PCT = (str(style_map["title"]), str(style_map["txt"]),
                                         str(style_map["num"]), str(style_map["pct"]))
    cols = "ABCDE"

    def esc(s):
        return (str(s).replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))

    def cell(ref, s, v=None, is_str=False):
        if v is None:
            return f'<c r="{ref}" s="{s}"/>'
        if is_str:
            return f'<c r="{ref}" s="{s}" t="inlineStr"><is><t>{esc(v)}</t></is></c>'
        return f'<c r="{ref}" s="{s}"><v>{v}</v></c>'

    title_row, header_row = start_row, start_row + 1
    rows = [f'<row r="{title_row}">'
            + cell(f"A{title_row}", ST_TITLE,
                   # 2026-10-03 Jimmy 指定格式:月份補零,例「2026/09_報酬日曆」
                   f"{cal['year']}/{cal['month']:02d}_報酬日曆", is_str=True)
            + cell(f"D{title_row}", ST_TXT, "月損益", is_str=True)
            + cell(f"E{title_row}", ST_NUM, f"{cal['month_amt']:.0f}" if cal["month_amt"] is not None else None)
            + cell(f"F{title_row}", ST_PCT, f"{cal['month_pct']:.10g}" if cal["month_pct"] is not None else None)
            + '</row>',
            f'<row r="{header_row}">'
            + ''.join(cell(f"{c}{header_row}", ST_TXT, h, is_str=True)
                      for c, h in zip(cols, ["一", "二", "三", "四", "五"]))
            + cell(f"F{header_row}", ST_TXT, "週損益", is_str=True) + '</row>']

    for w, week in enumerate(cal["weeks"]):
        date_row = start_row + 2 + 3 * w
        amt_row, pct_row = date_row + 1, date_row + 2
        date_parts, amt_parts, pct_parts = [], [], []
        for c, day in zip(cols, week["days"]):
            if day is None:
                date_parts.append(cell(f"{c}{date_row}", ST_TXT))
                amt_parts.append(cell(f"{c}{amt_row}", ST_NUM))
                pct_parts.append(cell(f"{c}{pct_row}", ST_PCT))
            else:
                date_parts.append(cell(f"{c}{date_row}", ST_TXT, day["day"]))
                amt_parts.append(cell(f"{c}{amt_row}", ST_NUM,
                                       f"{day['amt']:.0f}" if day["amt"] is not None else None))
                pct_parts.append(cell(f"{c}{pct_row}", ST_PCT,
                                       f"{day['pct']:.10g}" if day["pct"] is not None else None))
        amt_parts.append(cell(f"F{amt_row}", ST_NUM,
                               f"{week['week_amt']:.0f}" if week["week_amt"] is not None else None))
        pct_parts.append(cell(f"F{pct_row}", ST_PCT,
                               f"{week['week_pct']:.10g}" if week["week_pct"] is not None else None))
        rows.append(f'<row r="{date_row}">' + ''.join(date_parts) + '</row>')
        rows.append(f'<row r="{amt_row}">' + ''.join(amt_parts) + '</row>')
        rows.append(f'<row r="{pct_row}">' + ''.join(pct_parts) + '</row>')

    last_row = start_row + 2 + 3 * len(cal["weeks"]) - 1
    # 只回傳裸的 <mergeCell/>(不含外層 <mergeCells> 包裝):OOXML 一張分頁只能有一個 <mergeCells>
    # 元素,多個月曆區塊要合併進同一個 <mergeCells count="N"> 裡,由呼叫端負責組裝
    merge_cell_xml = f'<mergeCell ref="A{title_row}:C{title_row}"/>'

    sqref_parts = [f"E{title_row}", f"F{title_row}"]
    for w in range(len(cal["weeks"])):
        amt_row = start_row + 3 + 3 * w
        sqref_parts += [f"A{amt_row}:F{amt_row}", f"A{amt_row + 1}:F{amt_row + 1}"]
    condfmt_xml = (f'<conditionalFormatting sqref="{" ".join(sqref_parts)}">'
                   '<cfRule type="cellIs" dxfId="4" priority="1" operator="greaterThan"><formula>0</formula></cfRule>'
                   '<cfRule type="cellIs" dxfId="0" priority="2" operator="lessThan"><formula>0</formula></cfRule>'
                   '</conditionalFormatting>')
    return "".join(rows), merge_cell_xml, condfmt_xml, last_row


def _build_calendar_bar_chart_xml(cal, marker="本月逐日損益(長條圖)", tab=None, start_row=None):
    """依 _month_calendar_grid() 的 all_days,組逐日損益(D欄口徑)長條圖。正值紅色長條、負值綠色
    長條(逐點 c:dPt 上色,沿用第3節同一組色碼);無資料日(未來日/休市)直接不輸出對應 <c:pt>,長條圖
    自然出現缺口。marker 是固定不隨月份變動的「欄位」標識字串(例如「本月」/「上月」),供
    _find_chart_by_marker 動態辨識這張圖屬於哪個欄位用,顯示在圖表標題上,同一欄位每次呼叫都要傳
    相同 marker,不可隨實際月份改變(否則下次找不到既有圖表,會誤判成需要 bootstrap 新增)。
    tab/start_row:資料改用「多區域儲存格參照」(numRef/strRef,c:f 用括號逗號連接6週的日期列/金額
    列範圍)直接指向月曆表格自己的儲存格,而非早期版本用的 numLit/strLit 純字面資料——2026-08-22
    實測發現 numLit/strLit 版本在 Jimmy 用真正 Excel 開檔後會被判定不完整而整張圖被拿掉(既有折線圖
    因為是 numRef/strRef 接真實儲存格範圍,同一次開檔完全沒事,足以佐證);改真實參照後 Excel 才會
    正常辨識並保留此圖表。"""
    from xml.sax.saxutils import escape as _esc
    days = cal["all_days"]
    cats = [f"{d.month:02d}/{d.day:02d}" for d, _ in days]
    vals = [a for _, a in days]

    date_rows = [start_row + 2 + 3 * w for w in range(len(cal["weeks"]))]
    amt_rows = [r + 1 for r in date_rows]
    cat_f = "(" + ",".join(f"'{tab}'!$A${r}:$E${r}" for r in date_rows) + ")"
    val_f = "(" + ",".join(f"'{tab}'!$A${r}:$E${r}" for r in amt_rows) + ")"

    cat_pts = "".join(f'<c:pt idx="{i}"><c:v>{_esc(c)}</c:v></c:pt>' for i, c in enumerate(cats))
    val_pts = "".join(f'<c:pt idx="{i}"><c:v>{v:.0f}</c:v></c:pt>'
                       for i, v in enumerate(vals) if v is not None)
    dpts = "".join(
        f'<c:dPt><c:idx val="{i}"/><c:invertIfNegative val="0"/><c:bubble3D val="0"/>'
        f'<c:spPr><a:solidFill><a:srgbClr val="{"E11D48" if v > 0 else "059669"}"/></a:solidFill></c:spPr></c:dPt>'
        for i, v in enumerate(vals) if v is not None)

    AXC, AXV = 555555555, 666666666
    ser = (f'<c:ser><c:idx val="0"/><c:order val="0"/><c:tx><c:v>單日損益漲跌(真實)</c:v></c:tx>'
           f'{dpts}<c:cat><c:strRef><c:f>{_esc(cat_f)}</c:f>'
           f'<c:strCache><c:ptCount val="{len(cats)}"/>{cat_pts}</c:strCache></c:strRef></c:cat>'
           f'<c:val><c:numRef><c:f>{_esc(val_f)}</c:f><c:numCache><c:formatCode>#,##0</c:formatCode>'
           f'<c:ptCount val="{len(vals)}"/>{val_pts}</c:numCache></c:numRef></c:val></c:ser>')
    bar = (f'<c:barChart><c:barDir val="col"/><c:grouping val="clustered"/><c:varyColors val="1"/>'
           f'{ser}<c:gapWidth val="50"/><c:axId val="{AXC}"/><c:axId val="{AXV}"/></c:barChart>')
    catAx = (f'<c:catAx><c:axId val="{AXC}"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
             f'<c:delete val="0"/><c:axPos val="b"/>'
             f'<c:txPr><a:bodyPr rot="-2700000" vert="horz"/><a:lstStyle/>'
             f'<a:p><a:pPr><a:defRPr sz="700"/></a:pPr><a:endParaRPr lang="zh-TW"/></a:p></c:txPr>'
             f'<c:crossAx val="{AXV}"/><c:crosses val="autoZero"/><c:auto val="1"/>'
             f'<c:lblAlgn val="ctr"/><c:lblOffset val="100"/><c:noMultiLvlLbl val="0"/></c:catAx>')
    valAx = (f'<c:valAx><c:axId val="{AXV}"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
             f'<c:delete val="0"/><c:axPos val="l"/><c:majorGridlines/>'
             f'<c:numFmt formatCode="#,##0" sourceLinked="0"/><c:majorTickMark val="out"/>'
             f'<c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
             f'<c:crossAx val="{AXC}"/><c:crosses val="autoZero"/><c:crossBetween val="between"/></c:valAx>')
    title_xml = ('<c:title><c:tx><c:rich><a:bodyPr/><a:lstStyle/>'
                 '<a:p><a:pPr><a:defRPr sz="1200" b="1"/></a:pPr>'
                 f'<a:r><a:rPr lang="zh-TW" sz="1200" b="1"/><a:t>{_esc(marker)}</a:t></a:r></a:p>'
                 '</c:rich></c:tx><c:overlay val="0"/></c:title>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<c:roundedCorners val="0"/><c:chart>' + title_xml
            + '<c:autoTitleDeleted val="0"/><c:plotArea><c:layout/>' + bar + catAx + valAx
            + '</c:plotArea><c:plotVisOnly val="1"/><c:dispBlanksAs val="gap"/></c:chart></c:chartSpace>')


BAR_CHART_ANCHOR_COL = 7   # H欄(0-indexed);長條圖左上角固定對齊在該月報酬日曆的標題列
                            # (2026-08-27 Jimmy 要求,連同 03_國泰漲跌 一起套用)


def _build_bar_chart_anchor_xml(rid, from_row, col=BAR_CHART_ANCHOR_COL):
    """組長條圖首次(bootstrap)加入 drawing3.xml 用的 oneCellAnchor 區塊。(col, from_row) 皆
    0-indexed,呼叫端傳「該月報酬日曆標題列 - 1」,讓長條圖左上角對齊標題列、H 欄。"""
    cnv_id = 500000000 + from_row
    return (f'<xdr:oneCellAnchor><xdr:from><xdr:col>{col}</xdr:col><xdr:colOff>0</xdr:colOff>'
            f'<xdr:row>{from_row}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
            f'<xdr:ext cx="6858000" cy="3600000"/>'
            f'<xdr:graphicFrame><xdr:nvGraphicFramePr>'
            f'<xdr:cNvPr id="{cnv_id}" name="每日漲跌月曆長條圖"/><xdr:cNvGraphicFramePr/></xdr:nvGraphicFramePr>'
            f'<xdr:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></xdr:xfrm>'
            f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
            f'<c:chart xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
            f'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:id="{rid}"/>'
            f'</a:graphicData></a:graphic></xdr:graphicFrame><xdr:clientData/></xdr:oneCellAnchor>')


def _update_calendar_bar_anchor(drawing_xml, rid, from_row, col=BAR_CHART_ANCHOR_COL):
    """把 drawing3.xml 裡「圖表rId=rid」那個錨點的 <xdr:from> 更新到(col, from_row)(皆 0-indexed)。
    月曆表格每天隨16_資產歷史列數增長往下移(跟現有每日表格同一套「整段重建」邏輯),長條圖錨點
    必須跟著同步移動到對應標題列、固定 H 欄——這是每次 --full 都要做的動作,不是只在首次建立時。"""
    pattern = re.compile(rf'<xdr:oneCellAnchor>(?:(?!</xdr:oneCellAnchor>).)*?'
                          rf'<c:chart[^>]*r:id="{rid}"/>.*?</xdr:oneCellAnchor>', re.S)
    m = pattern.search(drawing_xml)
    if not m:
        sys.exit(f"drawing3.xml 找不到 rId={rid} 的錨點,無法更新長條圖位置,版面可能已改。")
    block = m.group(0)
    new_from = (f'<xdr:from><xdr:col>{col}</xdr:col><xdr:colOff>0</xdr:colOff>'
                f'<xdr:row>{from_row}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>')
    new_block = re.sub(r'<xdr:from>.*?</xdr:from>', new_from, block, count=1, flags=re.S)
    return drawing_xml[:m.start()] + new_block + drawing_xml[m.end():]


def _ensure_style_variant(styles_xml, base_id, fill_id=None, font_id=None):
    """複製 cellXfs[base_id],可同時替換 fillId／fontId,append-only、冪等。"""
    m = re.search(r'(<cellXfs count=")(\d+)(">)(.*?)(</cellXfs>)', styles_xml, re.S)
    count, body = int(m.group(2)), m.group(4)
    xfs = re.findall(r'<xf\b[^>]*/>|<xf\b[^>]*>.*?</xf>', body, re.S)
    target = xfs[base_id]
    if fill_id is not None:
        target = re.sub(r'fillId="\d+"', f'fillId="{fill_id}"', target)
        if 'applyFill=' not in target:
            target = target.replace('<xf ', '<xf applyFill="1" ', 1)
    if font_id is not None:
        target = re.sub(r'fontId="\d+"', f'fontId="{font_id}"', target)
        if 'applyFont=' not in target:
            target = target.replace('<xf ', '<xf applyFont="1" ', 1)
    for i, xf in enumerate(xfs):
        if xf == target:
            return styles_xml, i
    new_xml = (styles_xml[:m.start()] + f'<cellXfs count="{count + 1}">' + body + target
               + '</cellXfs>' + styles_xml[m.end():])
    return new_xml, count


def _get_xf_font_id(styles_xml, xf_id):
    m = re.search(r'(<cellXfs count=")(\d+)(">)(.*?)(</cellXfs>)', styles_xml, re.S)
    xfs = re.findall(r'<xf\b[^>]*/>|<xf\b[^>]*>.*?</xf>', m.group(4), re.S)
    fm = re.search(r'fontId="(\d+)"', xfs[xf_id])
    return int(fm.group(1)) if fm else 0


def _ensure_font_color(styles_xml, base_font_id, rgb, bold=True, size=None):
    """複製 fonts[base_font_id],把文字顏色換成 rgb、視需要加粗,append-only、冪等。
    size 給值時一併改字級(有 <sz> 就換、沒有就插在最前面);不給則沿用原字級。"""
    m = re.search(r'(<fonts count=")(\d+)(">)(.*?)(</fonts>)', styles_xml, re.S)
    count, body = int(m.group(2)), m.group(4)
    fonts = re.findall(r'<font>.*?</font>|<font/>', body, re.S)
    base = fonts[base_font_id] if base_font_id < len(fonts) else '<font/>'
    if base == '<font/>':
        base = '<font></font>'
    if re.search(r'<color[^/]*/>', base):
        target = re.sub(r'<color[^/]*/>', f'<color rgb="{rgb}"/>', base, count=1)
    else:
        target = base.replace('<font>', f'<font><color rgb="{rgb}"/>', 1)
    if bold and '<b/>' not in target:
        target = target.replace('<font>', '<font><b/>', 1)
    if size is not None:
        if re.search(r'<sz [^/]*/>', target):
            target = re.sub(r'<sz [^/]*/>', f'<sz val="{size}"/>', target, count=1)
        else:
            target = target.replace('<font>', f'<font><sz val="{size}"/>', 1)
    for i, f in enumerate(fonts):
        if f == target:
            return styles_xml, i
    new_xml = (styles_xml[:m.start()] + f'<fonts count="{count + 1}">' + body + target
               + '</fonts>' + styles_xml[m.end():])
    return new_xml, count


def _ensure_font_size(styles_xml, base_font_id, size):
    """複製 fonts[base_font_id],把字級換成 size,append-only、冪等。"""
    m = re.search(r'(<fonts count=")(\d+)(">)(.*?)(</fonts>)', styles_xml, re.S)
    count, body = int(m.group(2)), m.group(4)
    fonts = re.findall(r'<font>.*?</font>|<font/>', body, re.S)
    base = fonts[base_font_id] if base_font_id < len(fonts) else '<font/>'
    if base == '<font/>':
        base = '<font></font>'
    if re.search(r'<sz val="[^"]*"/>', base):
        target = re.sub(r'<sz val="[^"]*"/>', f'<sz val="{size}"/>', base, count=1)
    else:
        target = base.replace('<font>', f'<font><sz val="{size}"/>', 1)
    for i, f in enumerate(fonts):
        if f == target:
            return styles_xml, i
    new_xml = (styles_xml[:m.start()] + f'<fonts count="{count + 1}">' + body + target
               + '</fonts>' + styles_xml[m.end():])
    return new_xml, count


def _apply_cell_font_sizes(daily_sheetdata, styles_xml, size_overrides):
    """size_overrides: [(cell_ref, size), ...]。找出各儲存格目前實際在用的樣式,動態複製
    並只換字級(其餘屬性不動),append-only、冪等,不影響其他共用同一樣式的儲存格。
    (2026-08-29 Jimmy 手動示範過字級要多少,寫進規則讓每次自動重建都保留)"""
    for ref, size in size_overrides:
        m = re.search(rf'<c r="{ref}" s="(\d+)"', daily_sheetdata)
        if not m:
            continue
        cur_style = int(m.group(1))
        font_id = _get_xf_font_id(styles_xml, cur_style)
        styles_xml, new_font_id = _ensure_font_size(styles_xml, font_id, size)
        styles_xml, new_style_id = _ensure_style_variant(styles_xml, cur_style, font_id=new_font_id)
        daily_sheetdata = daily_sheetdata.replace(
            f'<c r="{ref}" s="{cur_style}"', f'<c r="{ref}" s="{new_style_id}"', 1)
    return daily_sheetdata, styles_xml


def _ensure_numfmt(styles_xml, code):
    """確保 xl/styles.xml 有一個自訂數字格式碼(如 "0.0%"),append-only、冪等,回傳 numFmtId。"""
    m = re.search(r'(<numFmts count=")(\d+)(">)(.*?)(</numFmts>)', styles_xml, re.S)
    fmts = re.findall(r'<numFmt [^>]*/>', m.group(4))
    for f in fmts:
        if re.search(rf'formatCode="{re.escape(code)}"', f):
            return styles_xml, int(re.search(r'numFmtId="(\d+)"', f).group(1))
    existing_ids = [int(re.search(r'numFmtId="(\d+)"', f).group(1)) for f in fmts]
    new_id = max(existing_ids, default=163) + 1
    new_fmt = f'<numFmt numFmtId="{new_id}" formatCode="{code}"/>'
    new_xml = (styles_xml[:m.start()] + f'<numFmts count="{int(m.group(2)) + 1}">' + m.group(4)
               + new_fmt + '</numFmts>' + styles_xml[m.end():])
    return new_xml, new_id


def _ensure_numfmt_style(styles_xml, base_id, numfmt_id):
    """複製 cellXfs[base_id],只把 numFmtId 換成 numfmt_id,append-only、冪等。"""
    m = re.search(r'(<cellXfs count=")(\d+)(">)(.*?)(</cellXfs>)', styles_xml, re.S)
    count, body = int(m.group(2)), m.group(4)
    xfs = re.findall(r'<xf\b[^>]*/>|<xf\b[^>]*>.*?</xf>', body, re.S)
    base = xfs[base_id]
    target = re.sub(r'numFmtId="\d+"', f'numFmtId="{numfmt_id}"', base)
    if 'applyNumberFormat=' not in target:
        target = target.replace('<xf ', '<xf applyNumberFormat="1" ', 1)
    for i, xf in enumerate(xfs):
        if xf == target:
            return styles_xml, i
    new_xml = (styles_xml[:m.start()] + f'<cellXfs count="{count + 1}">' + body + target
               + '</cellXfs>' + styles_xml[m.end():])
    return new_xml, count


def _fix_daily_value_style(daily_sheetdata, hist_rows, styles_xml, rgb="FF000000",
                           data_start=None, data_end=None):
    """每日漲跌表 B~F 欄(總市值/未實現損益/單日損益漲跌/淨投入資金/單日市值漲跌)固定共用
    _build_daily_sheetdata() 寫死的樣式 s="9"(ST_NUM)。這個樣式的實際顏色會隨 styles.xml
    漂移。這裡動態讀「9」目前的字型,把文字顏色強制改成 rgb,並套上千分位數字格式
    (CAL_AMT_FMT,與報酬日曆同一組格式碼);填色/框線/粗體都不動。
    只作用在每日表格的列範圍(預設 3 ~ 2+len(hist_rows);報酬日曆搬到表格上方後列號會
    不一樣,呼叫端可用 data_start/data_end 明確指定),不影響報酬日曆共用同組欄名的儲存格。
    (2026-09-30 起兼管數字格式,原名 _fix_daily_value_font_color)"""
    base_font_id = _get_xf_font_id(styles_xml, 9)
    styles_xml, black_font_id = _ensure_font_color(styles_xml, base_font_id, rgb, bold=False)
    styles_xml, black_style_id = _ensure_style_variant(styles_xml, 9, font_id=black_font_id)
    styles_xml, amt_numfmt = _ensure_numfmt(styles_xml, CAL_AMT_FMT)
    styles_xml, black_style_id = _ensure_numfmt_style(styles_xml, black_style_id, amt_numfmt)
    start = 3 if data_start is None else data_start
    end = (2 + len(hist_rows)) if data_end is None else data_end
    for dr in range(start, end + 1):
        for col in "BCDEF":
            daily_sheetdata = daily_sheetdata.replace(
                f'<c r="{col}{dr}" s="9"', f'<c r="{col}{dr}" s="{black_style_id}"')
    return daily_sheetdata, styles_xml


def _highlight_calendar_titles(daily_sheetdata, title_slots, styles_xml,
                               fill_rgb=CAL_TITLE_FILL, font_rgb=CAL_TITLE_FONT):
    """把報酬日曆標題儲存格(A欄,「YYYY年M月報酬日曆」那一格)填色＋改字色加粗。
    title_slots: [(title_style_id, start_row), ...]。回傳(新 sheetdata, 新 styles_xml)。"""
    styles_xml, fill_id = _ensure_solid_fill(styles_xml, fill_rgb)
    for title_style_id, start_row in title_slots:
        base_font_id = _get_xf_font_id(styles_xml, title_style_id)
        styles_xml, black_font_id = _ensure_font_color(styles_xml, base_font_id, font_rgb,
                                                      bold=True, size=CAL_TITLE_SIZE)
        styles_xml, yellow_id = _ensure_style_variant(styles_xml, title_style_id,
                                                        fill_id=fill_id, font_id=black_font_id)
        # 2026-10-03 Jimmy 要求標題在合併格(A:C)內水平置中。沿用每日表格標題用的同一支
        # _ensure_centered_style(),串接在填色/字型變體之後,避免再寫一份對齊邏輯。
        styles_xml, yellow_id = _ensure_centered_style(styles_xml, yellow_id)
        daily_sheetdata = daily_sheetdata.replace(
            f'<c r="A{start_row}" s="{title_style_id}" t="inlineStr">',
            f'<c r="A{start_row}" s="{yellow_id}" t="inlineStr">', 1)
    return daily_sheetdata, styles_xml


# 報酬日曆裡手動加註的「當天備註」(用日期定位,不用儲存格座標,因為月曆區塊每天都會往下
# 移動)。例如要在 8/15 那格寫「賣出xx股」＋黃底,格式:"YYYY/MM/DD": "顯示文字"。
# 比照 03_國泰漲跌 的 CATHAY_DAY_NOTES,兩邊各自獨立、互不影響。
# (2026-08-29 Jimmy 要求先建好機制,目前是空的,之後要加註再跟我說)
MAIN_DAY_NOTES = {}


def _apply_calendar_day_notes(daily_sheetdata, placed, styles_xml, notes):
    """把 notes 裡的手動備註,依日期(而非儲存格座標)重新套用到對應的月曆日期格,
    文字＋黃底都保留,每次整段重寫都會自動反查該日期現在落在哪一格。
    placed: [(marker, cal, start_row, last_row, title_style_id, txt_style_id), ...]。
    回傳(新 sheetdata, 新 styles_xml)。"""
    if not notes:
        return daily_sheetdata, styles_xml

    def esc(s):
        return (str(s).replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))

    styles_xml, fill_id = _ensure_solid_fill(styles_xml, "FFFFFF00")
    cols = "ABCDE"
    for date_str, note_text in notes.items():
        d = datetime.strptime(date_str, "%Y/%m/%d").date()
        for marker, g, start_row, last_row, title_style_id, txt_style_id in placed:
            if g["year"] != d.year or g["month"] != d.month:
                continue
            for w, week in enumerate(g["weeks"]):
                for ci, day in enumerate(week["days"]):
                    if not day or day["day"] != d.day:
                        continue
                    col = cols[ci]
                    date_row = start_row + 2 + 3 * w
                    styles_xml, yellow_id = _ensure_style_variant(styles_xml, txt_style_id, fill_id=fill_id)
                    old_cell = f'<c r="{col}{date_row}" s="{txt_style_id}"><v>{day["day"]}</v></c>'
                    new_cell = (f'<c r="{col}{date_row}" s="{yellow_id}" t="inlineStr">'
                                f'<is><t>{esc(note_text)}</t></is></c>')
                    if old_cell in daily_sheetdata:
                        daily_sheetdata = daily_sheetdata.replace(old_cell, new_cell, 1)
                    else:
                        print(f"  ⚠ 找不到 {date_str} 對應的月曆儲存格({col}{date_row}),備註未套用,版面可能已改。")
    return daily_sheetdata, styles_xml


def _ensure_solid_fill(styles_xml, rgb):
    """確保 xl/styles.xml 的 <fills> 有一組指定顏色的實心填滿,append-only、冪等。"""
    target = f'<fill><patternFill patternType="solid"><fgColor rgb="{rgb}"/><bgColor rgb="{rgb}"/></patternFill></fill>'
    m = re.search(r'(<fills count=")(\d+)(">)(.*?)(</fills>)', styles_xml, re.S)
    count, body = int(m.group(2)), m.group(4)
    fills = re.findall(r'<fill>.*?</fill>', body, re.S)
    for i, f in enumerate(fills):
        if f == target:
            return styles_xml, i
    new_xml = (styles_xml[:m.start()] + f'<fills count="{count + 1}">' + body + target
               + '</fills>' + styles_xml[m.end():])
    return new_xml, count


def _ensure_readable_text_style(styles_xml, base_id, fill_rgb="FFFFFFFF", font_rgb="FF000000"):
    """複製 cellXfs[base_id],強制套用明確的白底＋黑字(而非「無填色」＋主題相對色 theme="1")。
    問題:手機版 Google 試算表切成暗色主題時,「無填色」的儲存格會顯示成暗色背景,原本
    theme="1" 的字色在多數主題裡是深色文字,疊在暗色背景上就看不到。改成明確的白底＋黑字後,
    不管檢視者用亮色還是暗色主題,App 都會照著明確設定顯示白底黑字,永遠讀得到。
    保留原本的框線/數字格式/對齊,只換填色跟字色。append-only、冪等。
    (2026-08-27 Jimmy 從 iPhone 暗色主題檢視時發現看不清楚,先在 02_每日漲跌 套用)"""
    styles_xml, fill_id = _ensure_solid_fill(styles_xml, fill_rgb)
    base_font_id = _get_xf_font_id(styles_xml, base_id)
    styles_xml, font_id = _ensure_font_color(styles_xml, base_font_id, font_rgb, bold=False)
    styles_xml, safe_id = _ensure_style_variant(styles_xml, base_id, fill_id=fill_id, font_id=font_id)
    return styles_xml, safe_id


def _ensure_centered_style(styles_xml, base_id):
    """複製 cellXfs[base_id],確保水平置中(horizontal="center"),保留其他既有屬性(字型/填色/
    框線/垂直對齊都不動),append-only、冪等。"""
    m = re.search(r'(<cellXfs count=")(\d+)(">)(.*?)(</cellXfs>)', styles_xml, re.S)
    count, body = int(m.group(2)), m.group(4)
    xfs = re.findall(r'<xf\b[^>]*/>|<xf\b[^>]*>.*?</xf>', body, re.S)
    base = xfs[base_id]
    if '<alignment' in base:
        if 'horizontal=' in base:
            target = re.sub(r'horizontal="[^"]*"', 'horizontal="center"', base, count=1)
        else:
            target = re.sub(r'<alignment ', '<alignment horizontal="center" ', base, count=1)
    elif re.search(r'<xf\b[^>]*/>', base):
        target = re.sub(r'(<xf\b[^>]*)/>', r'\1><alignment horizontal="center"/></xf>', base)
    else:
        target = re.sub(r'(<xf\b[^>]*>)', r'\1<alignment horizontal="center"/>', base, count=1)
    if 'applyAlignment=' not in target:
        target = target.replace('<xf ', '<xf applyAlignment="1" ', 1)
    for i, xf in enumerate(xfs):
        if xf == target:
            return styles_xml, i
    new_xml = (styles_xml[:m.start()] + f'<cellXfs count="{count + 1}">' + body + target
               + '</cellXfs>' + styles_xml[m.end():])
    return new_xml, count


def _center_daily_title(daily_sheetdata, styles_xml, base_style_id=58, title_row=1):
    """每日漲跌表標題(ST_TITLE="58")改成 A{title_row}:G{title_row} 合併置中(2026-08-27
    Jimmy 要求,連同 03_國泰漲跌 一起套用)。title_row 預設 1;報酬日曆搬到表格上方後標題
    不再固定是第一列,呼叫端可指定實際列號。回傳(新 sheetdata, 新 styles_xml, mergeCell 參照字串)。"""
    styles_xml, centered_id = _ensure_centered_style(styles_xml, base_style_id)
    daily_sheetdata = daily_sheetdata.replace(
        f'<c r="A{title_row}" s="{base_style_id}" t="inlineStr">',
        f'<c r="A{title_row}" s="{centered_id}" t="inlineStr">', 1)
    return daily_sheetdata, styles_xml, f'<mergeCell ref="A{title_row}:G{title_row}"/>'


def _ensure_dxf(styles_xml, dxf_xml):
    """確保 xl/styles.xml 的 <dxfs> 有一組指定內容的差異化格式(條件式格式用),append-only、
    冪等,回傳 dxfId。dxf_xml 是完整的 <dxf>...</dxf> 字串。"""
    m = re.search(r'(<dxfs count=")(\d+)(">)(.*?)(</dxfs>)', styles_xml, re.S)
    count, body = int(m.group(2)), m.group(4)
    dxfs = re.findall(r'<dxf>.*?</dxf>|<dxf/>', body, re.S)
    for i, d in enumerate(dxfs):
        if d == dxf_xml:
            return styles_xml, i
    new_xml = (styles_xml[:m.start()] + f'<dxfs count="{count + 1}">' + body + dxf_xml
               + '</dxfs>' + styles_xml[m.end():])
    return new_xml, count



# 單日報酬率絕對值超過門檻時的漸層黃色(由深到淺;數值取自 Office 佈景主題「黃色」色階,
# 淺色的比例越高、代表門檻越低):5%=純黃、4%=偏淺、3%=最淺(2026-08-27 Jimmy 訂)
G_COLUMN_YELLOW_TIERS = (
    (0.05, "FFFFFF00"),   # 純黃(Yellow)
    (0.04, "FFFFE699"),   # 偏淺黃(Yellow, Lighter 60%)
    (0.03, "FFFFF2CC"),   # 最淺黃(Yellow, Lighter 80%)
)


def _g_column_condfmt(hist_rows, styles_xml, tiers=G_COLUMN_YELLOW_TIERS,
                       data_start=None, data_end=None):
    """每日漲跌表 G 欄(單日報酬率):正值紅字、負值綠字;絕對值超過門檻時額外整格填色,
    門檻越高顏色越深(見 G_COLUMN_YELLOW_TIERS,由高到低排列,各自 stopIfTrue,同一格只會套用
    命中的第一個門檻,不會疊加多層顏色)。回傳(conditionalFormatting XML 片段,新 styles_xml)。
    字色沿用報酬日曆既有的紅/綠色碼(FFDC2626/FF047857),只換字色不帶背景色,避免跟報酬日曆
    的「淺色底」風格混淆。(2026-08-27 Jimmy 要求,先在 03_國泰漲跌 驗證過,連同 02_每日漲跌
    一起套用;同日再度加開 3%/4% 兩層漸層黃)
    data_start/data_end:每日表格資料列範圍,預設 3~2+len(hist_rows);報酬日曆搬到表格上方後
    列號會不一樣,呼叫端可明確指定。"""
    styles_xml, red_dxf = _ensure_dxf(styles_xml, '<dxf><font><color rgb="FFDC2626"/></font></dxf>')
    styles_xml, green_dxf = _ensure_dxf(styles_xml, '<dxf><font><color rgb="FF047857"/></font></dxf>')
    start = 3 if data_start is None else data_start
    end = (2 + len(hist_rows)) if data_end is None else data_end
    sqref = f"G{start}:G{end}"
    rules = [f'<cfRule type="cellIs" dxfId="{red_dxf}" priority="1" operator="greaterThan"><formula>0</formula></cfRule>',
             f'<cfRule type="cellIs" dxfId="{green_dxf}" priority="2" operator="lessThan"><formula>0</formula></cfRule>']
    for i, (threshold, rgb) in enumerate(tiers):
        styles_xml, tier_dxf = _ensure_dxf(
            styles_xml,
            f'<dxf><fill><patternFill patternType="solid"><fgColor rgb="{rgb}"/>'
            f'<bgColor rgb="{rgb}"/></patternFill></fill></dxf>')
        rules.append(f'<cfRule type="cellIs" dxfId="{tier_dxf}" priority="{3 + i}" '
                     f'stopIfTrue="1" operator="notBetween">'
                     f'<formula>-{threshold}</formula><formula>{threshold}</formula></cfRule>')
    condfmt_xml = f'<conditionalFormatting sqref="{sqref}">' + "".join(rules) + '</conditionalFormatting>'
    return condfmt_xml, styles_xml


def _updown_color_condfmt(sqref, styles_xml):
    """幫指定範圍(可以是單一儲存格,如 "D24")套用「正紅負綠」條件式格式,沿用跟 G 欄
    同一組紅/綠色碼(_ensure_dxf 是 append-only、冪等,重複呼叫會重用同一個 dxfId,
    不會重複定義)。回傳(conditionalFormatting XML 片段,新 styles_xml)。
    (2026-08-29 Jimmy 要求先套在 D24)"""
    styles_xml, red_dxf = _ensure_dxf(styles_xml, '<dxf><font><color rgb="FFDC2626"/></font></dxf>')
    styles_xml, green_dxf = _ensure_dxf(styles_xml, '<dxf><font><color rgb="FF047857"/></font></dxf>')
    condfmt_xml = (
        f'<conditionalFormatting sqref="{sqref}">'
        f'<cfRule type="cellIs" dxfId="{red_dxf}" priority="1" operator="greaterThan"><formula>0</formula></cfRule>'
        f'<cfRule type="cellIs" dxfId="{green_dxf}" priority="2" operator="lessThan"><formula>0</formula></cfRule>'
        '</conditionalFormatting>')
    return condfmt_xml, styles_xml


# ========================= 00_正二分析 =========================
# 欄寬:A 日期 / B~F 數值 / 統計區右半 D~E 借用同組欄寬
LEV2_COLS = ('<cols><col customWidth="1" min="1" max="1" width="20.0"/>'
             '<col customWidth="1" min="2" max="6" width="14.0"/></cols>')


def _lev2_esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _lev2_cell(ref, s, v=None, is_str=False):
    """單格 XML;字串走 inlineStr(不動 sharedStrings,避免索引牽動其他分頁)。"""
    if v is None:
        return f'<c r="{ref}" s="{s}"/>'
    if is_str:
        return f'<c r="{ref}" s="{s}" t="inlineStr"><is><t>{_lev2_esc(v)}</t></is></c>'
    return f'<c r="{ref}" s="{s}"><v>{v:.10g}</v></c>'


def _build_lev2_sheetdata(data, st_title="58", st_hdr="5"):
    """組 00_正二分析 的 <cols>+<sheetData>。

    data: lev2_analysis.analyse() 的回傳(daily[] + stats{})。
    數值一律 s="0"(通用格式),讓小數完整顯示;標題/表頭沿用全檔既有樣式索引
    (cellXfs 是 workbook 級共用,故 02_每日漲跌 在用的索引在本分頁同樣有效)。
    """
    import lev2_analysis as L2                    # 標的代號/名稱以 lev2_analysis 為唯一來源
    A, B, a, b = L2.CODE_A, L2.CODE_B, L2.SHORT_A, L2.SHORT_B
    d, s = data["daily"], data["stats"]
    NUM = "0"
    rows = []

    def row(n, cells):
        rows.append(f'<row r="{n}">' + "".join(cells) + "</row>")

    def kv(n, col_k, col_v, key, val, is_str=False):
        return [_lev2_cell(f"{col_k}{n}", st_hdr, key, is_str=True),
                _lev2_cell(f"{col_v}{n}", NUM, val, is_str=is_str)]

    row(1, [_lev2_cell("A1", st_title,
                       f"00_正二分析｜{A} {L2.NAME_A}　vs　{B} {L2.NAME_B}",
                       is_str=True)])
    row(2, [_lev2_cell("A2", st_hdr,
                       f"期間 {s['start']} ~ {s['end']}（{s['n']} 個交易日）"
                       f"｜資料：TWSE 官方收盤價｜更新於 {s['generated']}", is_str=True)])

    # 第 4 列起:左半「連動與追蹤統計」(A|B)、右半「期間績效」(D|E)
    row(4, [_lev2_cell("A4", st_title, "── 連動與追蹤統計 ──", is_str=True),
            _lev2_cell("D4", st_title, "── 期間績效 ──", is_str=True)])
    stat_l = [("日報酬相關係數", s["corr"], False),
              (f"Beta（{a} 對 {b}）", s["beta"], False),
              ("平均絕對追蹤差 (pp)", s["mad"], False),
              ("追蹤差標準差 (pp)", s["sd_diff"], False),
              ("同向天數比例 (%)", s["same_dir_pct"], False),
              (f"{A} 較強天數", s["a_wins"], False),
              (f"{B} 較強天數", s["b_wins"], False),
              ("單日最大偏離 (pp)", s["max_dev"]["diff"], False),
              ("最大偏離發生日", s["max_dev"]["date"], True)]
    stat_r = [(f"{A} 累積報酬 (%)", s["cum_a"], False),
              (f"{B} 累積報酬 (%)", s["cum_b"], False),
              ("累積差距 (pp)", s["cum_gap"], False),
              (f"{A} 年化波動 (%)", s["vol_a"], False),
              (f"{B} 年化波動 (%)", s["vol_b"], False),
              (f"上漲日 {a} 日均 (%)", s["up_a"], False),
              (f"上漲日 {b} 日均 (%)", s["up_b"], False),
              (f"下跌日 {a} 日均 (%)", s["down_a"], False),
              (f"下跌日 {b} 日均 (%)", s["down_b"], False)]
    for i in range(9):
        n = 5 + i
        cells = kv(n, "A", "B", *stat_l[i][:2], is_str=stat_l[i][2])
        cells += kv(n, "D", "E", *stat_r[i][:2], is_str=stat_r[i][2])
        row(n, cells)

    # 第 16 列起:每日明細(最新在上,與 HTML 圖卡一致)
    row(16, [_lev2_cell("A16", st_title, "── 每日明細（最新在上）──", is_str=True)])
    hdr = ["日期", f"{A} 收盤", f"{A} 漲跌%", f"{B} 收盤",
           f"{B} 漲跌%", "差異 (pp)"]
    row(17, [_lev2_cell(f"{c}17", st_hdr, h, is_str=True)
             for c, h in zip("ABCDEF", hdr)])
    for i, x in enumerate(reversed(d)):
        n = 18 + i
        row(n, [_lev2_cell(f"A{n}", NUM, x["date"], is_str=True),
                _lev2_cell(f"B{n}", NUM, x["pa"]),
                _lev2_cell(f"C{n}", NUM, x["ra"]),
                _lev2_cell(f"D{n}", NUM, x["pb"]),
                _lev2_cell(f"E{n}", NUM, x["rb"]),
                _lev2_cell(f"F{n}", NUM, x["diff"])])

    return LEV2_COLS + "<sheetData>" + "".join(rows) + "</sheetData>", 17 + len(d)


# ==================== 05_ETF分析｜持股明細(列33 起) ====================
# ⚠ 列3~14 是 Jimmy 手動維護的分類彙總,**公式一個字都不改**,明細另起一塊放在下面。
#   列4~9 是「類別」層級(高股息ETF 一列涵蓋 0056/00878/00919/00934),
#   股數與市價在那個層級沒有定義,所以不能在那張表的市值前面插欄——改成這張逐檔明細。
# ⚠ 起始列:該分頁的圖表是 oneCellAnchor 釘在 F14、約佔到列30(ext cy 3.5 in),
#   放列33 才不會被圖蓋住;oneCellAnchor 不隨列增減移動,所以往下加列是安全的。
# ⚠ 每次 --full 先把列33 以後整塊刪掉再重建 → 冪等,且持股增減會自動跟上。
ETF_DETAIL_START = 33
ETF_DETAIL_ORDER = ("高股息ETF", "市值ETF", "正二ETF", "其他ETF", "個股")
# 每次重建要清空的列範圍:start ~ start+span-1(持股變少時清掉上一輪的殘列)
ETF_DETAIL_SPAN = 80
# 樣式索引是 workbook 級共用的(cellXfs),沿用全檔既有的:
#   21 表頭 / 16 一般標籤 / 5 #,##0 / 28 #,##0.00 / 19 0.00% / 24 說明
_ED = dict(hdr="21", lbl="16", num="5", px="28", pct="19", note="24")


def _etf_cell(ref, s, f=None, v=None, text=None):
    """明細用的單格。字串一律走 inlineStr,不動 sharedStrings(免得索引牽動其他分頁)。"""
    if text is not None:
        return (f'<c r="{ref}" s="{s}" t="inlineStr"><is>'
                f'<t xml:space="preserve">{_lev2_esc(text)}</t></is></c>')
    if f is None and v is None:
        return f'<c r="{ref}" s="{s}"/>'
    body = ("<f>" + _lev2_esc(f) + "</f>" if f is not None else "")
    body += (f"<v>{v:.12g}</v>" if v is not None else "")
    return f'<c r="{ref}" s="{s}">{body}</c>'


def _build_etf_detail_cells(S, F27, start=ETF_DETAIL_START):
    """回 ({列號: <c>…}, 最後列號, 檔數)。

    股數/市價/市值一律**引用 04_持股總表**(公式),所以 Excel 重算後值不會變;
    <v> 快取一併寫入,排程跑完不開檔讀到的也是當天的值。
    ⚠ 小計與合計列**刻意不填股數與市價**——跨代號相加沒有意義
      (高股息那組橫跨四檔、價格 27~50 元不等,股數相加更是把不同東西加在一起)。
    """
    T = "\'04_持股總表\'"
    cells, n, subs = {}, start, []
    cells[n] = _etf_cell(f"A{n}", _ED["note"], text=(
        "── 持股明細(引用 04_持股總表,每次「更新所有分頁」重建)──"
        "　⚠ 小計/合計不填股數與市價:跨代號相加沒有意義"))
    n += 1
    cells[n] = "".join(_etf_cell(f"{c}{n}", _ED["hdr"], text=h) for c, h in
                       zip("ABCDEF", ("代號", "類別", "股數", "市價", "市值", "占比")))
    n += 1
    seen = set()
    for g in ETF_DETAIL_ORDER:
        grp = [d for d in S if d["cat"] == g]
        if not grp:
            continue
        seen.update(id(d) for d in grp)
        first = n
        for d in grp:
            r = d["row"]
            cells[n] = (
                _etf_cell(f"A{n}", _ED["lbl"], text=d["name"])
                + _etf_cell(f"B{n}", _ED["lbl"], text=d["cat"])
                + _etf_cell(f"C{n}", _ED["num"], f=f"{T}!D{r}", v=d["sh"])
                + _etf_cell(f"D{n}", _ED["px"],  f=f"{T}!L{r}", v=d["px"])
                + _etf_cell(f"E{n}", _ED["num"], f=f"{T}!F{r}", v=d["F"])
                + _etf_cell(f"F{n}", _ED["pct"], f=f"E{n}/{T}!$F$25",
                            v=(d["F"] / F27 if F27 else 0)))
            n += 1
        last = n - 1
        tot = sum(d["F"] for d in grp)
        cells[n] = (
            _etf_cell(f"A{n}", _ED["note"], text=f"小計　{g}（{len(grp)} 檔）")
            + _etf_cell(f"B{n}", _ED["note"])
            + _etf_cell(f"C{n}", _ED["note"]) + _etf_cell(f"D{n}", _ED["note"])
            + _etf_cell(f"E{n}", _ED["num"], f=f"SUM(E{first}:E{last})", v=tot)
            + _etf_cell(f"F{n}", _ED["pct"], f=f"SUM(F{first}:F{last})",
                        v=(tot / F27 if F27 else 0)))
        subs.append(n); n += 1

    # ⚠ 類別若有漏接(03 出現 ETF_DETAIL_ORDER 以外的新類別),寧可明白列出來也不要靜靜吃掉
    rest = [d for d in S if id(d) not in seen]
    if rest:
        first = n
        for d in rest:
            r = d["row"]
            cells[n] = (
                _etf_cell(f"A{n}", _ED["lbl"], text=d["name"])
                + _etf_cell(f"B{n}", _ED["lbl"], text=d["cat"])
                + _etf_cell(f"C{n}", _ED["num"], f=f"{T}!D{r}", v=d["sh"])
                + _etf_cell(f"D{n}", _ED["px"],  f=f"{T}!L{r}", v=d["px"])
                + _etf_cell(f"E{n}", _ED["num"], f=f"{T}!F{r}", v=d["F"])
                + _etf_cell(f"F{n}", _ED["pct"], f=f"E{n}/{T}!$F$25",
                            v=(d["F"] / F27 if F27 else 0)))
            n += 1
        tot = sum(d["F"] for d in rest)
        cells[n] = (
            _etf_cell(f"A{n}", _ED["note"], text=f"小計　未分類（{len(rest)} 檔）")
            + _etf_cell(f"E{n}", _ED["num"], f=f"SUM(E{first}:E{n-1})", v=tot)
            + _etf_cell(f"F{n}", _ED["pct"], f=f"SUM(F{first}:F{n-1})",
                        v=(tot / F27 if F27 else 0)))
        subs.append(n); n += 1

    cells[n] = (
        _etf_cell(f"A{n}", _ED["hdr"], text=f"合計（{len(S)} 檔）")
        + _etf_cell(f"B{n}", _ED["hdr"])
        + _etf_cell(f"C{n}", _ED["hdr"]) + _etf_cell(f"D{n}", _ED["hdr"])
        + _etf_cell(f"E{n}", _ED["num"], f="+".join(f"E{x}" for x in subs), v=F27)
        + _etf_cell(f"F{n}", _ED["pct"], f="+".join(f"F{x}" for x in subs), v=1.0))
    return cells, n, len(S)


def _write_etf_detail(xml, S, F27, start=ETF_DETAIL_START, span=ETF_DETAIL_SPAN):
    """把持股明細寫進 04 的 sheetData。回 (xml, 最後列號, 檔數)。

    ⚠ **只換儲存格內容,絕不刪列**。這張分頁在列14 之後還有 980 個自閉合空列
      `<row r="N" ht="15.75" customHeight="1"/>`——那是列高設定。
      第一版用「刪掉列號 >= start 的列再重建」,結果把列33~1003 的列高一起清掉,
      sheet7.xml 從 47KB 掉到 18KB(加了 30 列檔案反而變小,就是這麼來的)。
      現在逐列保留原本的屬性,只替換 <row> 的內容。
    ⚠ 清理範圍是 start..start+span-1:持股變少時,上一輪多出來的列要被清空,
      否則會留下過期的殘列。範圍外一律原樣不動。
    """
    m = re.search(r"<sheetData>(.*?)</sheetData>", xml, re.S)
    if not m:
        print("  ⚠ 05_ETF分析 找不到 sheetData,跳過持股明細")
        return xml, 0, 0
    cells, last, cnt = _build_etf_detail_cells(S, F27, start)
    end = start + span - 1
    if last > end:
        print(f"  ⚠ 05_ETF分析 持股明細需要到列{last},超出清理範圍 {start}~{end},跳過"
              f"(請調大 ETF_DETAIL_SPAN)")
        return xml, 0, 0

    src = m.group(1)
    spans = []                       # (列號, 屬性字串, 起, 迄)
    for mo in re.finditer(r'<row r="(\d+)"([^>]*?)(/>|>)', src):
        if mo.group(3) == "/>":
            spans.append((int(mo.group(1)), mo.group(2), mo.start(), mo.end()))
        else:
            e = src.index("</row>", mo.end()) + len("</row>")
            spans.append((int(mo.group(1)), mo.group(2), mo.start(), e))

    out, cur = [], 0
    for n, attrs, s_, e_ in spans:
        out.append(src[cur:s_])
        if start <= n <= end:        # 本區塊負責的列:換內容、保留屬性
            body = cells.get(n, "")
            out.append(f'<row r="{n}"{attrs}>{body}</row>' if body
                       else f'<row r="{n}"{attrs}/>')
        else:
            out.append(src[s_:e_])
        cur = e_
    out.append(src[cur:])
    sd = "".join(out)

    present = {int(x) for x in re.findall(r'<row r="(\d+)"', sd)}
    for n in sorted(cells):          # 原本不存在的列才新建(維持列號遞增)
        if n in present:
            continue
        nxt = next((x for x in re.finditer(r'<row r="(\d+)"', sd)
                    if int(x.group(1)) > n), None)
        pos = nxt.start() if nxt else len(sd)
        sd = sd[:pos] + f'<row r="{n}">{cells[n]}</row>' + sd[pos:]
        present.add(n)

    nums = [int(x) for x in re.findall(r'<row r="(\d+)"', sd)]
    assert nums == sorted(set(nums)), "04 持股明細:列號重複或亂序,中止"
    refs = re.findall(r'<c r="([A-Z]+\d+)"', sd)
    assert len(refs) == len(set(refs)), "04 持股明細:儲存格編號重複,中止"
    return xml[:m.start(1)] + sd + xml[m.end(1):], last, cnt


def _refresh_lev2(zin, styles=("58", "5")):
    """回 (part, xml) 供 --full 併入 repl;抓不到資料或分頁不存在時回 (None, None)。

    Jimmy 手動建立的空白分頁可能沒有 <cols> 節點,故兩種情形都要能處理。
    """
    try:
        wbxml = zin.read("xl/workbook.xml").decode("utf-8")
        if f'name="{LEV2_TAB}"' not in wbxml:
            print(f"  ⚠ 找不到分頁「{LEV2_TAB}」,跳過正二分析。")
            return None, None
        import lev2_analysis
        data = lev2_analysis.analyse(lev2_analysis.fetch(since=LEV2_SINCE))
    except SystemExit as e:                      # fetch 查無資料會 sys.exit
        print(f"  ⚠ 正二分析取價失敗,跳過:{e}")
        return None, None
    except Exception as e:
        print(f"  ⚠ 正二分析失敗,跳過:{type(e).__name__}: {e}")
        return None, None

    part = _locate_sheet_part(zin, LEV2_TAB)
    xml = zin.read(part).decode("utf-8")
    body, last_row = _build_lev2_sheetdata(data, *styles)

    if "<cols>" in xml:
        xml = re.sub(r"<cols>.*?</sheetData>", body, xml, flags=re.S)
    else:                                        # 空白分頁:只換 sheetData,cols 一併補入
        xml = re.sub(r"<sheetData\s*/>|<sheetData>.*?</sheetData>", body, xml, flags=re.S)
    # dimension 一併更新,免得 Excel/Drive 預覽誤判資料範圍
    xml = re.sub(r'<dimension ref="[^"]*"/>', f'<dimension ref="A1:F{last_row}"/>', xml)
    st = data["stats"]
    print(f"  ✓ {LEV2_TAB}:{st['n']} 筆（{st['start']}~{st['end']}）"
          f" 相關 {st['corr']:.4f}｜累積差 {st['cum_gap']:+.2f} pp")
    return part, xml


# ========================= 07_阿良資產負債表 =========================
LEV2BAL_COLS = ('<cols><col customWidth="1" min="1" max="1" width="22.0"/>'
                '<col customWidth="1" min="2" max="9" width="14.0"/></cols>')


def _build_lev2bal_sheetdata(r, date_str, st_title="58", st_hdr="5"):
    """組 07_阿良資產負債表 的 <cols>+<sheetData>;r 為 lev2_balance.compute() 回傳。
    百分比一律 ×100 寫成數值(標籤註明 %),與 00_正二分析 同慣例。"""
    from lev2_balance import LABEL, code_of
    NUM = "0"
    rows = {}

    def put(ref, s, v, is_str=False):
        n = int(re.sub(r"\D", "", ref))
        if isinstance(v, float) and not is_str:
            v = round(v, 4)
        rows.setdefault(n, []).append(_lev2_cell(ref, s, v, is_str))

    def kv(n, ck, cv, key, val):
        put(f"{ck}{n}", st_hdr, key, True)
        put(f"{cv}{n}", NUM, val, isinstance(val, str))

    put("A1", st_title, f"07_阿良資產負債表｜正二人生資產負債表（自動重建 {date_str}）", True)
    put("A2", st_hdr, "資料：04_持股總表 現值 + 12_設定 參數｜本金槓桿只計信貸，房貸不計入", True)

    B = r["buckets"]
    put("A4", st_title, "── 資產負債（元）──", True)
    left = [("原型(β1) 市值", B["base"]), ("正二(β2) 市值", B["lev"]),
            ("防守(β0) 債券+現金", B["def"]), ("　其中現金", r["cash"]),
            ("股票市值合計", r["stock_mv"]), ("金融資產總額", r["total"]),
            ("信貸", r["loan"]), ("金融資產淨值", r["net"]),
            ("本金槓桿 (%)", r["leverage"] * 100), ("曝險 Beta (%)", r["beta_pct"] * 100),
            ("總曝險 (%)", r["total_exposure"] * 100),
            (f"股票市值 vs {r['prev'][0]}" if r["prev"] else "股票市值 vs 上月", r["mv_diff"]
             if r["mv_diff"] is not None else "（無上月快照）")]
    for i, (k, v) in enumerate(left):
        kv(5 + i, "A", "B", k, v)

    put("D4", st_title, "── 生活費與建議配置 ──", True)
    kv(5, "D", "E", "年花費", r["annual_spend"])
    kv(6, "D", "E", "生活費倍數 (年)", r["years"])
    kv(7, "D", "E", "建議配置代號", f"{r['tier_code']}（≥{r['tier']['years']:g} 年）")
    for c, h in zip("DEFG", ("配置", "實際 (%)", "建議 (%)", "應增減金額")):
        put(f"{c}9", st_hdr, h, True)
    for i, k in enumerate(("base", "lev", "def")):
        n = 10 + i
        put(f"D{n}", st_hdr, LABEL[k], True)
        put(f"E{n}", NUM, r["actual_w"][k] * 100)
        put(f"F{n}", NUM, r["target_w"][k] * 100)
        put(f"G{n}", NUM, r["rebalance"][k])
    a, t = r["actual_perf"], r["target_perf"]
    for n, (k, key) in enumerate((("Beta (%)", "beta"), ("5 年總報酬 (%)", "r5"),
                                  ("平均年化 (%)", "annual")), start=13):
        put(f"D{n}", st_hdr, k, True)
        put(f"E{n}", NUM, a[key] * 100)
        put(f"F{n}", NUM, t[key] * 100)

    n = 18
    put(f"A{n}", st_title, f"── 正二跌加碼梯（00631L 現價 {r['ladder_px']}）──"
        if r["ladder_px"] else "── 正二跌加碼梯（持股無 00631L）──", True)
    if r["ladder"]:
        for c, h in zip("ABCDE", ("跌幅 (%)", "00631L 價位", "加碼金額", "累計（含預金）", "約可買股數")):
            put(f"{c}{n + 1}", st_hdr, h, True)
        put(f"A{n + 2}", st_hdr, "預金", True)
        put(f"B{n + 2}", NUM, r["ladder_px"])
        put(f"C{n + 2}", NUM, r["reserve"])
        put(f"D{n + 2}", NUM, r["reserve"])
        for i, s in enumerate(r["ladder"]):
            m = n + 3 + i
            put(f"A{m}", NUM, s["drop"] * 100)
            put(f"B{m}", NUM, s["px"])
            put(f"C{m}", NUM, s["amt"])
            put(f"D{m}", NUM, s["cum"])
            put(f"E{m}", NUM, s["shares"])
        n = n + 3 + len(r["ladder"])
        ok = "足夠" if r["cash"] >= r["ladder_total"] else f"不足 {r['ladder_total'] - r['cash']:,.0f}"
        kv(n, "A", "B", "需求合計 vs 現金", f"{r['ladder_total']:,.0f} / {r['cash']:,.0f}（{ok}）")

    n += 2
    put(f"A{n}", st_title, "── 生活費年數 → 配置對照表 ──", True)
    hdr = ("年數下限", "代號", "原型 (%)", "正二 (%)", "防守 (%)", "Beta (%)", "5 年總報酬 (%)", "年化 (%)", "")
    for c, h in zip("ABCDEFGHI", hdr):
        if h:
            put(f"{c}{n + 1}", st_hdr, h, True)
    R5, BETA = r["r5"], r["beta"]
    for i, tr in enumerate(r["tiers"]):
        m = n + 2 + i
        w = {k: tr[k] for k in ("base", "lev", "def")}
        tot = sum(w[k] * R5[k] for k in w)
        bet = sum(w[k] * BETA[k] for k in w)
        put(f"A{m}", NUM, tr["years"])
        put(f"B{m}", NUM, code_of(tr), True)
        put(f"C{m}", NUM, w["base"] * 100)
        put(f"D{m}", NUM, w["lev"] * 100)
        put(f"E{m}", NUM, w["def"] * 100)
        put(f"F{m}", NUM, bet * 100)
        put(f"G{m}", NUM, tot * 100)
        put(f"H{m}", NUM, ((1 + tot) ** 0.2 - 1) * 100)
        if tr is r["tier"]:
            put(f"I{m}", st_hdr, "◀ 目前", True)
    last = n + 1 + len(r["tiers"])

    body = "".join(f'<row r="{k}">' + "".join(v) + "</row>" for k, v in sorted(rows.items()))
    return LEV2BAL_COLS + "<sheetData>" + body + "</sheetData>", last


def _refresh_lev2bal(zin, wb, S, date_str, styles=("58", "5")):
    """回 (part, xml, 摘要dict);分頁不存在/參數缺格/計算失敗時回 (None, None, None)。"""
    try:
        wbxml = zin.read("xl/workbook.xml").decode("utf-8")
        if f'name="{LEV2BAL_TAB}"' not in wbxml:
            print(f"  ⚠ 找不到分頁「{LEV2BAL_TAB}」,跳過正二資產負債表。")
            return None, None, None
        import lev2_balance
        cfg = lev2_balance.read_lev2_cfg(wb)
        holdings = [dict(name=d["name"], cat=d["cat"], sh=d["sh"], px=d["px"]) for d in S]
        r = lev2_balance.compute(holdings, cfg, lev2_balance.prev_month_mv(wb, date_str, HIST_TAB))
        body, last_row = _build_lev2bal_sheetdata(r, date_str, *styles)
    except ValueError as e:
        print(f"  ⚠ 正二資產負債表參數不完整,跳過:{e}")
        return None, None, None
    except Exception as e:
        print(f"  ⚠ 正二資產負債表失敗,跳過:{type(e).__name__}: {e}")
        return None, None, None

    part = _locate_sheet_part(zin, LEV2BAL_TAB)
    xml = zin.read(part).decode("utf-8")
    if "<cols>" in xml:
        xml = re.sub(r"<cols>.*?</sheetData>", body, xml, flags=re.S)
    else:
        xml = re.sub(r"<sheetData\s*/>|<sheetData>.*?</sheetData>", body, xml, flags=re.S)
    xml = re.sub(r'<dimension ref="[^"]*"/>', f'<dimension ref="A1:I{last_row}"/>', xml)
    print(f"  ✓ {LEV2BAL_TAB}:生活費 {r['years']:.1f} 年→建議 {r['tier_code']}"
          f"|本金槓桿 {r['leverage']:.0%}|總曝險 {r['total_exposure']:.0%}")
    return part, xml, r


# ========================= --full:全分頁快取刷新 =========================
# 「加碼建議」公式格的文字(06_個股分析 G 欄、04_持股總表 U 欄);改文字要連 xlsm 內的公式一起改。
STOCK_ADVICE = {"偏高": "單一持股偏高，停止新增", "留意": "接近上限，留意集中度", "合理": "觀察"}


def _conc_judge(share, single_max):
    """單一持股集中度判斷(06_個股分析 F 欄同口徑),只准寫這一份。"""
    return "偏高" if share > single_max else "留意" if share > 0.1 else "合理"


def _xml_cache(xml, ref, value, is_str=False):
    """公式格:保留 <f>,重寫快取 <v>。找不到格或非公式格即中止。"""
    m = re.search(rf'<c r="{ref}"([^>]*?)>(.*?)</c>', xml, re.S)
    if not m:
        sys.exit(f"--full:找不到儲存格 {ref},版面可能已改,停止以免寫壞。")
    fm = re.search(r'<f[^>]*?/>|<f[^>]*?>.*?</f>', m.group(2), re.S)
    if not fm:
        sys.exit(f"--full:{ref} 不是公式格,版面可能已改,停止。")
    s = re.search(r's="(\d+)"', m.group(1)).group(1)
    t = ' t="str"' if is_str else ''
    v = value if is_str else f"{value:.10g}"
    return xml[:m.start()] + f'<c r="{ref}" s="{s}"{t}>{fm.group(0)}<v>{v}</v></c>' + xml[m.end():]


def _xlround(x, nd=0):
    """Excel 的 ROUND:四捨五入且「遠離零」。
    ⚠ Python 內建 round() 是銀行家捨入(round(0.095, 2) 給 0.09),
      拿它去重算 05_ETF分析 C 欄那種 ROUND(...,2) 公式會與 Excel 差一個位階。"""
    import decimal
    return float(decimal.Decimal(repr(float(x))).quantize(
        decimal.Decimal(1).scaleb(-nd), rounding=decimal.ROUND_HALF_UP))


def _xml_setnum(xml, ref, val):
    m = re.search(rf'<c r="{ref}"([^>]*?)>.*?</c>', xml, re.S)
    if not m:
        sys.exit(f"--full:找不到儲存格 {ref}。")
    s = re.search(r's="(\d+)"', m.group(1)).group(1)
    return xml[:m.start()] + f'<c r="{ref}" s="{s}"><v>{val:.10g}</v></c>' + xml[m.end():]


def full_refresh(path_in, path_out, date_str):
    """以 02 現值重算各分頁公式快取與模板文字(zip 手術,openpyxl 只讀)。"""
    import openpyxl
    wb = openpyxl.load_workbook(path_in, keep_vba=True)
    ws = wb[TARGET_TAB]
    S = []
    for r in range(DATA_START_ROW, ws.max_row + 1):
        n = ws.cell(r, 1).value
        if not n or str(n).strip() in ("", "合計"):
            continue
        # ⚠ 合計列之後還有列30~34 的口徑說明(A 欄有字、C/D 空),不是持股。
        #   只靠「A 欄有值」判斷會把它們當成股票,float(None) 直接炸掉
        #   ——2026-10-28 加說明時實際踩到。改以「C 買進價與 D 股數都是數字」為準,
        #   與列位置脫鉤,日後在下方再加任何註記都不會影響。
        if not isinstance(ws.cell(r, 3).value, (int, float)) \
                or not isinstance(ws.cell(r, 4).value, (int, float)):
            continue
        S.append(dict(name=str(n).strip(), cat=str(ws.cell(r, 2).value).strip(),
                      buy=float(ws.cell(r, 3).value), sh=float(ws.cell(r, 4).value),
                      px=float(ws.cell(r, 12).value), avg=float(ws.cell(r, 15).value), row=r))
    for d in S:
        d['E'] = d['buy'] * d['sh']; d['F'] = d['px'] * d['sh']
        # G 已扣假設賣出成本(與 App 同口徑);公式由下方 setf 以同一個 sell_cost 口徑產生,
        # 兩邊不會各自飄移——只改一邊會變成「快取說 A、Excel 重算說 B」,而那種不一致不報錯。
        d['SC'] = sell_cost(d['F'], d['cat'])
        d['G'] = d['F'] - d['E'] - d['SC']
        d['H'] = d['G'] / d['E'] if d['E'] else 0
        d['P'] = d['px'] - d['avg']; d['Q'] = d['px'] - d['buy']; d['R'] = d['P'] - d['Q']
    E27 = sum(d['E'] for d in S); F27 = sum(d['F'] for d in S)
    G27 = sum(d['G'] for d in S)          # 已扣賣出成本,不可再寫成 F27-E27
    H27 = G27 / E27 if E27 else 0
    for d in S:
        d['S'] = d['F'] / F27
    N = {d['name']: d for d in S}
    cat = {}
    for d in S:
        cat[d['cat']] = cat.get(d['cat'], 0) + d['F']
    hi = cat.get('高股息ETF', 0) / F27; lev = cat.get('正二ETF', 0) / F27
    mkt = cat.get('市值ETF', 0) / F27; oth = cat.get('其他ETF', 0) / F27
    stk = cat.get('個股', 0) / F27
    # 單一持股集中度排除正二＋SINGLE_MAX_EXEMPT(與 15_安全指數 B8、18_投資規則檢查 B9 的
    # MAXIFS 同口徑——那兩條公式由下方 setf() 以同一份清單產生,不會各自飄移);
    # 正二另有 B13 占股票市值上限與 B21 曝險上限把關,配置方向本就是逐步加碼正二
    mx_pool = [d for d in S
               if d['cat'] != '正二ETF' and d['name'] not in SINGLE_MAX_EXEMPT]
    if not mx_pool:          # 理論上不會發生(豁免清單遠少於持股數),但別讓 max() 丟空序列
        sys.exit("--full:扣掉正二與豁免清單後沒有任何持股可算集中度,請檢查 SINGLE_MAX_EXEMPT。")
    mx_d = max(mx_pool, key=lambda d: d['F']); mx = mx_d['F'] / F27
    # 15_安全指數 B8 與 18_投資規則檢查 B9 的 MAXIFS,由同一份豁免清單產生。
    # ⚠ 範圍結尾取實際最後一檔的列號、不寫死——2026-10-15 新增兩檔時這兩條是人工延伸到 24 的,
    #   改成自動後,日後新增股票就不會留下「公式只算到舊的最後一列」這種靜默漏算。
    _r0, _r1 = DATA_START_ROW, max(d['row'] for d in S)
    _rg = lambda col: f"'{TARGET_TAB}'!{col}{_r0}:{col}{_r1}"
    # ⚠ 不可用 MAXIFS(2026-10-30 實測於 Google Sheets 確認):
    #   MAXIFS/SUMIFS/COUNTIFS 的「<>條件」會把看起來像數字的文字做型別轉換,
    #   "<>00878" 被當成 "<>878",於是 00878 那列根本沒被排除,
    #   MAXIFS 回傳的是 00878 自己的占比(19.7%)而非個股最大值(6515 7.5%)
    #   → B8 變成 10 分、安全指數由 85 掉到 75、18_投資規則檢查 D9 寫成「偏高」。
    #   ⚠ 最陰的是**等於條件是好的**:COUNTIF(A:A,"00878") 數得到 1、A4="00878" 也是 TRUE,
    #     只有「<>」那條路壞掉——拿 COUNTIF 去試會得到假綠燈。
    #   SUMPRODUCT(MAX(...)) 用的是一般比較運算子(不經條件字串解析),兩個引擎都算對;
    #   SUMPRODUCT 本身會強制陣列運算,Excel 不需要 Ctrl+Shift+Enter。
    #   ⚠ 這條公式平時看不出對錯:Python 會把正確答案寫進快取,
    #     只有在 Excel／Google Sheets 開啟重算後才會現形(而那個重算結果會被存回雲端)。
    mx_formula = ("SUMPRODUCT(MAX(("
                  + f'{_rg("B")}<>"正二ETF")'
                  + "".join(f'*({_rg("A")}<>"{n}")' for n in SINGLE_MAX_EXEMPT)
                  + f'*{_rg("S")}))')
    # 全部參數與門檻讀 12_設定(唯一事實來源)
    cfg = read_settings(wb)
    cash, house = cfg["cash"], cfg["house"]
    mort, loan = cfg["mortgage"], cfg["loan"]
    e6 = F27 + house + cash - mort - loan
    h6 = (mort + loan) / (F27 + house)
    # 正二曝險比例:與 05_ETF分析 C12 同口徑(正二x2 ÷ 總曝險 B14)。
    # B14 = 原型 + 正二x2 + 現金 = (F27 - 正二) + 正二x2 + 現金 = F27 + 正二 + 現金
    lev_mv = cat.get('正二ETF', 0)
    lev_exp = (lev_mv * 2) / (F27 + lev_mv + cash) if (F27 + lev_mv + cash) else 0
    b5x = 20 if cash < cfg["cash_target"] else 0
    b6x = 15 if lev > cfg["lev_max"] else 0
    b7x = 10 if hi > cfg["hi_max"] else 0
    b8x = 10 if mx > cfg["single_max"] else 0
    b9x = 15 if h6 > 0.6 else 0
    safety = max(0, 100 - b5x - b6x - b7x - b8x - b9x - 5)
    stars = ("★★★★★" if safety >= 90 else "★★★★☆" if safety >= 80 else
             "★★★☆☆" if safety >= 70 else "★★☆☆☆" if safety >= 60 else "★☆☆☆☆")

    zin = zipfile.ZipFile(path_in)
    tabs = {t: _locate_sheet_part(zin, t) for t in (
        "01_Dashboard", TARGET_TAB, "05_ETF分析", "06_個股分析",
        "10_AI建議", "13_加碼分析", "14_買點排行榜", "15_安全指數", "17_重複曝險",
        "18_投資規則檢查")}
    X = {p: zin.read(p).decode("utf-8") for p in tabs.values()}
    sst = zin.read("xl/sharedStrings.xml").decode("utf-8")
    sis = [re.sub(r"<[^>]+>", "", x) for x in re.findall(r"<si>(.*?)</si>", sst, re.S)]
    appended = []

    def sidx(t):
        if t in sis:
            return sis.index(t)
        sis.append(t); appended.append(t)
        return len(sis) - 1

    def setstr(part, ref, text):
        xml = X[part]
        m = re.search(rf'<c r="{ref}"([^>]*?)>.*?</c>', xml, re.S)
        if not m:
            sys.exit(f"--full:找不到 {ref}。")
        s = re.search(r's="(\d+)"', m.group(1)).group(1)
        X[part] = xml[:m.start()] + f'<c r="{ref}" s="{s}" t="s"><v>{sidx(text)}</v></c>' + xml[m.end():]

    def C(part, ref, v, is_str=False):
        X[part] = _xml_cache(X[part], ref, v, is_str)

    def V(part, ref, v):
        X[part] = _xml_setnum(X[part], ref, v)

    def setf(part, ref, formula):
        """重寫公式格的 <f>(樣式保留,快取留給隨後的 C() 寫)。非公式格即中止。"""
        xml = X[part]
        m = re.search(rf'<c r="{ref}"([^>]*?)>(.*?)</c>', xml, re.S)
        if not m:
            sys.exit(f"--full:找不到儲存格 {ref},版面可能已改,停止。")
        if not re.search(r'<f[^>]*?/>|<f[^>]*?>.*?</f>', m.group(2), re.S):
            sys.exit(f"--full:{ref} 不是公式格,版面可能已改,停止以免寫壞。")
        s_attr = re.search(r's="(\d+)"', m.group(1)).group(1)
        X[part] = (xml[:m.start()]
                   + f'<c r="{ref}" s="{s_attr}"><f>'
                   + escape(formula, {'"': "&quot;"}) + "</f></c>"
                   + xml[m.end():])

    def setnote(part, ref, text):
        """把說明文字寫進「XML 中有該列、但列內沒有任何儲存格」的空列(03 的列30 之後)。
        ⚠ 不能用 setstr/_set_cell:那兩個遇到不存在的格會 sys.exit。
        ⚠ 找不到該列時只警告不中止——說明是附加資訊,不該讓整個排程掛掉。"""
        r_ = re.match(r"[A-Z]+(\d+)", ref).group(1)
        xml = X[part]
        cell = (f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">'
                + escape(text) + "</t></is></c>")
        m = re.search(rf'<c r="{ref}"[^>]*?(?:/>|>.*?</c>)', xml, re.S)
        if m:                                    # 該格已存在 → 整格換掉(冪等)
            X[part] = xml[:m.start()] + cell + xml[m.end():]
            return
        m = re.search(rf'<row r="{r_}"([^>]*?)(/>|>)', xml)
        if not m:
            print(f"  ⚠ {TARGET_TAB} 列{r_} 不存在,跳過口徑說明 {ref}")
            return
        if m.group(2) == "/>":                   # 自閉合空列 → 展開成有內容的列
            X[part] = (xml[:m.start()] + f'<row r="{r_}"{m.group(1)}>' + cell
                       + "</row>" + xml[m.end():])
        else:                                    # 已有其他格 → A 欄插最前,維持欄序遞增
            X[part] = xml[:m.end()] + cell + xml[m.end():]

    # 02:全公式快取
    p = tabs[TARGET_TAB]
    # G 欄＝市值 − 成本 − 假設賣出成本。用 IF(B=…) 而非寫死稅率,這樣就算沒跑 --full、
    # 只是在 Excel 裡改了類別,公式仍然正確;且與 Python 的 sell_cost() 同一個口徑。
    for d in S:
        r_ = d['row']
        setf(p, f"G{r_}",
             f'F{r_}-E{r_}-(INT(F{r_}*{SELL_FEE_RATE})'
             f'+INT(F{r_}*IF(B{r_}="個股",{SELL_TAX_STOCK},{SELL_TAX_ETF})))')
    for d in S:
        for col in "EFGHPQRS":
            C(p, f"{col}{d['row']}", d[col])
        # U 加碼建議:同 05 G 欄,只有「公式格」才刷快取,其餘列的手寫備註不動。
        if re.search(rf'<c r="U{d["row"]}"[^>]*?><f', X[p]):
            C(p, f"U{d['row']}", STOCK_ADVICE[_conc_judge(d['S'], cfg["single_max"])], True)

    # 列30 起:賺賠口徑說明(每次 --full 重寫,內容不會飄)
    for i, t in enumerate([
        "【賺賠口徑】G 欄「賺賠」已扣掉「假設現在全部賣出」的交易成本,與元大 App 的「損益」同口徑。",
        "　公式 ＝ 市值 − 持有成本 − INT(市值×0.1425%) − INT(市值×證交稅率);證交稅 ETF 0.1%、個股 0.3%,兩者皆無條件捨去。",
        "　⚠ 手續費刻意用全額 0.1425%,不是實際的 6 折折扣——那是券商 App 的保守估法,照抄才對得上(實測三檔逐元吻合)。",
        "　⚠ 16_資產歷史 的未實現損益仍是「市值 − 持有成本」、不扣交易成本(資產負債口徑)。兩者本就不同,不要互相對帳。",
        "　⚠ 若 App 的「持有成本」與 E 欄對不上,那是買賣紀錄早期不完整(例:00878 少 5,770),與本口徑無關。",
    ]):
        setnote(p, f"A{NOTE_ROW + i}", t)
    total_row = None
    m = re.search(r'<c r="E(\d+)"[^>]*><f[^>]*>SUM\(E', X[p])
    total_row = int(m.group(1)) if m else 27
    for ref, v in ((f"E{total_row}", E27), (f"F{total_row}", F27),
                   (f"G{total_row}", G27), (f"H{total_row}", H27), (f"S{total_row}", 1)):
        C(p, ref, v)

    # 01_Dashboard
    p = tabs["01_Dashboard"]
    setstr(p, "B3", date_str)
    for ref, v in (("E3", F27), ("B4", E27), ("E4", G27), ("H4", H27),
                   ("B5", house), ("B6", cash), ("E5", mort), ("H5", loan),
                   ("E6", e6), ("H6", h6), ("H3", safety)):
        C(p, ref, v)
    for rn, (cn, ratio) in {"11": ('高股息ETF', hi), "12": ('市值ETF', mkt),
                            "13": ('正二ETF', lev), "14": ('個股', stk),
                            "15": ('其他ETF', oth)}.items():
        C(p, f"B{rn}", cat.get(cn, 0))
        C(p, f"C{rn}", ratio)
    C(p, "D11", "偏高，停止新增" if hi > cfg["hi_max"] else "合理", True)
    C(p, "D12", "偏低，優先增加" if mkt < cfg["mkt_min"] else "合理", True)
    C(p, "D13", "偏高，暫停加碼" if lev > cfg["lev_max"] else
      ("可分批增加" if lev < LEV_LOWER else "合理"), True)
    C(p, "D14", "略高，留意集中度" if stk > STOCK_MAX else "合理", True)
    C(p, "D15", "觀察", True)
    t50, t62 = cfg["t0050"], cfg["t00662"]
    gap50 = int(t50 - N['0050']['sh']); gap62 = int(t62 - N['00662']['sh'])
    ai = [
        (f"0050 已達 {N['0050']['sh']:,.0f} 股，距離 {t50:,.0f} 股目標尚差 {gap50:,} 股"
         if gap50 > 0 else f"0050 已達成 {t50:,.0f} 股目標，依路線圖停止買入"),
        (f"00662 已達 {N['00662']['sh']:,.0f} 股，距 {t62:,.0f} 股目標尚差 {gap62:,} 股"
         if gap62 > 0 else f"00662 已達成 {t62:,.0f} 股目標"),
        f"高股息 ETF 比例 {hi:.1%}" + (f"，仍高於 {cfg['hi_max']:.0%} 上限，維持停止新增本金"
                                    if hi > cfg["hi_max"] else f"，低於 {cfg['hi_max']:.0%} 上限"),
        f"正二比例 {lev:.1%}" + (f"，已超過 {cfg['lev_max']:.0%} 上限，暫停加碼" if lev > cfg["lev_max"] else
                                (f"，位於 {LEV_LOWER:.0%}~{cfg['lev_max']:.0%} 目標區間"
                                 if lev >= LEV_LOWER else f"，低於 {LEV_LOWER:.0%} 目標區間下緣"))
        # 曝險是另一個口徑(正二x2÷總曝險),與上面的「占股票市值」併成同一行,不另占摘要欄位
        + f"；曝險 {lev_exp:.1%}" + (f"，已超過 {cfg['lev_exp_max']:.0%} 上限"
                                     if lev_exp > cfg["lev_exp_max"] else f"，低於 {cfg['lev_exp_max']:.0%} 上限"),
        f"最大單一持股(不含正二與豁免檔) {mx_d['name']}({mx:.1%})" + (f"，超過 {cfg['single_max']:.0%} 上限，留意集中度"
                                                if mx > cfg["single_max"] else ""),
        f"安全指數 {safety} 分;現金池 {cash:,.0f}(預留目標 {cfg['cash_target']:,.0f})",
    ]
    for i, t in enumerate(ai):
        setstr(p, f"B{18 + i}", t)

    # 05_ETF分析
    # ⚠ 列11~14 的**公式一個字都不改**(Jimmy 手動維護);2026-11-02 起只補寫它們的快取 <v>。
    #   B11=SUM(B4:B9)-B6-B7(原型)  B12=(B6+B7)(正二,**未加倍**)  B13='12_設定'!B6(現金)
    #   B14=B11+B12*2+B13(總曝險,正二在這裡才乘 2)
    #   標題列:B10=金額 C10=曝險比例 D10=成本比例(Jimmy 用詞,照抄勿改)
    #   C 欄=曝險比例(分母 B14,C12 分子乘 2)  D 欄=成本比例(分母 SUM(B11:B13))
    #   兩欄是兩種口徑、各自加總 100%(目前 C=50:39:11、D=62:25:14),**不要「修正」成一致**。
    #   (2026-10-02 Jimmy 重構定案。⚠B12 以前是 (B6+B7)*2 已加倍,現在沒有,勿沿用舊假設;
    #    D12/D13 原為共用公式已拆成獨立格,否則改 D12 會把 D13 連帶推成錯的相對參照)
    #   快取改由本腳本刷新(見下方「列11~14 快取」):先前只在 Jimmy 開檔重算時才更新,
    #   排程跑完當天讀到的是上次開檔的舊值——2026-11-02 我就因此報錯了曝險比例(拿到 10/30 的數字)。
    #   口徑完全照這幾條公式走,不另訂一套,所以 Excel 重算後值不會變(已驗證冪等)。
    #   注意別跟下面 01_Dashboard 的 C(p,"D11"/"D12"/"D13",...) 搞混,那是另一張分頁的同名儲存格。
    p = tabs["05_ETF分析"]
    lev_ex = cat.get('正二ETF', 0) - N['00663L']['F']
    for rn, v in {"4": cat.get('高股息ETF', 0), "5": cat.get('市值ETF', 0), "6": lev_ex,
                  "7": N['00663L']['F'], "8": cat.get('其他ETF', 0),
                  "9": cat.get('個股', 0)}.items():
        C(p, f"B{rn}", v)
        C(p, f"C{rn}", v / F27)
    C(p, "F4", "偏高" if hi > cfg["hi_max"] else "合理", True)
    C(p, "F5", "偏低" if mkt < cfg["mkt_min"] else "合理", True)
    r6 = lev_ex / F27
    C(p, "F6", "偏高" if r6 > cfg["lev_max"] else
      ("可分批增加" if r6 < LEV_LOWER else "合理"), True)
    C(p, "F8", "略高" if oth > 0.05 else "合理", True)
    # 目標欄現為引用 12_設定 的公式,快取一併刷新
    C(p, "E4", cfg["hi_max"]); C(p, "D5", cfg["mkt_min"]); C(p, "E6", cfg["lev_max"])

    # 列11~14 快取(公式不動,只重算 <v>)。每個值都照該格公式算,不自創口徑:
    #   B11=SUM(B4:B9)-B6-B7  B12=(B6+B7)  B13='12_設定'!B6  B14=B11+B12*2+B13
    #   C 欄=ROUND(該列/B14, 2)  ← **公式本來就先四捨五入到小數 2 位**,
    #        所以 C14 那串三個數字相加可能是 101,那是公式的設計、不是算錯。
    #   D 欄=該列 ÷ SUM(B11:B13)(成本口徑,分母與 C 欄的 B14 不同,刻意不一致)
    #   C14 是 shared 公式主格、D14 共用同一個 si;_xml_cache 只換 <v>,<f> 原樣保留。
    b6v, b7v = lev_ex, N['00663L']['F']
    e11, e12, e13 = F27 - b6v - b7v, b6v + b7v, cash     # SUM(B4:B9) 就是 F27
    e14 = e11 + e12 * 2 + e13
    e_cost = e11 + e12 + e13
    exp_r = [_xlround(v / e14, 2) for v in (e11, e12 * 2, e13)] if e14 else [0, 0, 0]
    cost_r = [v / e_cost for v in (e11, e12, e13)] if e_cost else [0, 0, 0]
    for ref, v in (("B11", e11), ("B12", e12), ("B13", e13), ("B14", e14),
                   ("C11", exp_r[0]), ("C12", exp_r[1]), ("C13", exp_r[2]),
                   ("D11", cost_r[0]), ("D12", cost_r[1]), ("D13", cost_r[2])):
        C(p, ref, v)
    _ratio = lambda xs: ":".join(f"{_xlround(x * 100):.0f}" for x in xs)
    C(p, "C14", _ratio(exp_r), True); C(p, "D14", _ratio(cost_r), True)
    print(f"  ✓ 05_ETF分析 列11~14 快取:曝險 {_ratio(exp_r)}｜成本 {_ratio(cost_r)}")
    X[p], _ed_last, _ed_n = _write_etf_detail(X[p], S, F27)
    if _ed_n:
        print(f"  ✓ 05_ETF分析 持股明細:{_ed_n} 檔,列{ETF_DETAIL_START}~{_ed_last}")

    # 06_個股分析(列4起 ↔ 02 個股與其後各列;F 欄為 shared 公式,逐列刷快取)
    p = tabs["06_個股分析"]
    # ⚠ 原為 d['row'] >= 14（假設 03 的個股一定排在列14 之後）。2026-10-15 新增兩檔 ETF
    #   後該假設即失效：附加在尾端會被當成個股、插在前面則會把 ETF 擠進個股區段。
    #   改用類別判斷，與 03 的列順序完全脫鉤。
    st04 = [d for d in S if d['cat'] == '個股']
    for i, d in enumerate(st04):
        r = 4 + i
        C(p, f"B{r}", d['F']); C(p, f"C{r}", d['S'])
        C(p, f"D{r}", d['G']); C(p, f"E{r}", d['H'])
        judge = _conc_judge(d['S'], cfg["single_max"])
        C(p, f"F{r}", judge, True)
        # G 加碼建議:只有「公式格」才刷快取(2026-12-03 起 6515 跟著 F 欄判斷);
        #   其餘列是人手寫的配置備註,一律不動。文字須與格內公式一致,否則快取與重算會不同。
        if re.search(rf'<c r="G{r}"[^>]*?><f', X[p]):
            C(p, f"G{r}", STOCK_ADVICE[judge], True)

    # (原 08_投資路線圖 已於 2026-12-04 依 Jimmy 指示刪除;三個目標股數仍由 18_投資規則檢查 使用)

    # 10_AI建議(理由文字)
    p = tabs["10_AI建議"]
    setstr(p, "D4", f"目前 {N['0050']['sh']:,.0f} 股，距離目標尚差 {max(gap50,0):,} 股"
           if gap50 > 0 else f"已達成 {t50:,.0f} 股目標")
    setstr(p, "D7", f"00631L 已增加至 {N['00631L']['sh']:,.0f} 股，需避免槓桿過度")

    # 13_加碼分析(列4起 ↔ 02 列3起)
    p = tabs["13_加碼分析"]
    for i, d in enumerate(S):
        r = 4 + i
        C(p, f"C{r}", d['px']); C(p, f"D{r}", d['buy'])
        C(p, f"E{r}", d['P']);  C(p, f"F{r}", d['S'])
        h = (5 if d['name'] in ("0050", "00662") else 4 if d['name'] == "台積電" else
             1 if d['cat'] == "高股息ETF" or d['name'] == "6515" else
             3 if d['cat'] == "正二ETF" else 2)
        C(p, f"H{r}", h)
        C(p, f"I{r}", "優先布局" if h >= 5 else "可布局" if h >= 4 else
          "分批觀察" if h >= 3 else "停止新增" if h == 1 else "觀察", True)

    # 14_買點排行榜(E 快取 + D 現價快照;寶雅已於 2026-07-28 出清移除)
    p = tabs["14_買點排行榜"]
    for ref, n in (("E4", "0050"), ("E5", "00662"), ("E6", "台積電"), ("E7", "00631L"),
                   ("E8", "聯發科"), ("E10", "6515")):
        C(p, ref, N[n]['S'])
    C(p, "E9", hi)
    for ref, n in (("D4", "0050"), ("D5", "00662"), ("D6", "台積電"), ("D7", "00631L"),
                   ("D8", "聯發科"), ("D10", "6515")):
        V(p, ref, N[n]['px'])

    # 15_安全指數
    p = tabs["15_安全指數"]
    setf(p, "B8", f"IF({mx_formula}>'{SETTINGS_TAB}'!B16,10,0)")
    for ref, v in (("B2", safety), ("B5", b5x), ("B6", b6x), ("B7", b7x),
                   ("B8", b8x), ("B9", b9x)):
        C(p, ref, v)
    C(p, "D2", stars, True)
    setstr(p, "D8", f"不含正二與豁免檔({'/'.join(SINGLE_MAX_EXEMPT)}),"
                    f"最大單一持股為 {mx_d['name']}(約 {mx:.1%})")

    # 17_重複曝險
    p = tabs["17_重複曝險"]
    for i, n in enumerate(("台積電", "鴻海", "聯發科", "台達電", "6515")):
        r = 4 + i
        C(p, f"B{r}", N[n]['F']); C(p, f"D{r}", N[n]['F']); C(p, f"E{r}", N[n]['S'])

    # 18_投資規則檢查
    p = tabs["18_投資規則檢查"]
    setf(p, "B9", mx_formula)
    for ref, v in (("B4", N['0050']['sh']), ("B5", N['00662']['sh']),
                   ("B6", N['台積電']['sh']), ("B7", hi), ("B8", lev),
                   ("B9", mx), ("B10", cash),
                   ("C4", cfg["t0050"]), ("C5", cfg["t00662"]), ("C6", cfg["ttsmc"]),
                   ("C7", cfg["hi_max"]), ("C8", cfg["lev_max"]),
                   ("C9", cfg["single_max"]), ("C10", cfg["cash_target"])):
        C(p, ref, v)
    C(p, "D4", "達標" if N['0050']['sh'] >= cfg["t0050"] else "未達標", True)
    C(p, "D5", "達標" if N['00662']['sh'] >= cfg["t00662"] else "未達標", True)
    C(p, "D6", "達標" if N['台積電']['sh'] >= cfg["ttsmc"] else "未達標", True)
    C(p, "D7", "偏高" if hi > cfg["hi_max"] else "OK", True)
    C(p, "D8", "偏高" if lev > cfg["lev_max"] else "OK", True)
    C(p, "D9", "偏高" if mx > cfg["single_max"] else "OK", True)
    C(p, "D10", "OK" if cash >= cfg["cash_target"] else "不足", True)

    # sharedStrings
    if appended:
        sst = sst.replace("</sst>", "".join(f"<si><t>{escape(t)}</t></si>" for t in appended) + "</sst>")
        m = re.search(r'uniqueCount="(\d+)"', sst)
        if m:
            sst = sst.replace(m.group(0), f'uniqueCount="{int(m.group(1)) + len(appended)}"')

    # 02_每日漲跌:依 16_資產歷史 重建整張 sheetData(公式＋快取,列數隨歷史成長)
    # 2026-08-27 Jimmy 要求(先在此分頁測試):
    #   1. A欄日期改由新到舊排序(最新在最上面)
    #   2. 報酬日曆整批搬到最上面——本月月曆+本月長條圖放最頂端,再來才是「每日總市值與損益
    #      變化」標題/表格/折線圖,再往下依序是上月、6月、5月...月曆(跟 03_國泰漲跌 一樣
    #      「往回堆疊到最早完整月份」邏輯,見 _month_seq_desc)
    hist_rows = []
    hws = wb[HIST_TAB]
    for r in range(2, hws.max_row + 1):
        dt = hws.cell(r, 1).value
        if dt is None:
            continue
        fl = hws.cell(r, 9).value                                      # 淨投入 I(可能沒有)
        dv = hws.cell(r, 10).value                                     # 配息 J(可能沒有)
        hist_rows.append((str(dt)[:10], float(hws.cell(r, 2).value),   # 市值 B
                          float(hws.cell(r, 3).value),                 # 成本 C
                          float(hws.cell(r, 4).value),                 # 損益 D
                          float(fl) if isinstance(fl, (int, float)) else None,
                          float(dv) if isinstance(dv, (int, float)) else None))
    # 歷史表自 2026-10-01 起是「新到舊」儲存,但程式內部一律用「舊到新」(hist[0]=最早),
    # 所以讀進來一定要重新排序;排序後就不受儲存順序影響,哪天再翻回去也不會壞
    hist_rows.sort(key=lambda r: _hist_sort_key(r[0]))
    # 百分比樣式索引動態取自 16_資產歷史 報酬率欄(E),避免寫死索引隨 styles 漂移而失準
    try:
        pct_style = wb[HIST_TAB]["E2"].style_id
    except Exception:
        pct_style = 11
    daily_part = _locate_sheet_part(zin, DAILY_TAB)
    dxml = zin.read(daily_part).decode("utf-8")

    month_seq = _month_seq_desc(hist_rows)   # [(y,m), ...] 由新到舊,排除最早零碎月份
    slots = []                               # [(marker, cal_dict), ...]
    for idx, (y, m) in enumerate(month_seq):
        g = _month_calendar_grid(hist_rows, y, m)
        if not (g and g["all_days"]):
            continue
        marker = ("本月逐日損益(長條圖)" if idx == 0 else
                  "上月逐日損益(長條圖)" if idx == 1 else f"{y}年{m}月逐日損益(長條圖)")
        slots.append((marker, g))

    base_styles_xml = zin.read("xl/styles.xml").decode("utf-8")
    cal_styles_xml = base_styles_xml
    # 手機版 Google 試算表切暗色主題時,「無填色」+主題相對字色(theme="1")的儲存格會變成
    # 暗底暗字看不到(2026-08-27 Jimmy 從 iPhone 反映)。改用明確白底黑字的安全版本樣式,
    # 取代日期欄/表頭(原樣式 5)、單日報酬率欄(pct_style)這兩組受影響的樣式
    cal_styles_xml, safe_txt_style = _ensure_readable_text_style(cal_styles_xml, 5)
    cal_styles_xml, safe_pct_style = _ensure_readable_text_style(cal_styles_xml, pct_style)
    # 報酬日曆的金額格(num 角色)沿用樣式9,但樣式9原本的字色是明確白字(配淺藍底)——這組
    # 白字配淺藍底本身在任何主題下都幾乎看不到,是每日表格 B~F 欄同一個舊問題,只是報酬
    # 日曆這邊之前沒有一併修過;這裡改成黑字、保留原本淺藍底(跟每日表格風格一致)
    _num_font_id = _get_xf_font_id(cal_styles_xml, 9)
    cal_styles_xml, _num_black_font = _ensure_font_color(cal_styles_xml, _num_font_id, "FF000000", bold=False)
    cal_styles_xml, safe_num_style = _ensure_style_variant(cal_styles_xml, 9, font_id=_num_black_font)
    blocks, merge_cells, condfmts = [], [], []
    placed = []      # (marker, cal, start_row, last_row, title_style_id, txt_style_id)
    row_cursor = 1

    def _emit_calendar(marker, g):
        nonlocal cal_styles_xml, row_cursor
        cal_styles_xml, cal_pct_numfmt = _ensure_numfmt(cal_styles_xml, "0.0%")
        cal_styles_xml, cal_pct_base = _ensure_numfmt_style(cal_styles_xml, safe_pct_style, cal_pct_numfmt)
        # 金額格(每日/週損益/月損益)套千分位;與百分比同一套 append-only 機制,樣式索引動態產生勿寫死
        cal_styles_xml, cal_amt_numfmt = _ensure_numfmt(cal_styles_xml, CAL_AMT_FMT)
        cal_styles_xml, cal_num_base = _ensure_numfmt_style(cal_styles_xml, safe_num_style, cal_amt_numfmt)
        cal_styles_xml, style_map = _ensure_calendar_grid_styles(
            cal_styles_xml, {"title": 58, "txt": safe_txt_style, "num": cal_num_base, "pct": cal_pct_base},
            color=CAL_GRID_COLOR_CURRENT)
        start_row = row_cursor
        rows_xml, mc, cf, last_row = _build_calendar_rows(g, start_row, style_map)
        blocks.append(rows_xml); merge_cells.append(mc); condfmts.append(cf)
        placed.append((marker, g, start_row, last_row, style_map["title"], style_map["txt"]))
        row_cursor = last_row + 2

    # 1. 本月月曆(如果有)搬到最上面
    if slots:
        _emit_calendar(*slots[0])

    # 2. 每日總市值與損益變化:標題+表格(A欄新到舊排序)
    daily_title_row = row_cursor
    daily_rows_xml, daily_info = _build_daily_sheetdata_desc(
        hist_rows, safe_pct_style, daily_title_row, txt_style=safe_txt_style)
    blocks.append(daily_rows_xml)
    row_cursor = daily_info["base_row"] + 2

    # 3. 其餘月份月曆(上月、6月、5月...),維持原本相對順序
    for marker, g in slots[1:]:
        _emit_calendar(marker, g)

    daily_sheetdata = "".join(blocks)

    # 月損益表:排在「每日總市值與損益走勢」折線圖正下方(同 I 欄)。起始列由折線圖的
    # 實際高度動態算出,圖改大小或每日表位移都會自動跟著走;量不到高度就整張跳過,
    # 不硬猜列號(寧可沒有這張表,也不要疊在圖上面)。
    monthly_info = None
    _dw_probe = zin.read(_locate_chart_parts(zin, DAILY_TAB)["drawing_path"]).decode("utf-8")
    _line_path = _find_chart_by_marker(
        zin, _locate_chart_parts(zin, DAILY_TAB)["chart_by_rid"], LINE_CHART_MARKER, unique=True)
    _line_rid = next((rid for rid, pth in _locate_chart_parts(zin, DAILY_TAB)["chart_by_rid"].items()
                      if pth == _line_path), None)
    _span = _chart_row_span(_dw_probe, _line_rid) if _line_rid else None
    _months = _monthly_pnl(hist_rows)
    if _span and _months:
        cal_styles_xml, _m_pct_fmt = _ensure_numfmt(cal_styles_xml, "0.0%")
        cal_styles_xml, _m_pct = _ensure_numfmt_style(cal_styles_xml, safe_pct_style, _m_pct_fmt)
        cal_styles_xml, _m_amt_fmt = _ensure_numfmt(cal_styles_xml, CAL_AMT_FMT)
        cal_styles_xml, _m_num = _ensure_numfmt_style(cal_styles_xml, safe_num_style, _m_amt_fmt)
        _bench, _bench_basis = _benchmark_monthly_returns([(x[0], x[1]) for x in _months])
        # 合計列的 MWR:整段期間(最早→最新)一次解 IRR,不可由各月 MWR 連乘
        _d0 = _parse_rec_date(_hist_sort_key(hist_rows[0][0]))
        _d1 = _parse_rec_date(_hist_sort_key(hist_rows[-1][0]))
        _fl = _mwr_flows(hist_rows)          # 與 _monthly_pnl 的 net_f 同一個定義
        _mwr_all = _irr(hist_rows[0][1], hist_rows[-1][1], _fl, (_d1 - _d0).days)
        m_cells, m_span = _build_monthly_pnl_cells(
            _months, daily_title_row + _span + MONTHLY_GAP,
            {"title": "58", "txt": safe_txt_style, "num": _m_num, "pct": _m_pct},
            bench=_bench, mwr_all=_mwr_all, bench_basis=_bench_basis)
        daily_sheetdata = _merge_cells_into_sheetdata(daily_sheetdata, m_cells)
        monthly_info = {"rows": m_span, "months": len(_months),
                        "total": sum(x[2] for x in _months)}

    daily_sheetdata, cal_styles_xml = _fix_daily_value_style(
        daily_sheetdata, hist_rows, cal_styles_xml,
        data_start=daily_info["agg_row"], data_end=daily_info["base_row"])
    daily_sheetdata, cal_styles_xml, title_merge_ref = _center_daily_title(
        daily_sheetdata, cal_styles_xml, title_row=daily_title_row)
    merge_cells.append(title_merge_ref)
    # 個別儲存格字級微調:累計說明(A24)9級、表頭「單日損益漲跌」(D23)8級
    # (2026-08-29 Jimmy 手動示範過,寫進規則讓每次自動重建都保留)
    daily_sheetdata, cal_styles_xml = _apply_cell_font_sizes(
        daily_sheetdata, cal_styles_xml,
        [(f"A{daily_info['agg_row']}", 9), (f"D{daily_info['header_row']}", 8)])
    # G欄條件式格式(±3%/4%/5%黃底、正紅負綠)延伸到加總列(G24,2026-08-29 Jimmy 要求),
    # 不含 base_row(最早一天原始資料,G 欄本來就留空,沒有值可套用)
    g_condfmt_xml, cal_styles_xml = _g_column_condfmt(
        hist_rows, cal_styles_xml,
        data_start=daily_info["agg_row"], data_end=daily_info["data_end"])
    condfmts.append(g_condfmt_xml)
    # D24(加總列的累計損益漲跌):正紅負綠(2026-08-29 Jimmy 要求)
    d_agg_condfmt_xml, cal_styles_xml = _updown_color_condfmt(
        f"D{daily_info['agg_row']}", cal_styles_xml)
    condfmts.append(d_agg_condfmt_xml)
    if placed:
        # 每月報酬日曆標題儲存格:黃底＋黑字＋粗體(2026-08-27 Jimmy 要求,比照 03_國泰漲跌)
        daily_sheetdata, cal_styles_xml = _highlight_calendar_titles(
            daily_sheetdata, [(p[4], p[2]) for p in placed], cal_styles_xml)
        # 報酬日曆手動備註(MAIN_DAY_NOTES,目前是空的,比照 03_國泰漲跌 的機制,
        # 2026-08-29 Jimmy 要求先建好)
        daily_sheetdata, cal_styles_xml = _apply_calendar_day_notes(
            daily_sheetdata, placed, cal_styles_xml, MAIN_DAY_NOTES)
    daily_sheetdata = DAILY_COLS + '<sheetData>' + daily_sheetdata + '</sheetData>'
    dxml = re.sub(r"<cols>.*?</sheetData>", daily_sheetdata, dxml, flags=re.S)
    # mergeCells 必須排在 conditionalFormatting 之前(OOXML 節點順序規範),兩者都插在
    # </sheetData> 之後、<drawing> 之前;先清掉舊的(可能因月曆區塊數量改變而有殘留)
    # 再整批插入(冪等,不論有幾個月曆都正確)
    mergeCells_xml = f'<mergeCells count="{len(merge_cells)}">{"".join(merge_cells)}</mergeCells>'
    condfmt_xml = "".join(condfmts)
    for tag, block in (("mergeCells", mergeCells_xml), ("conditionalFormatting", condfmt_xml)):
        dxml = re.sub(rf"<{tag}[ >].*?</{tag}>", "", dxml, flags=re.S)
        dxml = dxml.replace("<drawing ", block + "<drawing ")

    # 00_正二分析:由 TWSE 抓 00631L/00685L 收盤重建整張 sheetData
    lev2_part, lev2_xml = _refresh_lev2(zin) if LEV2_ENABLED else (None, None)
    # 07_阿良資產負債表:03 現值 + 12_設定 參數整張重建
    bal_part, bal_xml, bal = (_refresh_lev2bal(zin, wb, S, date_str) if LEV2BAL_ENABLED
                              else (None, None, None))

    repl = {p: x.encode("utf-8") for p, x in X.items()}
    repl["xl/sharedStrings.xml"] = sst.encode("utf-8")
    repl[daily_part] = dxml.encode("utf-8")
    if cal_styles_xml is not None:
        repl["xl/styles.xml"] = cal_styles_xml.encode("utf-8")
    new_parts = {}

    # 折線圖(總市值/未實現損益/單日損益漲跌真實):用內容指紋動態定位既有 chart 檔,取代寫死
    # "chart5.xml" 的舊判斷(該假設已證實會漂移:Excel 重新存檔會把 chart part 重新編號)
    chart_parts = _locate_chart_parts(zin, DAILY_TAB)
    line_chart_path = _find_chart_by_marker(zin, chart_parts["chart_by_rid"], LINE_CHART_MARKER, unique=True)
    if line_chart_path and len(hist_rows) > 1:
        repl[line_chart_path] = _build_daily_chart_xml_desc(
            hist_rows, DAILY_TAB, daily_info["header_row"],
            daily_info["data_start"], daily_info["data_end"]).encode("utf-8")

    # 報酬日曆長條圖:「本月」「上月」固定欄位(marker 字串不隨月份變動,只有資料變動)、
    # 更舊的月份用「YYYY年M月」固定欄位(該月份身分不會隨時間改變)。各自首次(bootstrap)
    # 新增 chart 檔+drawing anchor+rels+Content_Types,之後只覆寫內容並跟著對應月曆表格
    # 同步更新錨點列號。若同一次執行內多個都要 bootstrap,後面那個要看得到前面剛新增的
    # rId/chart 編號,故用區域變數手動串接狀態,不透過尚未寫出的 zip 檔案。
    dw_xml = zin.read(chart_parts["drawing_path"]).decode("utf-8")
    drels_xml = zin.read(chart_parts["drawing_rels_path"]).decode("utf-8")
    chart_by_rid = dict(chart_parts["chart_by_rid"])
    ct_xml = zin.read("[Content_Types].xml").decode("utf-8")
    ct_changed = False

    # 折線圖的錨點原本固定在檔案最上面(col=8/row=1),報酬日曆搬到最上面後改跟著每日表格
    # 標題列走(欄位維持原本的 I 欄=col 8,避開長條圖固定用的 H 欄),2026-08-27 Jimmy 要求
    if line_chart_path:
        line_rid = next((rid for rid, p in chart_by_rid.items() if p == line_chart_path), None)
        if line_rid:
            dw_xml = _update_calendar_bar_anchor(dw_xml, line_rid, daily_title_row - 1, col=8)

    def _apply_bar_slot(marker, cal_slot, anchor_row, cal_start_row):
        nonlocal dw_xml, drels_xml, chart_by_rid, ct_xml, ct_changed
        if not (cal_slot and cal_slot["all_days"]):
            return
        bar_xml = _build_calendar_bar_chart_xml(
            cal_slot, marker, tab=DAILY_TAB, start_row=cal_start_row).encode("utf-8")
        existing_path = None
        for p in chart_by_rid.values():
            content = new_parts.get(p) or (zin.read(p) if p in zin.namelist() else None)
            if content and marker in content.decode("utf-8"):
                existing_path = p
                break
        if existing_path:
            repl[existing_path] = bar_xml
            bar_rid = next(rid for rid, p in chart_by_rid.items() if p == existing_path)
            dw_xml = _update_calendar_bar_anchor(dw_xml, bar_rid, anchor_row)
        else:
            existing_nums = [int(m.group(1)) for n in (set(zin.namelist()) | set(new_parts))
                              for m in [re.match(r"xl/charts/chart(\d+)\.xml$", n)] if m]
            new_chart_path = f"xl/charts/chart{max(existing_nums, default=0) + 1}.xml"
            new_parts[new_chart_path] = bar_xml
            existing_rids = [int(rm) for rm in re.findall(r'Id="rId(\d+)"', drels_xml)]
            new_rid = f"rId{max(existing_rids, default=0) + 1}"
            rel_type = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart"
            new_rel = (f'<Relationship Id="{new_rid}" Type="{rel_type}" '
                       f'Target="../charts/{new_chart_path.split("/")[-1]}"/>')
            drels_xml = drels_xml.replace("</Relationships>", new_rel + "</Relationships>")
            dw_xml = dw_xml.replace(
                "</xdr:wsDr>", _build_bar_chart_anchor_xml(new_rid, anchor_row) + "</xdr:wsDr>")
            chart_by_rid[new_rid] = new_chart_path
            ct_override = ('<Override ContentType="application/vnd.openxmlformats-officedocument.'
                            f'drawingml.chart+xml" PartName="/{new_chart_path}"/>')
            ct_xml = ct_xml.replace("</Types>", ct_override + "</Types>")
            ct_changed = True
            print(f"  ⚙ [報酬日曆] 首次建立長條圖:新增 {new_chart_path}({marker})")

    # 長條圖左上角固定對齊該月報酬日曆的標題列、H欄(2026-08-27 Jimmy 要求),0-indexed 需減 1
    for marker, g, start_row, last_row, _title_style_id, _txt_style_id in placed:
        _apply_bar_slot(marker, g, start_row - 1, start_row)
    repl[chart_parts["drawing_path"]] = dw_xml.encode("utf-8")
    repl[chart_parts["drawing_rels_path"]] = drels_xml.encode("utf-8")
    if ct_changed:
        repl["[Content_Types].xml"] = ct_xml.encode("utf-8")

    if lev2_part:
        repl[lev2_part] = lev2_xml.encode("utf-8")
    if bal_part:
        repl[bal_part] = bal_xml.encode("utf-8")
    with zipfile.ZipFile(path_out, "w") as zout:
        for info in zin.infolist():
            data = repl.get(info.filename)
            if data is None:
                data = zin.read(info.filename)
            zout.writestr(info, data, compress_type=info.compress_type)
        for path, data in new_parts.items():
            zout.writestr(path, data)
    zin.close()

    # 自檢:平時(steady-state)namelist 應完全相同;首次建立長條圖那一次(bootstrap)允許
    # 新增在 new_parts 白名單內的成員,其餘一律不得增減
    from xml.dom import minidom
    za, zb = zipfile.ZipFile(path_in), zipfile.ZipFile(path_out)
    added = set(zb.namelist()) - set(za.namelist())
    removed = set(za.namelist()) - set(zb.namelist())
    assert not removed, f"--full:元件被移除!{removed}"
    assert added <= set(new_parts), f"--full:意外新增元件 {added - set(new_parts)}"
    changed = [n for n in za.namelist() if za.read(n) != zb.read(n)] + list(added)
    assert set(changed) <= set(repl) | set(new_parts), f"--full:意外變動 {set(changed) - (set(repl) | set(new_parts))}"
    for n in changed:
        minidom.parseString(zb.read(n))
    za.close(); zb.close()
    openpyxl.load_workbook(path_out, keep_vba=True)   # 可開檔驗證
    return changed, dict(F27=F27, hi=hi, lev=lev, mx=f"{mx_d['name']} {mx:.1%}", safety=safety,
                         bal=bal)


# ========================= 同步 =========================
def fmt(v):
    if v is None:
        return "(空)"
    return f"{v:,}" if isinstance(v, int) else f"{v:,.2f}"


def sync(args):
    creds = get_creds()
    sheet_name, date_headers, src, src_order = read_source(creds)
    print(f"[來源] 股價試算/{sheet_name},共 {len(src)} 檔;"
          f"日期欄 {date_headers[0]}~{date_headers[3]}")

    workdir = tempfile.mkdtemp(prefix="wealth_os_")
    drive, meta, path, backup = download_xlsm(creds, workdir)
    print(f"[目標] {meta['name']}(雲端最後修改 {meta['modifiedTime']})")
    print(f"[備份] {backup}")

    wb = openpyxl.load_workbook(path, keep_vba=True)   # 只讀:預覽與列定位
    if TARGET_TAB not in wb.sheetnames:
        sys.exit(f"xlsm 內找不到分頁「{TARGET_TAB}」。")
    ws = wb[TARGET_TAB]
    if str(ws.cell(HEADER_ROW, 1).value).strip() != "股票":
        sys.exit(f"「{TARGET_TAB}」A{HEADER_ROW} 不是「股票」,版面可能已改,停止以免寫壞。")

    xl_rows = {}
    for r in range(DATA_START_ROW, ws.max_row + 1):
        label = ws.cell(r, 1).value
        if label is None or str(label).strip() in ("", "合計"):
            continue
        # ⚠ 與 full_refresh 同一個理由:合計列之後的口徑說明(A 欄有字、C/D 空)不是持股。
        #   只看 A 欄會讓它們被列進「只在 xlsm、股價試算已無」的警告裡(2026-10-28 實際發生)。
        if not isinstance(ws.cell(r, 3).value, (int, float)) \
                or not isinstance(ws.cell(r, 4).value, (int, float)):
            continue
        xl_rows[to_code(label)] = r

    only_src = [c for c in src_order if c not in xl_rows]
    only_xl = [c for c in xl_rows if c not in src]
    common = [c for c in src_order if c in xl_rows]

    # ---------- 預覽 ----------
    print(f"\n更新明細(共同 {len(common)} 檔;C買進價/D股數/L現價 舊→新):")
    for code in common:
        s, r = src[code], xl_rows[code]
        old = (ws.cell(r, 3).value, ws.cell(r, 4).value, ws.cell(r, 12).value)
        new = (s["buy"], s["shares"], s["price"])
        mark = "" if all(num(str(o)) == n for o, n in zip(old, new)) else "  *"
        print(f"  列{r:>2} {code:>7} {str(s['label']):　<5}"
              f" C {fmt(num(str(old[0])))}→{fmt(new[0])}"
              f" | D {fmt(num(str(old[1])))}→{fmt(new[1])}"
              f" | L {fmt(num(str(old[2])))}→{fmt(new[2])}{mark}")
    print(f"  另同步:I~K 歷史價與標頭({date_headers[0]}、{date_headers[1]}、{date_headers[2]})、"
          f"L 標頭({date_headers[3]}現價)、M購入數/N購入成本/O平均股價、A1 標題")
    if only_src:
        print(f"\n⚠ 只在股價試算、xlsm 缺列(不自動新增,請人工加列):{', '.join(only_src)}")
    if only_xl:
        print(f"⚠ 只在 xlsm、股價試算已無(不自動刪除,請人工處理):{', '.join(only_xl)}")

    date_str = getattr(args, "date", None) or f"{datetime.now():%Y/%m/%d}"

    # 偵測持股變動 → 自動補登投資日誌(均價=成本差/股數差,即含手續費均價)
    try:
        splits = read_splits(creds)
    except Exception as e:                  # 讀不到分割表 → 分割會照舊被當成「⚠ 買賣紀錄缺」(大聲,不靜默)
        print(f"⚠ 讀取「{SPLIT_TAB}」失敗({e}),本次不辨識分割")
        splits = {}
    d_sync = _parse_rec_date(date_str)
    trades = []
    for code in common:
        s, r = src[code], xl_rows[code]
        old_sh = num(str(ws.cell(r, 4).value or 0)) or 0
        old_buy = num(str(ws.cell(r, 3).value or 0)) or 0
        dq = (s["shares"] or 0) - old_sh
        if abs(dq) < 1:
            continue
        dcost = (s["buy"] or 0) * (s["shares"] or 0) - old_buy * old_sh
        sp = _is_split_change(splits, code, d_sync, old_sh, s["shares"] or 0, dcost) if d_sync else None
        if sp:
            print(f"[日誌] {s['label']} 股數 {old_sh:,.0f}→{s['shares']:,.0f} 為 {sp[0]:%Y/%m/%d} 1拆{sp[1]} 分割"
                  f"(成本不變),不是交易,不列入日誌")
            continue
        sd = _is_stock_dividend_change(code, d_sync, old_sh, s["shares"] or 0, dcost) if d_sync else None
        if sd:
            print(f"[日誌] {s['label']} 股數 {old_sh:,.0f}→{s['shares']:,.0f} 為 {sd[0]:%Y/%m/%d} {sd[1]}配股"
                  f"(成本不變、TWSE 有除權),不是交易,不列入日誌")
            continue
        px = round(abs(dcost / dq), 2) if dq else 0
        trades.append({"label": s["label"], "code": code, "act": "買進" if dq > 0 else "賣出",
                       "qty": abs(dq), "px": px, "amt": round(abs(dcost))})
    if trades:
        for t in trades:
            print(f"[日誌] 偵測 {t['label']} {t['act']} {t['qty']:,.0f} 股 @ {t['px']}(含費)")

    # 11_投資日誌:依「股票買賣紀錄」整張重建;偵測到的變動有對應紀錄就不另補
    log_rows, flows, divs = None, None, None
    try:
        records = read_trade_records(creds)
        flows = compute_daily_flows(records)
        divs = compute_daily_dividends(creds, records)
        held = {to_code(ws.cell(r, 1).value): str(ws.cell(r, 1).value).strip() for r in xl_rows.values()}
        hdates = [_parse_rec_date(_hist_sort_key(v)) for (v,) in
                  wb[HIST_TAB].iter_rows(min_row=2, max_col=1, values_only=True) if v]
        d_now = _parse_rec_date(date_str)
        prev_date = max((d for d in hdates if d and d < d_now), default=None)
        existing = read_trade_log(wb)
        log_rows, lst = build_trade_log(records, existing, held, trades, prev_date, date_str,
                                        splits=splits)
        print(f"[日誌] 依{TRADE_REC_TAB}重建 {LOG_TAB}:{len(existing)} → {len(log_rows)} 列"
              f"(買賣紀錄 {lst['records']} 筆,自 {TRADE_LOG_SINCE})")
        for m in lst["missing_new"]:
            print(f"  ⚠ {m['label']} {m['act']} {m['qty']:,.0f} 股 買賣紀錄找不到,先以含費均價 {m['px']} 補登")
        if lst.get("split_dropped"):
            print(f"  已移除 {lst['split_dropped']} 列被誤記成買進的分割(價格 0、分割恢復日 {SPLIT_DETECT_DAYS} 天內)")
        if lst["missing_kept"] or lst["missing_dropped"]:
            print(f"  舊的「買賣紀錄缺」列:保留 {lst['missing_kept']}、已補上而移除 {lst['missing_dropped']}")
        if lst["orphans"]:
            print(f"  ⚠ 日誌有 {lst['orphans']} 列在買賣紀錄找不到,已保留並標「{LOG_ORPHAN_TAG}」")
    except Exception as e:                  # 讀不到買賣紀錄不能讓每日排程掛掉 → 退回舊的附加模式
        print(f"⚠ 讀取「{TRADE_REC_TAB}」失敗({e}),日誌改用舊方式只附加偵測到的變動")
        log_rows = None

    if args.dry_run:
        print("\n[dry-run] 未寫入。")
        return
    if not args.yes:
        ans = input("\n確認就地更新雲端檔案?(yes/no) ").strip().lower()
        if ans not in ("y", "yes"):
            print("已取消,未寫入。")
            return

    # ---------- 組 cell 更新表,zip 手術寫入 ----------
    num_cells, str_cells = {}, {}
    for code in common:
        s, r = src[code], xl_rows[code]
        num_cells[f"C{r}"] = s["buy"]
        num_cells[f"D{r}"] = s["shares"]
        for j, hv in enumerate(s["hist"]):
            num_cells[f"{'IJK'[j]}{r}"] = hv
        num_cells[f"L{r}"] = s["price"]
        num_cells[f"M{r}"] = s["add_qty"]
        num_cells[f"N{r}"] = s["add_cost"]
        num_cells[f"O{r}"] = s["avg"]
    for i in range(3):
        str_cells[f"{'IJK'[i]}{HEADER_ROW}"] = date_headers[i]
    str_cells[f"L{HEADER_ROW}"] = f"{date_headers[3]}現價"
    str_cells["A1"] = f"04_持股總表｜最新庫存(同步自 股價試算 {sheet_name})"

    # 16_資產歷史快照:市值=Σ股數×現價、成本=Σ股數×買進價(與 02 的 F27/E27 同口徑)
    # 房屋/負債/現金一律讀 12_設定(唯一事實來源)
    cfg = read_settings(wb)
    metrics = {
        "mv":   sum(src[c]["shares"] * src[c]["price"] for c in common
                    if src[c]["shares"] and src[c]["price"]),
        "cost": sum(src[c]["shares"] * src[c]["buy"] for c in common
                    if src[c]["shares"] and src[c]["buy"]),
        "cash":  cfg["cash"],
        # 總負債＝房貸＋信貸＋質押(2026-10-28 起納入質押,Jimmy 指示)。
        # ⚠ 與 loan_funding.py 的「投資負債比率」口徑不同:那邊刻意**不含房貸**
        #   (自住房與投資無關),這裡是資產負債表口徑、要算全部負債。兩者都對。
        "debt":  cfg["mortgage"] + cfg["loan"] + (cfg.get("pledge") or 0.0),
        "house": cfg["house"],
    }
    out = os.path.join(workdir, "updated.xlsm")
    sheet_part, hist_part, hist_note, log_part = surgical_write(
        path, out, num_cells, str_cells, hist=(date_str, metrics), trades=trades, log_rows=log_rows,
        divs=divs,
        flows=flows)
    print(f"[歷史] {hist_note};市值 {metrics['mv']:,.0f} 成本 {metrics['cost']:,.0f}")
    if log_part and log_rows is None:
        print(f"[日誌] 已自動補登 {len(trades)} 筆至 {LOG_TAB}")

    first = common[0]
    spot = {(xl_rows[first], 12): src[first]["price"],
            (xl_rows[common[-1]], 4): src[common[-1]]["shares"]}
    changed = verify_output(path, out, sheet_part, spot, hist_part, log_part)
    print(f"[自檢] 元件清單一致,僅變動 {changed};XML 合法;抽查值 OK")

    if getattr(args, "full", False):
        out2 = os.path.join(workdir, "updated_full.xlsm")
        fchanged, fsum = full_refresh(out, out2, date_str)
        print(f"[full] 全分頁快取刷新:{len(fchanged)} 個元件;"
              f"總市值 {fsum['F27']:,.0f}|高股息 {fsum['hi']:.1%}|正二 {fsum['lev']:.1%}|"
              f"最大 {fsum['mx']}|安全指數 {fsum['safety']}")
        if fsum.get("bal"):
            b = fsum["bal"]
            aw = "".join(str(int(round(b["actual_w"][k] * 10))) for k in ("base", "lev", "def"))
            print(f"[正二資產負債表] 生活費 {b['years']:.1f} 年|建議 {b['tier_code']} vs 實際 {aw}"
                  f"|總曝險 {b['total_exposure']:.0%}")
        out = out2

    info = upload_xlsm(drive, out)
    print(f"\n✅ 已就地更新:{info['name']}(檔案 ID 不變,版本 {info.get('version')},"
          f"大小 {info.get('size')} bytes,雲端時間 {info['modifiedTime']})")
    print(f"   共更新 {len(common)} 檔;原檔備份:{backup}")


# ========================= 全出清:整列刪除 =========================
# 一檔股票賣光後,要從 04_持股總表/06_個股分析/13_加碼分析 整列刪除,並把全檔受影響的列號與
# 公式參照往上位移。2026-07-28(寶雅)起手工做過四次,2026-10-01(禾伸堂)正式抽成函式。
# ⚠ 血淚經驗,改動前務必讀:
#   1.「結構位移」(<row r=>/<c r=>/ref=/sqref=)與「公式文字位移」(<f>…</f>)必須分開做,
#     否則同一個列號會被位移兩次(off-by-one)。
#   2. 做同分頁公式位移前,必須把「'分頁'!參照」整串(含參照本身與範圍結尾)遮成不含英數的佔位符;
#     只遮前綴會讓裸露的 F22 被誤認成同分頁參照而多減 1(2026-08-26 實際踩過)。
#   3. 範圍參照只有開頭帶分頁前綴('03'!$B$3:$B$25),結尾那格沒有,要一併捕捉位移。
#   4. 每張分頁要刪的列號各不相同(同一檔股票在不同分頁列號不同),不可共用同一個數字。
#   5. 不只 05/13 會引用 03——2026-10-01 實測有 9 張分頁引用,務必全檔掃描而非憑印象列舉。

_CELL_IN_REF = re.compile(r"(\$?)([A-Z]{1,3})(\$?)(\d+)")
# 「'分頁名'!參照」或「分頁名!參照」,含可選的範圍結尾(結尾不帶前綴)
_QUALIFIED_REF = re.compile(
    r"('[^']+'|[A-Za-z0-9_一-鿿]+)!(\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?)")


def _shift_rows_in_ref(ref_body, del_row):
    """把一段參照文字(如 "$B$3:$B$25")裡 > del_row 的列號減 1。"""
    def one(m):
        d1, col, d2, n = m.group(1), m.group(2), m.group(3), int(m.group(4))
        return f"{d1}{col}{d2}{n - 1 if n > del_row else n}"
    return _CELL_IN_REF.sub(one, ref_body)


def _delete_row_structure(xml, del_row):
    """刪掉 <row r="del_row"> 整列,並位移「結構」上的列號:<row r=>、<c r=COLn>、
    以及任何 ref="…"(用子字串比對,天然涵蓋 <f ref=>/<mergeCell ref=>/<conditionalFormatting
    sqref=> 三種,因為 "sqref=" 尾端就是 "ref=")。**不碰 <f>…</f> 內的公式文字**。"""
    xml = re.sub(rf'<row r="{del_row}"[^>]*/>|<row r="{del_row}"[^>]*>.*?</row>', "", xml, flags=re.S)
    xml = re.sub(r'<row r="(\d+)"',
                 lambda m: f'<row r="{int(m.group(1)) - 1 if int(m.group(1)) > del_row else int(m.group(1))}"', xml)
    xml = re.sub(r'<c r="([A-Z]{1,3})(\d+)"',
                 lambda m: f'<c r="{m.group(1)}'
                           f'{int(m.group(2)) - 1 if int(m.group(2)) > del_row else int(m.group(2))}"', xml)
    xml = re.sub(r'(ref=)"([^"]+)"',
                 lambda m: f'{m.group(1)}"{_shift_rows_in_ref(m.group(2), del_row)}"', xml)
    return xml


def _mask_qualified_refs(xml):
    """把 <f> 內所有「分頁!參照」整串換成不含英數的佔位符(\\x01N\\x01)。
    佔位符的數字前面不是大寫字母,所以不會被同分頁位移的 regex 誤抓。回傳 (xml, 原文list)。"""
    store = []

    def grab(m):
        store.append(m.group(0))
        return f"\x01{len(store) - 1}\x01"
    return _QUALIFIED_REF.sub(grab, xml), store


def _unmask_qualified_refs(xml, store):
    return re.sub(r"\x01(\d+)\x01", lambda m: store[int(m.group(1))], xml)


def _shift_same_sheet_formula_rows(xml, del_row):
    """只位移 <f>…</f> 內「同分頁、無前綴」的儲存格參照。呼叫前務必先遮罩跨分頁參照。
    ⚠ `(?![^>]*/>)` 不可省:共用公式的從屬格是**自閉合** <f t="shared" si="1"/>,若被當成開標籤,
    lazy 的 .*? 會一路跨過中間好幾個 <c r="A23"> 直到下一個真正的 </f>,把沿途**已被結構位移過**的
    儲存格編號再減一次,導致兩列塌成同一列(2026-10-01 禾伸堂全出清實際踩到:A 欄出現兩個 A22)。"""
    return re.sub(r"(<f(?![^>]*/>)[^>]*>)(.*?)(</f>)",
                  lambda m: m.group(1) + _shift_rows_in_ref(m.group(2), del_row) + m.group(3),
                  xml, flags=re.S)


def delete_stock_rows(zin, deletions, cross_shift=None):
    """全出清:整列刪除並位移。
    zin:       已開啟的 zipfile.ZipFile(原始 xlsm)
    deletions: {分頁名: 要刪的列號} —— 這些分頁會刪列 + 自身結構/公式位移
    cross_shift: {被引用的分頁名: 該分頁刪掉的列號} —— 全檔(含未刪列的分頁)指向它的參照一律位移
    回傳 {part路徑: 新XML}(只含有變動的分頁)。"""
    cross_shift = cross_shift or {}
    parts = {}
    targets = set(deletions) | {t for t in _iter_sheet_names(zin)}
    for tab in targets:
        part = _locate_sheet_part(zin, tab)
        xml = original = zin.read(part).decode("utf-8")
        del_row = deletions.get(tab)
        if del_row:
            xml = _delete_row_structure(xml, del_row)
        xml, store = _mask_qualified_refs(xml)
        if del_row:
            xml = _shift_same_sheet_formula_rows(xml, del_row)
        for i, ref in enumerate(store):
            m = _QUALIFIED_REF.fullmatch(ref)
            name = m.group(1).strip("'")
            if name in cross_shift:
                store[i] = f"{m.group(1)}!{_shift_rows_in_ref(m.group(2), cross_shift[name])}"
        xml = _unmask_qualified_refs(xml, store)
        if xml != original:
            parts[part] = xml
    return parts


def _iter_sheet_names(zin):
    return re.findall(r'<sheet [^>]*name="([^"]+)"', zin.read("xl/workbook.xml").decode("utf-8"))


def main():
    import argparse
    ap = argparse.ArgumentParser(description="同步股價試算最新分頁到 Wealth OS xlsm(04_持股總表)")
    sub = ap.add_subparsers(dest="cmd")
    up = sub.add_parser("update", help="預覽並更新")
    up.add_argument("--yes", action="store_true", help="不詢問直接寫入")
    up.add_argument("--dry-run", action="store_true", help="只預覽不寫入")
    up.add_argument("--full", action="store_true",
                    help="同步後加做全分頁快取刷新(Dashboard/ETF分析/個股分析/加碼分析/排行榜/安全指數/規則檢查)")
    up.add_argument("--date", help="指定要記錄的日期(預設今天),例 2026/8/28;"
                    "排程延遲跨過午夜時可明確指定,避免用系統時鐘today()誤判成隔天")
    args = ap.parse_args()
    if args.cmd != "update":
        ap.print_help()
        return
    sync(args)


if __name__ == "__main__":
    main()
