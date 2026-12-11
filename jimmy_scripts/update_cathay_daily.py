#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""update_cathay_daily.py — 國泰帳戶每日市值/損益快照,寫入雲端 Wealth OS「21_國泰資產歷史」,
   並依此重建「03_國泰漲跌」(每日表格＋雙軸走勢圖＋報酬日曆月曆熱力圖／長條圖)。

觸發語:「更新國泰漲跌」

原理(比照 update_stock_price.py「更新股價」的精神):
  國泰帳戶股數/成本寫死在本檔 CATHAY_HOLDINGS(股數不變時完全自動),每次執行:
    1. 抓 TWSE 官方今日收盤價(twse_hist.close_on,gap=0,非交易日/尚無資料直接跳過不寫)
    2. 市值 = Σ(股數×收盤價);成本沿用 CATHAY_HOLDINGS 設定值;損益=市值-成本
    3. 寫入「21_國泰資產歷史」(同日重跑覆寫該列,否則附加新列,邏輯比照 16_資產歷史)
    4. 重建「03_國泰漲跌」整張 sheetData/圖表/報酬日曆(zip 手術式,比照 update_wealth_os.py --full)

⚠ 一旦國泰帳戶有買賣(股數/成本異動),要先手動更新本檔最上面的 CATHAY_HOLDINGS 常數,
  否則市值會用舊股數計算而失真。

固定格式規則(2026-09-08 起與「02_每日漲跌」完全一致——版面規則一律共用
update_wealth_os 的同一組函式,那邊改格式這邊會自動跟上,不再各自維護一份複製品。
_rebuild_daily_and_calendar() 每次執行都會強制套用,不管資料怎麼增加、Google Sheets
樣式索引怎麼漂移,結果都收斂到同一份規則,冪等):
  1. 版面由上到下:本月報酬日曆＋本月長條圖 →「每日總市值與損益變化」標題/表格＋折線圖
     → 上月、更早月份的報酬日曆(較舊的在下面)
  2. 每日表格 A 欄日期由新到舊(最新在最上面);「加總列」(累計)釘在表頭正下方,
     每天新資料插進它下一列;最早一天的原始資料獨立放在表格最後一列(base_row,D~G 留空)
     (uwo._build_daily_sheetdata_desc)
  3. A 欄(日期):一律是真日期數值＋日期樣式,樣式動態抓自 21_國泰資產歷史 A2
     (_hist_date_style,不寫死索引——寫死曾經因為 Google 重存檔漂移而顯示成序號數字)
  4. G 欄(單日報酬率):百分比樣式動態抓自 21_國泰資產歷史 E2(_hist_pct_style,同上不寫死)
  5. B~F 欄(總市值/損益/漲跌相關數字):文字強制黑色(uwo._fix_daily_value_style),
     不管共用樣式 s="9" 目前實際字色漂移成什麼顏色
  6. 手機暗色主題可讀性:日期欄/表頭/報酬率欄改用明確白底黑字的安全樣式
     (uwo._ensure_readable_text_style),不用「無填色＋主題相對字色」
  7. 報酬日曆由本月往回堆疊到最早有完整資料的月份(uwo._month_seq_desc,最早那筆若不是
     1 號才排除該零碎月份);月曆數量隨歷史資料增長自動變多,不用手動加
  8. 每月報酬日曆標題儲存格:淡琥珀底(uwo.CAL_TITLE_FILL=FFF3C4)＋深藍字(CAL_TITLE_FONT=1E3A8A)
     ＋粗體(uwo._highlight_calendar_titles);2026-10-03 由純黃＋黑字改成這組,對比 9.3:1、暗色主題同樣清楚
  9. 報酬日曆的漲跌百分比(日/週/月):固定用「0.0%」(四捨五入到小數點第一位),
     跟每日表 G 欄的百分比格式分開處理(cal_pct_base,不受規則 4 影響)
 10. 每月「逐日損益(長條圖)」左上角固定對齊該月報酬日曆的標題列、H 欄;折線圖錨點跟著
     每日表格標題列走(I 欄,避開長條圖用的 H 欄)
 11. 字級微調:加總列 A 欄(累計說明)9 級、表頭「單日損益漲跌」D 欄 8 級
     (uwo._apply_cell_font_sizes)
 12. 條件式格式:G 欄(加總列起算)正紅負綠＋絕對值超過 ±3/4/5% 三層黃底
     (uwo._g_column_condfmt);加總列 D 欄(累計損益漲跌)正紅負綠(uwo._updown_color_condfmt)
 13. CATHAY_DAY_NOTES 裡登記的手動備註(用日期定位,不用儲存格座標):
     每次重建都會重新算出該日期現在落在哪一格,把文字＋黃底套回去
     (uwo._apply_calendar_day_notes),不會被整表重建蓋掉;沒登記的日期/儲存格
     則不受保護,會照規則重算

用法:
  python3 update_cathay_daily.py update            # 預覽後輸入 yes 寫入
  python3 update_cathay_daily.py update --yes      # 不詢問直接寫入
  python3 update_cathay_daily.py update --dry-run  # 只預覽,不寫入不上傳
"""
import os
import sys
import re
import zipfile
import argparse
import tempfile
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import twse_hist
import update_wealth_os as uwo
from googleapiclient.http import MediaFileUpload
import openpyxl

# ========================= 國泰帳戶目前持股(股數不變時自動,異動要手動改這裡) =========================
# 2026-08-26 依「證券未實現彙總」CSV 建立
# 2026-09-11 現買 00631L 500 股,淨收付 -17,872(含手續費):14000→14500 股、成本 391019→408891
# 2026-11-08 依國泰 App 更新(四檔都加碼;買進日經查證是 **2026/11/05**)
#   【四檔的付出成本都是 App 明細頁的權威值,不是推算】
#   App 帳戶總覽:總預估現值 708,113／總成本 **791,840**／總預估損益 -83,727／報酬率 -10.57%,
#   四檔明細頁加總與總覽逐項相符,且各檔「現值 − 付出成本 = 預估損益」「損益 ÷ 成本 = 報酬率」
#   都自洽;四檔的「市價」也與 TWSE 11/06 官方收盤逐檔相同。
#
#   ⚠ **2026-11-08 的教訓:不要用自己的模型去驗證自己反推的數字。**
#   當天我先只拿到 0050 的明細,用它校準出「現值 = 市值 − 手續費(2.8折) − 證交稅」,
#   據此反推其餘三檔,然後拿「分頁損益 − App 損益 = 989」去對「我的模型算出的賣出成本 989」,
#   宣稱相符——**兩邊同源,必然相符,那不是驗證**。
#   後來 App 總覽給了獨立的總數,才發現真實扣除額是 **977** 不是 989、總成本少記 12。
#   最後四檔明細到齊,證實推算值 00631L 完全命中、00662 −1、00685L +1(兩者互相抵銷)。
#   **近似值碰巧很接近,不代表方法是對的。**
#
#   📌 實際的賣出成本扣除額(市值 − 現值),佔市值比率各檔並不一致:
#      0050 128(0.1384%)／00631L 543(0.1376%)／00662 93(0.1367%)／00685L 213(0.1382%),
#      合計 977。**沒有單一乾淨的公式**,所以不要再嘗試用一個折扣去推——
#      需要成本就去看明細頁,或匯出「證券未實現彙總」CSV。
#
#   買進日的判定是獨立站得住的(用 TWSE 當日高低價,與成本推導無關):
#   新增股數換算每股成交價 0050 97.50／00631L 29.53／00662 119.07／00685L 9.62,
#   **四檔全部只落在 11/05 的區間內**(其中三檔剛好落在 11/04 區間之外)。
CATHAY_HOLDINGS = {
# 2026-11-13 **逐檔成本已由外部佐證確認,不再是推算值**:Jimmy 提供國泰「成交股數/淨收付」
#   截圖(2026/11/05 現買五筆:0050 500、00631L 407+93、00662 100、00685L 1,000)。
#   以「11/05 之前的舊成本 ＋ 截圖淨收付」對照目前值,**四檔逐元相同**:
#     0050   36,289+48,769=85,058 ／ 00631L 408,891+14,778=423,669
#     00662  61,174+11,914=73,088 ／ 00685L 200,402+ 9,623=210,025
#   ⚠ 這不是循環論證:目前的逐檔值是用「App 帳戶總覽總額 791,840 按市值比例補平」得到的,
#     與逐筆淨收付是**兩個互不相干的來源**(見下方 11-08 那段的教訓)。四檔同時逐元吻合才算數。
#   → 原註記「逐檔金額僅供參考(各 ±10 以內)」**已失效**,現為權威值。
    "0050":   {"shares": 1000,  "cost": 85058},     # 元大台灣50（均價 85.03）
    # 2026-11-18 現買 00631L 200 股 @26.39(價金 5,278＋手續費 2＝淨收付 5,280,Jimmy 提供國泰成交明細截圖;
    #   成交價落在 TWSE 當日 25.91~28.00 區間內):15,000 → 15,200 股、423,669 → 428,949。
    #   ⚠ 合計 797,120 是「舊合計＋截圖淨收付」推得,**尚未對過 App 帳戶總覽的總成本**,下次有總覽截圖要對一次。
    # 2026-12-07 現買 00631L 300 股 @25.01(價金 7,503＋手續費 2＝淨收付 7,505,委託書號 r02tJ,Jimmy 提供國泰成交明細截圖;
    #   成交價落在 TWSE 當日 24.70~26.19 區間內):15,200 → 15,500 股、428,949 → 436,454。
    #   ⚠ 合計 804,625 同樣是「舊合計＋截圖淨收付」推得,**尚未對過 App 帳戶總覽的總成本**。
    "00631L": {"shares": 15500, "cost": 436454},    # 元大台灣50正2（均價 28.16）
    # 2026-11-17 00662 1拆5 恢復交易(TWSE 參考價 23.56 = 117.80÷5,已登記「股票分割」分頁):
    #   600 → 3,000 股、成本不變。⚠ 本常數套用到**所有日期**,之後若要 --date 重跑
    #   11/16 以前的日子,00662 要暫時改回 600,否則會拿 3,000 股乘分割前股價。
    "00662":  {"shares": 3000,  "cost": 73088},     # 富邦NASDAQ（均價 24.36；分割前 600 股 / 121.77）
    "00685L": {"shares": 18000, "cost": 210025},    # 群益臺灣加權正2（均價 11.66）
}
# ⚠ 合計必須等於 App 帳戶總覽的「總成本」。改股數/成本後這道檢查會擋下打錯字。
assert sum(h["cost"] for h in CATHAY_HOLDINGS.values()) == 804625, \
    "CATHAY_HOLDINGS 成本合計與 App 總覽的總成本(804,625)不符"
CATHAY_COST_TOTAL = sum(h["cost"] for h in CATHAY_HOLDINGS.values())

CATHAY_DIV_COL = "F"            # 配息欄(21_國泰資產歷史 只有 A~E,配息接在 F)
CATHAY_DIV_HEADER = "配息"

# 國泰帳戶已認列的配息(除息日 → 當天實收金額)。比照 CATHAY_HOLDINGS／CATHAY_DAY_NOTES
# 人工維護,原因是:**歷史上持股變動過,而當時的股數沒有被記錄下來**
# ——不能拿現在的 CATHAY_HOLDINGS 回推已發生的除息日。
# 每次執行都會比對 TWSE 除權息資料,「有除息卻沒登記」會印警告(_check_dividends),不會漏;
# 除息日剛好是執行當天時,股數就是當下的 CATHAY_HOLDINGS,會自動認列並提示固化到這裡。
#
# 2026/07/21 的 300 元是這樣確定的:0050 每股 0.6 元 × 500 股。
#   當天持股由市值回推驗出 = 0050 500／00662 500／00631L 14,000／00685L 16,800,
#   且 7/17~7/27 **連續 7 個交易日**用這組持股重建市值,與 21 表差額皆為 0。
# ⚠ 2026/01/22 那次(0050 每股 1.0)**刻意不認列**:21_國泰資產歷史 最早只到 2026/01/30,
#   除息日落在歷史表起點之前,當天是否持有、持有幾股都無從查證。寧可少記,不要猜。
CATHAY_DIVIDENDS = {
    "2026/07/21": 300,          # 0050 0.6 × 500 股(持股以連續 7 日市值回推驗證)
}

# 報酬日曆裡手動加註的「當天備註」(用日期定位,不用儲存格座標,因為月曆區塊每天都會往下移)。
# 例如 Jimmy 手動在 6/8 那格寫「8，匯入50萬」＋黃底,要在每次自動重建時都保留,格式:
#   "YYYY/MM/DD": "顯示文字"
CATHAY_DAY_NOTES = {
    "2026/06/08": "8，匯入50萬",
}

HIST_TAB = "21_國泰資產歷史"
DAILY_TAB = "03_國泰漲跌"
DAILY_TITLE = "03_國泰漲跌｜每日總市值與損益變化"
EXCEL_EPOCH = date(1899, 12, 30)


def _last_close_before(code, d, months_back=4):
    """停牌標的:往回找最近一筆收盤。回 (price, date) 或 (None, None)。
    實作抽到 twse_hist.last_close_before(主帳戶三支腳本共用),同一個判斷不寫兩份。"""
    return twse_hist.last_close_before(code, d, months_back)


def fetch_today_snapshot(d):
    """回傳 (mv, cost, pl, ret, halted) 或 None(真的非交易日)。

    ⚠⚠ **「一檔沒報價」不等於「非交易日」。** 舊版只要任何一檔取不到價就 return None,
    於是 2026-11-11~13 三天整個國泰帳戶完全沒寫入——起因只是 00662 停牌(分割中)。
    而那三天 workflow 仍回報 success、LINE 照推,**沒有任何人被提醒**(判斷鐵律 5)。

    現在分兩種情況:
      - **全部**都取不到 → 真的是非交易日/資料未產生 → return None(行為不變)
      - **部分**取不到 → 個別停牌 → 用**停牌前最後收盤**計入市值並大聲警示,其餘照算
    口徑與主帳戶一致(CLAUDE.md:「停牌取停牌前最後收盤」),16_資產歷史 的驗算也是這條。

    ⚠ 失敗方向刻意偏「照記」(判斷鐵律 9):停牌期間的市值本來就不該變動,
    記一筆「含停牌前價格」的資料,好過整個帳戶靜默停更。偏哪邊寫在 halted 裡,
    由呼叫端寫進當日備註,不會變成看不出來的數字。
    """
    mv = 0.0
    missing, halted = [], []
    for code, h in CATHAY_HOLDINGS.items():
        px, note = twse_hist.close_on(code, d, gap=0)
        if px is None:
            missing.append((code, h, note))
            continue
        mv += h["shares"] * px

    if len(missing) == len(CATHAY_HOLDINGS):
        for code, _h, note in missing:
            print(f"  ⚠ {code} 查無 {d} 收盤價({note})")
        return None

    for code, h, note in missing:
        px, pd = _last_close_before(code, d)
        if px is None:
            print(f"  ✗ {code} 停牌且查不到任何歷史收盤({note}),無法計算市值,中止不寫。")
            return None
        mv += h["shares"] * px
        halted.append((code, px, pd))
        print(f"  ⚠⚠ {code} 無 {d} 報價,判定**個別停牌**,沿用停牌前收盤 "
              f"{px}({pd}) 計入市值;其餘標的照常計算。")

    cost = CATHAY_COST_TOTAL
    pl = mv - cost
    ret = pl / cost if cost else 0
    return mv, cost, pl, ret, halted


def _today_dividend(d):
    """執行當天若有持股除息,依當下 CATHAY_HOLDINGS 算配息(當天股數就是現在的股數,
    所以這一天可以自動認列)。回傳金額;沒有就 0。"""
    tot = 0.0
    for code, h in CATHAY_HOLDINGS.items():
        try:
            for ex, amt in twse_hist.dividends(code, d, d):
                if ex == d:
                    cash = float(amt) * h["shares"]
                    tot += cash
                    print(f"  ✓ 今日除息:{code} 每股 {amt} × {h['shares']:,} 股 = {cash:,.0f}")
        except Exception as e:
            print(f"  ⚠ 查 {code} 除息失敗({e}),今日配息以 0 計")
    if tot:
        print(f"  → 今日配息合計 {tot:,.0f};建議寫進 CATHAY_DIVIDENDS[\"{d:%Y/%m/%d}\"] 固化")
    return tot


def _check_dividends(hist_rows):
    """比對 TWSE 除權息資料,找出「持股有除息、CATHAY_DIVIDENDS 卻沒登記」的日期。

    ⚠ **只警告、不猜金額**:當天的股數可能與現在不同(2026 年已證實變動過好幾次),
      用現在的 CATHAY_HOLDINGS 回推會寫進錯的數字。要補就人工查對帳單再寫進常數。
    ⚠ 歷史表起點之前的除息日不列入(當天是否持有無從查證,例如 0050 2026/01/22)。"""
    if not hist_rows:
        return
    lo, hi = hist_rows[0][0], hist_rows[-1][0]
    d_lo = datetime.strptime(lo, "%Y/%m/%d").date()
    d_hi = datetime.strptime(hi, "%Y/%m/%d").date()
    missing = []
    for code in CATHAY_HOLDINGS:
        try:
            for ex, amt in twse_hist.dividends(code, d_lo, d_hi):
                key = ex.strftime("%Y/%m/%d")
                if key not in CATHAY_DIVIDENDS:
                    missing.append((key, code, float(amt)))
        except Exception:
            pass
    if missing:
        print(f"  ⚠ 有 {len(missing)} 筆除息未登記於 CATHAY_DIVIDENDS(配息未認列,報酬率會略低估):")
        for key, code, amt in sorted(missing):
            print(f"      {key} {code} 每股 {amt}  ← 需人工查當天股數後補登")


def _read_hist_rows(path):
    """讀「21_國泰資產歷史」現有資料列,回傳 [(日期字串YYYY/MM/DD, mv, cost, pl), ...]。
    A欄正常應是套了日期格式的真日期數值,openpyxl 會自動轉成 datetime;但若該列樣式漂移成
    非日期格式(2026-08-27 曾因 _upsert_hist_row 寫死樣式索引導致),openpyxl 只會給裸數字,
    這裡多一層防呆:抓到純數字就當 Excel 序號手動換算,不要整支腳本直接炸掉。"""
    wb = openpyxl.load_workbook(path, data_only=False)
    hws = wb[HIST_TAB]
    rows = []
    for r in range(2, hws.max_row + 1):
        dt = hws.cell(r, 1).value
        if dt is None or str(dt).strip() == "":
            continue
        if hasattr(dt, "strftime"):
            dt_str = dt.strftime("%Y/%m/%d")
        elif isinstance(dt, (int, float)):
            dt_str = (EXCEL_EPOCH + timedelta(days=int(dt))).strftime("%Y/%m/%d")
        else:
            dt_str = str(dt).replace("-", "/")[:10]
        # 第 5 個元素是「淨投入」:國泰這張表沒有這一欄,固定 None(uwo._hist_modes 會
        # 因此判成 flow_mode=False,走「損益變化」口徑)。第 6 個是配息,
        # **以 CATHAY_DIVIDENDS 為唯一事實來源**(不讀 F 欄),所以每次執行都收斂到常數、冪等;
        # F 欄只是把它落地到表上,好讓每日表 D 欄的公式引用得到。
        rows.append((dt_str, float(hws.cell(r, 2).value), float(hws.cell(r, 3).value),
                     float(hws.cell(r, 4).value),
                     None, float(CATHAY_DIVIDENDS.get(dt_str, 0.0))))
    # 21_國泰資產歷史 自 2026-10-01 起是「新到舊」儲存(列2=最新一天),但程式內部一律用
    # 「舊到新」(rows[0]=最早),所以讀進來就地排序;排序後不受儲存順序影響
    rows.sort(key=lambda r: datetime.strptime(r[0], "%Y/%m/%d"))
    return rows


def _upsert_hist_row(hxml, date_str, mv, cost, pl, ret):
    """同日覆寫、否則插入最上面(列2)到「21_國泰資產歷史」原始 XML。回傳 (新xml, 動作說明)。

    2026-10-01 起這張表改成日期由新到舊儲存(列2=最新一天),跟 03_國泰漲跌 的表格方向一致。
    新的一天插進列2、既有資料列整批往下推一列(uwo._renumber_row_xml);整張表都是靜態
    快照值沒有公式,重編號不會動到任何相對參照。
    A~E 各欄樣式索引一律動態抓自現有第一筆資料列(row2),不可寫死——cellXfs 索引會隨 Google
    Sheets 重新存檔漂移。2026-08-27 曾因寫死 A欄=75/B~D欄=5/E欄=26,當時實際日期樣式已漂移
    成62(其餘欄漂移成2/25),導致寫入的日期欄不是日期格式,openpyxl 讀回來變成裸數字字串,
    後續 datetime.strptime 直接崩潰;修好後改成動態讀取,冪等且不受 styles.xml 變動影響。"""
    d = datetime.strptime(date_str, "%Y/%m/%d").date()
    serial = (d - EXCEL_EPOCH).days

    data_rows = []   # (列號, 日期序號, 原文, {欄字母: 樣式索引})
    for m in re.finditer(r'<row r="(\d+)"[^>]*>(.*?)</row>', hxml, re.S):
        rn, content = int(m.group(1)), m.group(2)
        if rn < 2:
            continue
        am = re.search(r'<c r="A\d+"[^>]*><v>([\d.]+)</v></c>', content)
        if not am:
            continue
        styles = dict(re.findall(r'<c r="([A-E])\d+" s="(\d+)"', content))
        data_rows.append((rn, float(am.group(1)), m.group(0), styles))
    if not data_rows:
        sys.exit(f"「{HIST_TAB}」找不到資料列,版面可能已改。")

    ref_style = data_rows[0][3]   # 以最早一筆(row2)的樣式為準,不受後面列可能已寫壞的樣式污染
    sA, sB, sC, sD, sE = (ref_style.get(c, fb) for c, fb in
                          zip("ABCDE", ("62", "2", "2", "2", "25")))

    def cell(ref, s, v):
        return f'<c r="{ref}" s="{s}"><v>{v}</v></c>'

    def build_row(n):
        return (f'<row r="{n}">' + cell(f"A{n}", sA, serial) + cell(f"B{n}", sB, round(mv))
                + cell(f"C{n}", sC, round(cost)) + cell(f"D{n}", sD, round(pl))
                + cell(f"E{n}", sE, f"{ret:.10g}") + '</row>')

    same_day = next((r for r in data_rows if int(r[1]) == serial), None)
    if same_day:
        new_row = build_row(same_day[0])
        return hxml.replace(same_day[2], new_row, 1), f"同日重跑,覆寫列{same_day[0]}({date_str})"
    # 新的一天插進最上面(列2),既有資料列依日期新到舊重編號往下推
    ordered = sorted(data_rows, key=lambda r: r[1], reverse=True)
    doc_order = sorted(data_rows, key=lambda r: r[0])
    start = hxml.index(doc_order[0][2])
    end = hxml.index(doc_order[-1][2]) + len(doc_order[-1][2])
    block = build_row(2) + "".join(
        uwo._renumber_row_xml(r[2], i) for i, r in enumerate(ordered, start=3))
    return (hxml[:start] + block + hxml[end:],
            f"插入 {date_str} 至列2(最新在最上面),其餘 {len(ordered)} 列往下推一列")


def _hist_date_style(zin, fallback=75):
    """讀 21_國泰資產歷史 A2 儲存格目前的樣式索引,當作日期欄該用的樣式。跟 _hist_pct_style
    同理:cellXfs 索引會隨 Google Sheets 重新存檔漂移,不可寫死,每次都要動態抓最新的。"""
    try:
        hist_part = uwo._locate_sheet_part(zin, HIST_TAB)
        hxml = zin.read(hist_part).decode("utf-8")
        m = re.search(r'<c r="A2" s="(\d+)"', hxml)
        return int(m.group(1)) if m else fallback
    except Exception:
        return fallback


def _fix_date_column_as_real_dates(daily_sheetdata, hist_rows, date_style, info):
    """uwo._build_daily_sheetdata_desc() 產出的 A 欄公式快取一律是文字(t="str",沿用
    16_資產歷史存文字日期的慣例)。21_國泰資產歷史 的 A 欄是 Google Sheets 轉存後的真日期
    數值,套用文字快取會讓 03_國泰漲跌 的日期欄顯示成序號文字而非日期格式。這裡把每一列
    A 欄的快取改成真數值(Excel 日期序號)＋日期樣式(date_style 動態抓自 21_國泰資產歷史,
    見 _hist_date_style,不寫死索引),公式本身不動,Excel/Sheets 開檔重算後型別跟顯示格式
    才會正確。
    列序是「新到舊」且加總列釘在表頭正下方,所以用 info(data_start/data_end/base_row)
    反查該列對應 hist_rows 的哪一筆;樣式索引也不再寫死 s="5"(呼叫端傳的是暗色主題安全
    樣式,索引是每次動態算出來的)。加總列 A 是 inlineStr(「累計YY/MM至今」)、月曆日期格是
    純數字,都不會被這條 regex 命中,再加上列範圍守衛,雙保險。"""
    N = len(hist_rows)

    def row_to_idx(dr):
        if dr == info["base_row"]:
            return 0                                     # 最早一天的原始資料列
        if info["data_start"] <= dr <= info["data_end"]:
            return (N - 1) - (dr - info["data_start"])   # 逐日列:新到舊
        return None

    def repl_cell(m):
        dr, formula = int(m.group(1)), m.group(2)
        i = row_to_idx(dr)
        if i is None or not (0 <= i < N):
            return m.group(0)
        d = datetime.strptime(hist_rows[i][0], "%Y/%m/%d").date()
        return (f'<c r="A{dr}" s="{date_style}"><f>{formula}</f>'
                f'<v>{(d - EXCEL_EPOCH).days}</v></c>')

    return re.sub(r'<c r="A(\d+)" s="\d+" t="str"><f>(.*?)</f><v>(.*?)</v></c>',
                  repl_cell, daily_sheetdata)



def _hist_pct_style(zin, fallback=26):
    """讀 21_國泰資產歷史 E2 儲存格目前的樣式索引,當作報酬率該用的樣式。cellXfs 索引會隨
    Google Sheets 重新存檔(或我們自己的 zip 手術)漂移,不可寫死,每次都要動態抓最新的。"""
    try:
        hist_part = uwo._locate_sheet_part(zin, HIST_TAB)
        hxml = zin.read(hist_part).decode("utf-8")
        m = re.search(r'<c r="E2" s="(\d+)"', hxml)
        return int(m.group(1)) if m else fallback
    except Exception:
        return fallback


def _rebuild_daily_and_calendar(zin, hist_rows, repl, new_parts):
    """重建 03_國泰漲跌 整張 sheetData(報酬日曆＋每日表格)＋折線圖＋長條圖。就地更新 repl/new_parts。
    版面規則完全比照 update_wealth_os.full_refresh() 的「02_每日漲跌」區塊(2026-09-08 Jimmy
    確認 02 的新版面滿意後同步過來):本月報酬日曆在最上面 → 每日表格(日期新到舊、加總列
    釘在表頭正下方、最早一天原始資料獨立放最後一列) → 上月與更早月份的報酬日曆。
    所有格式函式都直接用 uwo 的,不再各自維護複製品,以後那邊改這邊自動跟上。"""
    # uwo 的建表函式吃模組全域 DAILY_TAB/HIST_TAB,這裡暫時借用成國泰的分頁,離開前一定要還
    # 回去——否則同一個 Python 行程內接著呼叫 uwo.full_refresh(),它會把「21_國泰資產歷史」
    # 當成「16_資產歷史」來讀(2026-10-01 在驗證腳本裡踩到:主帳戶拿到國泰的日期而崩潰)。
    _saved = (uwo.DAILY_TAB, uwo.HIST_TAB)
    try:
        uwo.DAILY_TAB = DAILY_TAB
        uwo.HIST_TAB = HIST_TAB
        _rebuild_inner(zin, hist_rows, repl, new_parts)
    finally:
        uwo.DAILY_TAB, uwo.HIST_TAB = _saved


def _rebuild_inner(zin, hist_rows, repl, new_parts):
    """實際的重建流程(呼叫端 _rebuild_daily_and_calendar 已經把 uwo 的分頁全域設好)。"""
    pct_style = _hist_pct_style(zin)

    daily_part = uwo._locate_sheet_part(zin, DAILY_TAB)
    dxml = zin.read(daily_part).decode("utf-8")

    # slots: [(marker, cal_dict), ...],由新到舊;前兩個沿用「本月/上月」固定標籤(隨時間滑動),
    # 第三個起用「YYYY年M月」固定標籤(該月份身分不會隨時間改變,不需要每次都重新辨識)
    slots = []
    for idx, (y, m) in enumerate(uwo._month_seq_desc(hist_rows)):
        g = uwo._month_calendar_grid(hist_rows, y, m)
        if not (g and g["all_days"]):
            continue
        if idx == 0:
            marker = "本月逐日損益(長條圖)"
        elif idx == 1:
            marker = "上月逐日損益(長條圖)"
        else:
            marker = f"{y}年{m}月逐日損益(長條圖)"
        slots.append((marker, g))

    cal_styles_xml = zin.read("xl/styles.xml").decode("utf-8")
    # 手機版 Google 試算表暗色主題下,「無填色」+主題相對字色的儲存格會變成暗底暗字看不到,
    # 改用明確白底黑字的安全樣式(日期欄/表頭=樣式5、報酬率欄=pct_style、月曆金額格=樣式9)
    cal_styles_xml, safe_txt_style = uwo._ensure_readable_text_style(cal_styles_xml, 5)
    cal_styles_xml, safe_pct_style = uwo._ensure_readable_text_style(cal_styles_xml, pct_style)
    _num_font_id = uwo._get_xf_font_id(cal_styles_xml, 9)
    cal_styles_xml, _num_black_font = uwo._ensure_font_color(cal_styles_xml, _num_font_id,
                                                             "FF000000", bold=False)
    cal_styles_xml, safe_num_style = uwo._ensure_style_variant(cal_styles_xml, 9,
                                                               font_id=_num_black_font)

    blocks, merge_cells, condfmts = [], [], []
    placed = []   # (marker, cal, start_row, last_row, title_style_id, txt_style_id)
    row_cursor = 1

    def _emit_calendar(marker, g):
        nonlocal cal_styles_xml, row_cursor
        # 報酬日曆的漲跌百分比固定用「0.0%」(四捨五入到小數點第一位),跟每日漲跌表 G 欄
        # (pct_style)分開處理,不影響那邊的顯示格式
        cal_styles_xml, cal_pct_numfmt = uwo._ensure_numfmt(cal_styles_xml, "0.0%")
        cal_styles_xml, cal_pct_base = uwo._ensure_numfmt_style(cal_styles_xml, safe_pct_style,
                                                                cal_pct_numfmt)
        # 金額格(每日/週損益/月損益)套千分位,與 02_每日漲跌 共用 uwo.CAL_AMT_FMT
        cal_styles_xml, cal_amt_numfmt = uwo._ensure_numfmt(cal_styles_xml, uwo.CAL_AMT_FMT)
        cal_styles_xml, cal_num_base = uwo._ensure_numfmt_style(cal_styles_xml, safe_num_style,
                                                                cal_amt_numfmt)
        cal_styles_xml, style_map = uwo._ensure_calendar_grid_styles(
            cal_styles_xml,
            {"title": 58, "txt": safe_txt_style, "num": cal_num_base, "pct": cal_pct_base},
            color=uwo.CAL_GRID_COLOR_CURRENT)
        start_row = row_cursor
        rows_xml, mc, cf, last_row = uwo._build_calendar_rows(g, start_row, style_map)
        blocks.append(rows_xml); merge_cells.append(mc); condfmts.append(cf)
        placed.append((marker, g, start_row, last_row, style_map["title"], style_map["txt"]))
        row_cursor = last_row + 2

    # 1. 本月報酬日曆搬到最上面
    if slots:
        _emit_calendar(*slots[0])

    # 2. 每日總市值與損益變化:標題+表格(日期新到舊、加總列釘在表頭正下方)
    daily_title_row = row_cursor
    # div_col="F":這張歷史表的配息欄在 F(主帳戶 16_資產歷史 是 J),
    # 單日損益公式才會寫成「D 變化 ＋ F 配息」而不是去引用一個空的 J 欄。
    daily_rows_xml, daily_info = uwo._build_daily_sheetdata_desc(
        hist_rows, safe_pct_style, daily_title_row, txt_style=safe_txt_style,
        div_col=CATHAY_DIV_COL)
    blocks.append(daily_rows_xml)
    row_cursor = daily_info["base_row"] + 2

    # 3. 其餘月份報酬日曆(上月、更早…),維持原本相對順序
    for marker, g in slots[1:]:
        _emit_calendar(marker, g)

    daily_sheetdata = "".join(blocks)
    daily_sheetdata = daily_sheetdata.replace("02_每日漲跌｜每日總市值與損益變化", DAILY_TITLE)
    daily_sheetdata = _fix_date_column_as_real_dates(
        daily_sheetdata, hist_rows, _hist_date_style(zin), daily_info)
    daily_sheetdata, cal_styles_xml = uwo._fix_daily_value_style(
        daily_sheetdata, hist_rows, cal_styles_xml,
        data_start=daily_info["agg_row"], data_end=daily_info["base_row"])
    # 標題列合併置中(跟 02_每日漲跌 共用同一支函式)
    daily_sheetdata, cal_styles_xml, title_merge_ref = uwo._center_daily_title(
        daily_sheetdata, cal_styles_xml, title_row=daily_title_row)
    merge_cells.append(title_merge_ref)
    # 個別儲存格字級微調:加總列的累計說明 9 級、表頭「單日損益漲跌」8 級
    daily_sheetdata, cal_styles_xml = uwo._apply_cell_font_sizes(
        daily_sheetdata, cal_styles_xml,
        [(f"A{daily_info['agg_row']}", 9), (f"D{daily_info['header_row']}", 8)])
    # G欄(單日報酬率):正紅負綠,絕對值超過 ±3/4/5% 另外填三層漸層黃底;範圍從加總列起算,
    # 不含 base_row(最早一天原始資料,G 欄本來就留空)
    g_condfmt_xml, cal_styles_xml = uwo._g_column_condfmt(
        hist_rows, cal_styles_xml,
        data_start=daily_info["agg_row"], data_end=daily_info["data_end"])
    condfmts.append(g_condfmt_xml)
    # 加總列 D 欄(累計損益漲跌):正紅負綠
    d_agg_condfmt_xml, cal_styles_xml = uwo._updown_color_condfmt(
        f"D{daily_info['agg_row']}", cal_styles_xml)
    condfmts.append(d_agg_condfmt_xml)
    if placed:
        daily_sheetdata, cal_styles_xml = uwo._highlight_calendar_titles(
            daily_sheetdata, [(p[4], p[2]) for p in placed], cal_styles_xml)
        daily_sheetdata, cal_styles_xml = uwo._apply_calendar_day_notes(
            daily_sheetdata, placed, cal_styles_xml, CATHAY_DAY_NOTES)
    # 月損益表:折線圖正下方,與 02_每日漲跌 共用同一支產生器(uwo._build_monthly_pnl_cells)。
    # 量不到折線圖佔幾列就整張跳過,不硬猜列號——寧可沒有這張表,也不要疊在圖上面。
    # ⚠ 國泰沒有「淨投入」欄,但 _monthly_pnl 在沒有該欄時會改用**持有成本變化**,
    #   加碼會讓成本增加,所以那一欄仍然有意義(實測合計與 21 表成本首末差完全吻合),
    #   因此九欄照用、不必為國泰另做一套版面。
    _cp_probe = uwo._locate_chart_parts(zin, DAILY_TAB)
    _dw_probe = zin.read(_cp_probe["drawing_path"]).decode("utf-8")
    _line_probe = uwo._find_chart_by_marker(zin, _cp_probe["chart_by_rid"], uwo.LINE_CHART_MARKER, unique=True)
    _line_rid = next((rid for rid, pth in _cp_probe["chart_by_rid"].items()
                      if pth == _line_probe), None)
    _span = uwo._chart_row_span(_dw_probe, _line_rid) if _line_rid else None
    _months = uwo._monthly_pnl(hist_rows)
    if _span and _months:
        cal_styles_xml, _m_pct_fmt = uwo._ensure_numfmt(cal_styles_xml, "0.0%")
        cal_styles_xml, _m_pct = uwo._ensure_numfmt_style(cal_styles_xml, safe_pct_style, _m_pct_fmt)
        cal_styles_xml, _m_amt_fmt = uwo._ensure_numfmt(cal_styles_xml, uwo.CAL_AMT_FMT)
        cal_styles_xml, _m_num = uwo._ensure_numfmt_style(cal_styles_xml, safe_num_style, _m_amt_fmt)
        _bench, _bench_basis = uwo._benchmark_monthly_returns([(x[0], x[1]) for x in _months])
        _d0 = uwo._parse_rec_date(uwo._hist_sort_key(hist_rows[0][0]))
        _d1 = uwo._parse_rec_date(uwo._hist_sort_key(hist_rows[-1][0]))
        _mwr_all = uwo._irr(hist_rows[0][1], hist_rows[-1][1],
                            uwo._mwr_flows(hist_rows), (_d1 - _d0).days)
        _m_cells, _m_span = uwo._build_monthly_pnl_cells(
            _months, daily_title_row + _span + uwo.MONTHLY_GAP,
            {"title": "58", "txt": safe_txt_style, "num": _m_num, "pct": _m_pct},
            bench=_bench, mwr_all=_mwr_all, bench_basis=_bench_basis)
        daily_sheetdata = uwo._merge_cells_into_sheetdata(daily_sheetdata, _m_cells)
        print(f"  ✓ {DAILY_TAB} 月損益表:{len(_months)} 個月、{_m_span} 列,"
              f"基準口徑「0050{_bench_basis}」")
    elif _months:
        print(f"  ⚠ {DAILY_TAB} 量不到折線圖列數,月損益表整張跳過(不硬猜列號)")

    daily_sheetdata = uwo.DAILY_COLS + '<sheetData>' + daily_sheetdata + '</sheetData>'
    dxml = re.sub(r"<cols>.*?</sheetData>", daily_sheetdata, dxml, flags=re.S)
    # merge_cells 至少有標題合併這一筆,不管有沒有報酬日曆都要跑
    mergeCells_xml = f'<mergeCells count="{len(merge_cells)}">{"".join(merge_cells)}</mergeCells>'
    condfmt_xml = "".join(condfmts)
    for tag, block in (("mergeCells", mergeCells_xml), ("conditionalFormatting", condfmt_xml)):
        dxml = re.sub(rf"<{tag}[ >].*?</{tag}>", "", dxml, flags=re.S)
        dxml = dxml.replace("<drawing ", block + "<drawing ")

    repl[daily_part] = dxml.encode("utf-8")
    if cal_styles_xml is not None:
        repl["xl/styles.xml"] = cal_styles_xml.encode("utf-8")

    chart_parts = uwo._locate_chart_parts(zin, DAILY_TAB)
    line_chart_path = uwo._find_chart_by_marker(zin, chart_parts["chart_by_rid"], uwo.LINE_CHART_MARKER, unique=True)
    if line_chart_path and len(hist_rows) > 1:
        repl[line_chart_path] = uwo._build_daily_chart_xml_desc(
            hist_rows, DAILY_TAB, daily_info["header_row"],
            daily_info["data_start"], daily_info["data_end"]).encode("utf-8")

    dw_xml = zin.read(chart_parts["drawing_path"]).decode("utf-8")
    drels_xml = zin.read(chart_parts["drawing_rels_path"]).decode("utf-8")
    chart_by_rid = dict(chart_parts["chart_by_rid"])
    ct_xml = zin.read("[Content_Types].xml").decode("utf-8")
    state = {"ct_changed": False}

    # 折線圖錨點跟著每日表格標題列走(報酬日曆搬到最上面後表格不再從第1列開始);
    # 欄位固定 I 欄(col=8),避開長條圖固定用的 H 欄
    if line_chart_path:
        line_rid = next((rid for rid, p in chart_by_rid.items() if p == line_chart_path), None)
        if line_rid:
            dw_xml = uwo._update_calendar_bar_anchor(dw_xml, line_rid, daily_title_row - 1, col=8)

    def _apply_bar_slot(marker, cal_slot, anchor_row, cal_start_row_):
        nonlocal dw_xml, drels_xml, chart_by_rid, ct_xml
        if not (cal_slot and cal_slot["all_days"]):
            return
        bar_xml = uwo._build_calendar_bar_chart_xml(
            cal_slot, marker, tab=DAILY_TAB, start_row=cal_start_row_).encode("utf-8")
        existing_path = None
        for p in chart_by_rid.values():
            content = new_parts.get(p) or (zin.read(p) if p in zin.namelist() else None)
            if content and marker in content.decode("utf-8"):
                existing_path = p
                break
        if existing_path:
            repl[existing_path] = bar_xml
            bar_rid = next(rid for rid, p in chart_by_rid.items() if p == existing_path)
            dw_xml = uwo._update_calendar_bar_anchor(dw_xml, bar_rid, anchor_row)
        else:
            existing_nums = [int(m.group(1)) for n in (set(zin.namelist()) | set(new_parts))
                              for m in [re.match(r"xl/charts/chart(\d+)\.xml$", n)] if m]
            new_chart_path = f"xl/charts/chart{max(existing_nums, default=0) + 1}.xml"
            new_parts[new_chart_path] = bar_xml
            existing_rids = [int(rm) for rm in re.findall(r'Id="rId(\d+)"', drels_xml)]
            new_rid = f"rId{max(existing_rids, default=0) + 1}"
            rel_type = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart"
            new_rel = f'<Relationship Id="{new_rid}" Type="{rel_type}" Target="../charts/{new_chart_path.split("/")[-1]}"/>'
            drels_xml = drels_xml.replace("</Relationships>", new_rel + "</Relationships>")
            dw_xml = dw_xml.replace("</xdr:wsDr>", uwo._build_bar_chart_anchor_xml(new_rid, anchor_row) + "</xdr:wsDr>")
            chart_by_rid[new_rid] = new_chart_path
            ct_override = ('<Override ContentType="application/vnd.openxmlformats-officedocument.'
                            f'drawingml.chart+xml" PartName="/{new_chart_path}"/>')
            ct_xml = ct_xml.replace("</Types>", ct_override + "</Types>")
            state["ct_changed"] = True

    for marker, g, start_row, last_row, _title_style_id, _txt_style_id in placed:
        # 長條圖左上角固定對齊在該月報酬日曆的標題列(H欄),0-indexed 需減 1
        _apply_bar_slot(marker, g, start_row - 1, start_row)

    repl[chart_parts["drawing_path"]] = dw_xml.encode("utf-8")
    repl[chart_parts["drawing_rels_path"]] = drels_xml.encode("utf-8")
    if state["ct_changed"]:
        repl["[Content_Types].xml"] = ct_xml.encode("utf-8")


def sync(args):
    today = date.today()
    if args.date:
        today = datetime.strptime(args.date, "%Y/%m/%d").date()

    print(f"[國泰持股] {CATHAY_HOLDINGS}")
    snap = fetch_today_snapshot(today)
    if snap is None:
        print(f"今日({today})無 TWSE 收盤資料,跳過(非交易日或資料尚未產生)。")
        return
    mv, cost, pl, ret, halted = snap
    print(f"[{today}] 市值={mv:,.0f} 成本={cost:,.0f} 損益={pl:,.0f} 報酬率={ret:.2%}")
    if halted:
        print("  ⚠ 本日市值含停牌標的的停牌前價格:"
              + "、".join(f"{c}@{p}({pd})" for c, p, pd in halted))

    creds = uwo.get_creds()
    workdir = tempfile.mkdtemp(prefix="cathay_daily_")
    drive, meta, path_in, backup = uwo.download_xlsm(creds, workdir)
    print(f"[目標] {meta['name']}(雲端最後修改 {meta['modifiedTime']})")
    print(f"[備份] {backup}")

    hist_rows = _read_hist_rows(path_in)
    date_str = today.strftime("%Y/%m/%d")
    # 今天的配息:常數裡有就用它(人工固化優先),否則看今天是不是除息日自動算
    div_today = CATHAY_DIVIDENDS.get(date_str)
    if div_today is None:
        div_today = _today_dividend(today)
    hist_rows = [r for r in hist_rows if r[0] != date_str] + [
        (date_str, mv, cost, pl, None, float(div_today))]
    hist_rows.sort(key=lambda r: datetime.strptime(r[0], "%Y/%m/%d"))
    _check_dividends(hist_rows)
    _fm, _dm = uwo._hist_modes(hist_rows)
    _div_total = sum(r[5] for r in hist_rows)
    print(f"[口徑] flow_mode={_fm} div_mode={_dm}"
          f"｜已認列配息合計 {_div_total:,.0f} 元"
          f"（{'單日損益＝損益變化＋配息' if _dm else '單日損益＝損益變化'}）")

    if args.dry_run:
        print("--dry-run:只預覽,不寫入。")
        return
    if not args.yes:
        if input("確定寫入雲端 Wealth OS?(yes/no) ").strip().lower() != "yes":
            print("已取消。")
            return

    zin = zipfile.ZipFile(path_in)
    hist_part = uwo._locate_sheet_part(zin, HIST_TAB)
    hxml = zin.read(hist_part).decode("utf-8")
    new_hxml, note = _upsert_hist_row(hxml, date_str, mv, cost, pl, ret)
    print(f"[{HIST_TAB}] {note}")
    # F 欄配息整欄重寫(以 CATHAY_DIVIDENDS 為準,每次執行都收斂、冪等)。
    # ⚠ 這張表的 A 欄是**真日期數值**(Excel 序號),不是 sharedString;
    #   uwo._write_hist_flows 自 2026-11-05 起兩種都認,所以 sis 傳 [] 不會被用到。
    _divs = {r[0]: r[5] for r in hist_rows if r[5]}
    new_hxml = uwo._write_hist_flows(new_hxml, [], _divs,
                                     col=CATHAY_DIV_COL, header=CATHAY_DIV_HEADER)
    print(f"[{HIST_TAB}] {CATHAY_DIV_COL} 欄配息:{len(_divs)} 個除息日,合計 "
          f"{sum(_divs.values()):,.0f} 元")

    repl = {hist_part: new_hxml.encode("utf-8")}
    new_parts = {}
    _rebuild_daily_and_calendar(zin, hist_rows, repl, new_parts)

    path_out = path_in.replace(".xlsm", "_cathay.xlsm")
    with zipfile.ZipFile(path_out, "w") as zout:
        for info in zin.infolist():
            data = repl.get(info.filename)
            if data is None:
                data = zin.read(info.filename)
            zout.writestr(info, data, compress_type=info.compress_type)
        for p, data in new_parts.items():
            zout.writestr(p, data, compress_type=zipfile.ZIP_DEFLATED)
    zin.close()

    # 自檢:元件清單一致(除白名單新增)、XML 合法、可開檔
    from xml.dom import minidom
    za, zb = zipfile.ZipFile(path_in), zipfile.ZipFile(path_out)
    added = set(zb.namelist()) - set(za.namelist())
    removed = set(za.namelist()) - set(zb.namelist())
    assert not removed, f"元件被移除!{removed}"
    assert added <= set(new_parts), f"意外新增元件 {added - set(new_parts)}"
    changed = [n for n in za.namelist() if za.read(n) != zb.read(n)] + list(added)
    assert set(changed) <= set(repl) | set(new_parts), f"意外變動 {set(changed) - (set(repl) | set(new_parts))}"
    for n in changed:
        minidom.parseString(zb.read(n))
    za.close(); zb.close()
    openpyxl.load_workbook(path_out)   # 可開檔驗證

    media = MediaFileUpload(path_out, mimetype=uwo.XLSM_MIME, resumable=True)
    res = drive.files().update(fileId=uwo.XLSM_FILE_ID, media_body=media,
                                fields="id,name,size,version,modifiedTime").execute()
    print(f"✓ 已上傳(version {res['version']})")


def main():
    ap = argparse.ArgumentParser(description="國泰帳戶每日市值/損益快照 → Wealth OS")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_up = sub.add_parser("update", help="抓今日收盤價、更新 21_國泰資產歷史／03_國泰漲跌")
    p_up.add_argument("--date", help="指定日期(預設今天),例 2026/8/26")
    p_up.add_argument("--yes", action="store_true", help="免確認直接寫")
    p_up.add_argument("--dry-run", action="store_true", help="只預覽不寫入")
    args = ap.parse_args()
    if args.cmd == "update":
        sync(args)


if __name__ == "__main__":
    main()
