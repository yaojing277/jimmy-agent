#!/usr/bin/env python3
"""
router_traffic.py — 家用路由器(Hitron)每日 WAN 流量統計

資料來源:http://192.168.0.1/data/getSysInfo.asp(免登入 JSON)
  WRecPkt  = WAN 收(下載)累計,例 "352.10M Bytes"
  WSendPkt = WAN 送(上傳)累計
  systemUptime = 路由器開機時間,用來判斷「重開機歸零」
這兩個是「開機以來累計值」,不是每日流量;本腳本定時取樣、以相鄰兩筆的差值累加成每日流量。

指令:
  sample            取樣一次並附加到 samples.csv(launchd 每 5 分鐘叫一次)
  daily [--days N]  每日彙總(預設近 14 天);--csv 輸出 CSV
  status            看最新一筆樣本與路由器現值
  html [--open]     產生圖表網頁 report.html(每次 sample 後也會自動重產)
                    版面模板＝docs/router_traffic_report.html(安裝時要一起複製到腳本旁邊)
  monthly           每月用量(對上限)
  alert [--dry-run] 檢查本月用量門檻並推 LINE(每次 sample 後也會自動跑)
  test-line         推一則測試訊息,確認 LINE 金鑰可用
  set-home          在家用網路下執行一次:登記這台路由器(序號＋LAN MAC)到 config.json

只記家用網路(2.4G／5G 兩個 Wi-Fi 名稱是同一台 Hitron):
- macOS 會把 Wi-Fi 名稱遮成 <redacted>(launchd 下也讀不到),所以改認「路由器本身」:
  192.168.0.1 回傳的序號要在 home_routers 裡才記;抓不到時看閘道 MAC,確定是別台就安靜跳過。
- 在家卻抓不到 → 照舊 exit 1 大聲失敗;沒登記任何家用路由器 → exit 1(不默默照記)。
- 離家期間家裡其他裝置的流量不會漏:回家後第一筆差值會把那段一起算進來(除非期間路由器重開)。

每月上限與提醒(config.json,放 DATA_DIR;缺檔用預設值):
  {"monthly_cap_gb": 100, "alert_start_gb": 95, "alert_step_gb": 1,
   "cycle_start_day": 1,                 # 計費週期起始日(1=自然月)
   "adjust_gb": {"2026-12": 0},          # 某月取樣開始前已用的量(看 ISP 帳單/App 補)
   "alert_start_by_month": {"2026-12": 85}}  # 只改某個月的提醒起點;沒列的月份用 alert_start_gb
- 本月用量 ≥ 95 GB 推第一則,之後每多 1 GB 再推一則(96、97…,超過上限照推)。
- 狀態記 alert_state.json;**推播成功才登記**,失敗下次取樣自動重試(寧可重複,不可漏)。
- LINE 金鑰:環境變數 LINE_TOKEN/LINE_USER_ID,或 DATA_DIR/line_secrets.json
  ({"LINE_TOKEN": "...", "LINE_USER_ID": "..."},chmod 600)。缺金鑰時網頁頂端紅字警告。
- GB 一律 10⁹ 位元組(ISP 計量慣例;比 1024³ 早觸發,偏安全)。

⚠ 必須安裝到 ~/Library/Application Support/router-traffic/ 才能給 launchd 跑
  (TCC 擋 ~/Downloads),安裝指令見 com.jimmy.routertraffic.plist 檔頭。
  資料也存在那裡:samples.csv;日誌 ~/Library/Logs/router_traffic.log。

口徑與判斷:
- 差值歸屬「較晚那筆樣本」的本機日期。Mac 睡眠／關機期間的流量,
  只要路由器沒重開,下一次取樣的差值仍會算到(但會整段記在醒來那天)。
- 重開機判定=uptime 變小。重開後那一段以「新累計值」當差值;
  上一筆樣本之後、重開之前的流量救不回來 → 該日標「⚠ 重開機,可能少算」。
- uptime 沒變小、累計值卻變小 → 不是重開機(可能是 32 位元計數器繞回),
  無從得知繞回前多少 → 以新累計值計入並標「⚠ 計數器倒退」(寧可少記不猜)。
- 路由器的「M」當 1024² 位元組(無從外部驗證,顯示一律用同一換算,所以日與日之間可比)。
- 不認得的單位/格式 → 不寫樣本、exit 1 並印出原文(不可默默記成 0)。
"""
import csv
import datetime as dt
import json
import os
import re
import sys
import urllib.request

ROUTER_URL = os.environ.get("ROUTER_URL", "http://192.168.0.1/data/getSysInfo.asp")
DATA_DIR = os.environ.get(
    "ROUTER_TRAFFIC_DIR",
    os.path.expanduser("~/Library/Application Support/router-traffic"))
SAMPLES = os.path.join(DATA_DIR, "samples.csv")
FIELDS = ["ts", "uptime_s", "rx_bytes", "tx_bytes", "rx_raw", "tx_raw"]
GAP_WARN_S = 20 * 60  # 兩筆樣本間隔超過這個就標「有缺口」

UNITS = {"": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4}
GB = 10 ** 9  # 顯示與門檻用(ISP 慣例)

CONFIG = os.path.join(DATA_DIR, "config.json")
ALERT_STATE = os.path.join(DATA_DIR, "alert_state.json")
LINE_SECRETS = os.path.join(DATA_DIR, "line_secrets.json")
DEFAULT_CONFIG = {"monthly_cap_gb": 100, "alert_start_gb": 95, "alert_step_gb": 1,
                  "cycle_start_day": 1, "adjust_gb": {}, "alert_start_by_month": {}}


def alert_start(cfg, month):
    """該月的提醒起點:alert_start_by_month 有列就用它,否則用 alert_start_gb(下個月自動回到預設)。"""
    return float((cfg.get("alert_start_by_month") or {}).get(month, cfg["alert_start_gb"]))


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)  # 格式壞了就讓它炸:設定錯了不該靜默退回預設


def load_config():
    c = dict(DEFAULT_CONFIG)
    c.update(load_json(CONFIG, {}))
    return c


def month_key(ts, start_day=1):
    """計費週期代號 'YYYY-MM'(=週期開始的那個月)。"""
    y, m = ts.year, ts.month
    if ts.day < start_day:
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return "%04d-%02d" % (y, m)


def parse_bytes(s):
    """'352.10M Bytes' -> 位元組數(int)。不認得就 raise ValueError。"""
    m = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*([KMGT]?)\s*(?:Bytes?|B)\s*", s or "", re.I)
    if not m:
        raise ValueError("無法解析流量字串: %r" % s)
    return int(round(float(m.group(1)) * UNITS[m.group(2).upper()]))


def parse_uptime(s):
    """'00 Days,00 Hours,13 Minutes,57 Seconds' -> 秒數。"""
    parts = dict((u.lower(), int(n)) for n, u in
                 re.findall(r"(\d+)\s*(Days?|Hours?|Minutes?|Seconds?)", s or "", re.I))
    if not parts:
        raise ValueError("無法解析 uptime: %r" % s)
    g = lambda k: parts.get(k, parts.get(k + "s", 0))
    return g("day") * 86400 + g("hour") * 3600 + g("minute") * 60 + g("second")


def fetch():
    req = urllib.request.Request(ROUTER_URL, headers={"Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=10) as r:
        body = r.read().decode("utf-8", "replace")
    try:
        data = json.loads(body)
    except ValueError:
        raise ValueError("路由器回應不是 JSON(可能被轉到登入頁),前 200 字: %r" % body[:200])
    if isinstance(data, list):
        data = data[0]
    return {
        "uptime_s": parse_uptime(data.get("systemUptime")),
        "rx_raw": data.get("WRecPkt"),
        "tx_raw": data.get("WSendPkt"),
        "rx_bytes": parse_bytes(data.get("WRecPkt")),
        "tx_bytes": parse_bytes(data.get("WSendPkt")),
        "serial": str(data.get("serialNumber") or ""),
        "lan_mac": norm_mac(data.get("lanMacAdr")),
    }


def norm_mac(m):
    """'aa:b:cc:d:ee:f'(arp 會省略前導零) → 'aa:0b:cc:0d:ee:0f'。"""
    if not m:
        return ""
    parts = str(m).strip().lower().split(":")
    return ":".join(x.zfill(2) for x in parts) if len(parts) == 6 else ""


def gateway_mac():
    """目前預設閘道的 MAC;沒有預設路由(沒連網)回 NO_ROUTE;判斷不出來回 None(不代表不在家)。"""
    import subprocess
    try:
        r = subprocess.run(["route", "-n", "get", "default"], capture_output=True, text=True, timeout=5)
        ip = re.search(r"gateway:\s*(\S+)", r.stdout)
        if not ip:
            return NO_ROUTE if r.returncode != 0 or "not in table" in (r.stdout + r.stderr) else None
        a = subprocess.run(["arp", "-n", ip.group(1)], capture_output=True, text=True, timeout=5)
        m = re.search(r" at ([0-9a-f:]+) ", a.stdout, re.I)
        return norm_mac(m.group(1)) if m else None
    except Exception:
        return None


NO_ROUTE = "no-route"
PRESENCE = os.path.join(DATA_DIR, "presence.json")


def set_presence(home, reason, now):
    """只在「在家／不在家」切換時記一行日誌,避免離家期間每 5 分鐘洗版。"""
    old = load_json(PRESENCE, {})
    changed = old.get("home") != home
    p = {"home": home, "reason": reason, "checked": now.isoformat(),
         "since": now.isoformat() if changed else old.get("since", now.isoformat())}
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(PRESENCE, "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False)
    if changed:
        print("%s %s:%s" % (now.isoformat(), "回到家用網路,恢復取樣" if home else "離開家用網路,暫停取樣", reason))
    return changed


def _html_quiet(now):
    try:
        write_html()
    except Exception as e:
        print("%s 產生網頁失敗: %s: %s" % (now.isoformat(), type(e).__name__, e), file=sys.stderr)


def cmd_set_home():
    """在家用網路下執行:把這台路由器的序號＋LAN MAC 記進 config.json(只存本機,不進版控)。"""
    s = fetch()
    if not s["serial"]:
        print("路由器沒有回傳序號,無法登記", file=sys.stderr)
        return 1
    cfg = load_json(CONFIG, {})
    homes = cfg.setdefault("home_routers", [])
    if any(h.get("serial") == s["serial"] for h in homes):
        print("這台路由器已登記過。")
        return 0
    homes.append({"serial": s["serial"], "lan_mac": s["lan_mac"],
                  "added": dt.datetime.now().replace(microsecond=0).isoformat()})
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    print("已登記家用路由器(共 %d 台)。之後連到其他網路會自動暫停取樣。" % len(homes))
    return 0


def load_samples():
    if not os.path.exists(SAMPLES):
        return []
    with open(SAMPLES, newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["ts"] = dt.datetime.fromisoformat(r["ts"])
        for k in ("uptime_s", "rx_bytes", "tx_bytes"):
            r[k] = int(r[k])
    return rows


def cmd_sample():
    now = dt.datetime.now().replace(microsecond=0)
    homes = load_config().get("home_routers") or []
    if not homes:  # 沒設定就無從判斷在不在家 → 大聲失敗,不默默照記
        print("%s 尚未設定家用路由器:請在家用網路下執行 `router_traffic.py set-home`" % now.isoformat(),
              file=sys.stderr)
        return 1
    serials = set(h.get("serial") for h in homes)
    macs = set(h.get("lan_mac") for h in homes)
    try:
        s = fetch()
    except Exception as e:
        gm = gateway_mac()
        if gm and gm not in macs:  # 沒連網,或閘道確定是別台 → 不在家,不是錯誤
            set_presence(False, "沒有網路連線" if gm == NO_ROUTE else "閘道 MAC 不是家用路由器", now)
            _html_quiet(now)
            return 0
        # 在家(或判斷不出來)卻抓不到 → 真的失敗,要大聲
        print("%s 取樣失敗: %s: %s" % (now.isoformat(), type(e).__name__, e), file=sys.stderr)
        return 1
    if s["serial"] not in serials:  # 192.168.0.1 有回應,但是別台 Hitron
        set_presence(False, "192.168.0.1 是另一台路由器", now)
        _html_quiet(now)
        return 0
    set_presence(True, "家用路由器序號相符", now)
    s = dict((k, s[k]) for k in FIELDS if k in s)
    os.makedirs(DATA_DIR, exist_ok=True)
    new = not os.path.exists(SAMPLES)
    with open(SAMPLES, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow(dict(s, ts=now.isoformat()))
    try:  # 門檻提醒:失敗記進日誌＋狀態檔(網頁頂端會顯示),不登記門檻 → 下次取樣重試
        status, _ = check_alert(load_samples())
        if status.startswith("已推送"):
            print("%s %s" % (now.isoformat(), status))
        st = load_json(ALERT_STATE, {})
        if "error" in st:  # 這輪檢查順利完成 → 舊錯誤已不成立
            st.pop("error", None); st.pop("error_at", None)
            with open(ALERT_STATE, "w") as f:
                json.dump(st, f)
    except Exception as e:
        err = "%s: %s" % (type(e).__name__, e)
        print("%s 提醒失敗: %s" % (now.isoformat(), err), file=sys.stderr)
        st = load_json(ALERT_STATE, {})
        st.update({"error": err, "error_at": now.isoformat()})
        with open(ALERT_STATE, "w") as f:
            json.dump(st, f)
    try:  # 網頁是附加產出:失敗只記日誌,不讓取樣變失敗
        write_html()
    except Exception as e:
        print("%s 產生網頁失敗: %s: %s" % (now.isoformat(), type(e).__name__, e), file=sys.stderr)
    return 0


def daily_totals(rows):
    """回傳 {date: dict(rx, tx, n, flags:set)}。"""
    return bucket_totals(rows, lambda ts: ts.date())


def bucket_totals(rows, keyfn):
    """相鄰樣本差值依 keyfn(較晚那筆的時間) 分桶。每日／每小時共用同一套判斷。"""
    out = {}
    for prev, cur in zip(rows, rows[1:]):
        d = keyfn(cur["ts"])
        day = out.setdefault(d, {"rx": 0, "tx": 0, "n": 0, "flags": set()})
        gap = (cur["ts"] - prev["ts"]).total_seconds()
        if gap > GAP_WARN_S:
            day["flags"].add("缺口%d分" % (gap // 60))
        if cur["uptime_s"] < prev["uptime_s"]:
            drx, dtx = cur["rx_bytes"], cur["tx_bytes"]
            day["flags"].add("⚠重開機,可能少算")
        else:
            drx = cur["rx_bytes"] - prev["rx_bytes"]
            dtx = cur["tx_bytes"] - prev["tx_bytes"]
            if drx < 0 or dtx < 0:
                day["flags"].add("⚠計數器倒退")
                drx = cur["rx_bytes"] if drx < 0 else drx
                dtx = cur["tx_bytes"] if dtx < 0 else dtx
        day["rx"] += drx
        day["tx"] += dtx
        day["n"] += 1
    return out


def gb(b):
    return b / GB


def monthly_totals(rows, cfg):
    """{月: dict(rx, tx, n, flags, adjust, used)};used=rx+tx+adjust(位元組)。"""
    sd = int(cfg["cycle_start_day"])
    tot = bucket_totals(rows, lambda ts: month_key(ts, sd))
    first_m = month_key(rows[0]["ts"], sd) if rows else None
    for k, t in tot.items():
        t["adjust"] = int(float(cfg["adjust_gb"].get(k, 0)) * GB)
        t["used"] = t["rx"] + t["tx"] + t["adjust"]
        if k == first_m and not t["adjust"]:
            t["flags"].add("取樣自 %s 起,之前未計入" % rows[0]["ts"].strftime("%m/%d"))
    return tot


def current_month(rows, cfg, now=None):
    now = now or dt.datetime.now()
    k = month_key(now, int(cfg["cycle_start_day"]))
    t = monthly_totals(rows, cfg).get(k)
    if t is None:
        adj = int(float(cfg["adjust_gb"].get(k, 0)) * GB)
        t = {"rx": 0, "tx": 0, "n": 0, "flags": set(), "adjust": adj, "used": adj}
    return k, t


def line_creds():
    tok = os.environ.get("LINE_TOKEN", "")
    uid = os.environ.get("LINE_USER_ID", "")
    if not (tok and uid):
        s = load_json(LINE_SECRETS, {})
        tok = tok or s.get("LINE_TOKEN", "")
        uid = uid or s.get("LINE_USER_ID", "")
    return (tok, uid) if tok and uid else None


def line_push(text):
    cred = line_creds()
    if not cred:
        raise RuntimeError("沒有 LINE 金鑰(LINE_TOKEN/LINE_USER_ID 或 %s)" % LINE_SECRETS)
    body = json.dumps({"to": cred[1], "messages": [{"type": "text", "text": text}]}).encode()
    req = urllib.request.Request("https://api.line.me/v2/bot/message/push", data=body, headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + cred[0]})
    with urllib.request.urlopen(req, timeout=15) as r:
        if r.status != 200:
            raise RuntimeError("LINE 回應 HTTP %s" % r.status)


def alert_message(k, t, cfg, level, rows):
    cap = float(cfg["monthly_cap_gb"])
    used = gb(t["used"])
    today = daily_totals(rows).get(dt.date.today())
    head = ("🚨 本月網路已超過上限" if used >= cap else "⚠️ 本月網路用量提醒")
    lines = [head,
             "%s 已用 %.1f GB / %.0f GB(%.0f%%)" % (k, used, cap, used / cap * 100),
             ("超出 %.1f GB" % (used - cap)) if used >= cap else ("剩 %.1f GB" % (cap - used))]
    if today:
        lines.append("今天已用 %.1f GB" % gb(today["rx"] + today["tx"]))
    lines.append("下次提醒:%s GB" % fmt_num(level + float(cfg["alert_step_gb"])))
    if t["flags"]:
        lines.append("※ 本月有 %s,實際用量可能更高" % "、".join(sorted(t["flags"])))
    return "\n".join(lines)


def fmt_num(x):
    return ("%d" % x) if float(x).is_integer() else ("%.1f" % x)


def alert_level(used_gb, start, step):
    """尚未到 start → None;否則回傳已跨過的最高門檻(start, start+step, …)。"""
    if used_gb < start:
        return None
    return start + int((used_gb - start) // step) * step


def check_alert(rows, dry_run=False, now=None):
    """門檻提醒。回傳 (狀態字串, 訊息或 None)。推播成功才登記。"""
    cfg = load_config()
    k, t = current_month(rows, cfg, now)
    used = gb(t["used"])
    lvl = alert_level(used, alert_start(cfg, k), float(cfg["alert_step_gb"]))
    st = load_json(ALERT_STATE, {})
    last = st.get("last_level") if st.get("month") == k else None
    if lvl is None or (last is not None and lvl <= last):
        return ("%s 已用 %.2f GB,無需提醒(上次提醒 %s)" % (k, used, last), None)
    msg = alert_message(k, t, cfg, lvl, rows)
    if dry_run:
        return ("[dry-run] 會推送(門檻 %s GB)" % fmt_num(lvl), msg)
    line_push(msg)  # 失敗直接拋出 → 不登記,下次取樣重試
    with open(ALERT_STATE + ".tmp", "w") as f:
        json.dump({"month": k, "last_level": lvl,
                   "sent_at": dt.datetime.now().replace(microsecond=0).isoformat()}, f)
    os.replace(ALERT_STATE + ".tmp", ALERT_STATE)  # 成功即覆蓋,舊的 error 一併清掉
    return ("已推送(門檻 %s GB)" % fmt_num(lvl), msg)


def cmd_monthly():
    rows = load_samples()
    cfg = load_config()
    if len(rows) < 2:
        print("樣本不足。")
        return 0
    cap = float(cfg["monthly_cap_gb"])
    tot = monthly_totals(rows, cfg)
    print("%-8s  %9s  %9s  %9s  %9s  %6s  %s" % ("月份", "下載GB", "上傳GB", "補登GB", "合計GB", "占上限", "備註"))
    for k in sorted(tot):
        t = tot[k]
        print("%-8s  %9.2f  %9.2f  %9.2f  %9.2f  %5.0f%%  %s" % (
            k, gb(t["rx"]), gb(t["tx"]), gb(t["adjust"]), gb(t["used"]),
            gb(t["used"]) / cap * 100, "、".join(sorted(t["flags"]))))
    st = load_json(ALERT_STATE, {})
    print("上限 %s GB,%s GB 起每 %s GB 提醒;上次提醒:%s" % (
        fmt_num(cap), fmt_num(alert_start(cfg, current_month(rows, cfg)[0])), fmt_num(cfg["alert_step_gb"]),
        st or "無"))
    over = cfg.get("alert_start_by_month") or {}
    if over:
        print("按月覆寫提醒起點:%s(其他月份 %s GB)" % (
            "、".join("%s→%s GB" % (k, fmt_num(v)) for k, v in sorted(over.items())), fmt_num(cfg["alert_start_gb"])))
    if not line_creds():
        print("⚠ 沒有 LINE 金鑰——到門檻也送不出提醒")
    return 0


def cmd_daily(argv):
    days = 14
    if "--days" in argv:
        days = int(argv[argv.index("--days") + 1])
    rows = load_samples()
    if len(rows) < 2:
        print("樣本不足(%d 筆),至少要兩筆才算得出流量。" % len(rows))
        return 0
    tot = daily_totals(rows)
    keys = sorted(tot)[-days:]
    if "--csv" in argv:
        w = csv.writer(sys.stdout)
        w.writerow(["date", "download_GB", "upload_GB", "total_GB", "intervals", "flags"])
        for d in keys:
            t = tot[d]
            w.writerow([d, "%.3f" % gb(t["rx"]), "%.3f" % gb(t["tx"]),
                        "%.3f" % gb(t["rx"] + t["tx"]), t["n"], ";".join(sorted(t["flags"]))])
        return 0
    print("%-10s  %10s  %10s  %10s  %5s  %s" % ("日期", "下載GB", "上傳GB", "合計GB", "區間", "備註"))
    for d in keys:
        t = tot[d]
        print("%-10s  %10.3f  %10.3f  %10.3f  %5d  %s" % (
            d, gb(t["rx"]), gb(t["tx"]), gb(t["rx"] + t["tx"]), t["n"],
            "、".join(sorted(t["flags"]))))
    first = rows[0]["ts"].date()
    if keys and keys[0] == first:
        print("※ %s 是開始取樣的第一天,不是整天。" % first)
    return 0


REPORT = os.path.join(DATA_DIR, "report.html")
_HERE = os.path.dirname(os.path.abspath(__file__))
# 安裝目錄：模板在腳本旁邊；repo 內：2026-12-13 起在 ../docs/
HTML_TEMPLATE = next((p for p in (os.path.join(_HERE, "router_traffic_report.html"),
                                  os.path.join(_HERE, "..", "docs", "router_traffic_report.html")) if os.path.isfile(p)),
                     os.path.join(_HERE, "router_traffic_report.html"))


def build_report_data(rows, days=60, hours=48):
    tot = daily_totals(rows)
    dkeys = sorted(tot)[-days:]
    daily = [{"key": d.isoformat(), "rx": tot[d]["rx"], "tx": tot[d]["tx"], "n": tot[d]["n"],
              "flags": sorted(tot[d]["flags"])} for d in dkeys]
    hourly = []
    if rows:
        h = bucket_totals(rows, lambda ts: ts.replace(minute=0, second=0))
        end = rows[-1]["ts"].replace(minute=0, second=0)
        for i in range(hours - 1, -1, -1):  # 補零:沒樣本的小時也要佔一格,缺口才看得出來
            k = end - dt.timedelta(hours=i)
            t = h.get(k)
            hourly.append({"key": k.isoformat(), "rx": t["rx"] if t else 0, "tx": t["tx"] if t else 0,
                           "n": t["n"] if t else 0, "flags": sorted(t["flags"]) if t else []})
    last = rows[-1] if rows else None
    cfg = load_config()
    monthly = []
    if len(rows) >= 2:
        mt = monthly_totals(rows, cfg)
        monthly = [{"key": k, "rx": mt[k]["rx"], "tx": mt[k]["tx"], "adjust": mt[k]["adjust"],
                    "used": mt[k]["used"], "flags": sorted(mt[k]["flags"])} for k in sorted(mt)]
    ck, ct = current_month(rows, cfg)
    st = load_json(ALERT_STATE, {})
    month = {"key": ck, "used": ct["used"], "flags": sorted(ct["flags"]),
             "cap_gb": float(cfg["monthly_cap_gb"]), "alert_start_gb": alert_start(cfg, ck),
             "alert_step_gb": float(cfg["alert_step_gb"]), "cycle_start_day": int(cfg["cycle_start_day"]),
             "last_level": st.get("last_level") if st.get("month") == ck else None,
             "sent_at": st.get("sent_at") if st.get("month") == ck else None,
             "error": st.get("error"), "error_at": st.get("error_at"),
             "line_ok": bool(line_creds())}
    return {
        "presence": load_json(PRESENCE, None),
        "month": month,
        "monthly": monthly,
        "generated": dt.datetime.now().replace(microsecond=0).isoformat(),
        "first": rows[0]["ts"].isoformat() if rows else None,
        "last": last["ts"].isoformat() if last else None,
        "samples": len(rows),
        "gap_warn_s": GAP_WARN_S,
        "daily": daily,
        "hourly": hourly,
    }


def write_html(path=REPORT):
    with open(HTML_TEMPLATE, encoding="utf-8") as f:
        tpl = f.read()
    data = json.dumps(build_report_data(load_samples()), ensure_ascii=False)
    html = tpl.replace("/*__DATA__*/null", data.replace("</", "<\\/"))
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(html)
    os.replace(tmp, path)  # 原子替換:瀏覽器重新整理時不會讀到寫一半的檔
    return path


def cmd_html(argv):
    p = write_html()
    print("已產生:", p)
    if "--open" in argv:
        os.system('open "%s"' % p)
    return 0


def cmd_status():
    rows = load_samples()
    print("樣本檔:", SAMPLES, "(%d 筆)" % len(rows))
    if rows:
        r = rows[-1]
        print("最新樣本: %s  下載 %s  上傳 %s  uptime %ds" % (
            r["ts"], r["rx_raw"], r["tx_raw"], r["uptime_s"]))
        age = (dt.datetime.now() - r["ts"]).total_seconds()
        if age > GAP_WARN_S:
            print("⚠ 最新樣本已是 %d 分鐘前——排程可能沒在跑" % (age // 60))
    s = fetch()
    print("路由器現值: 下載 %s  上傳 %s  uptime %ds" % (s["rx_raw"], s["tx_raw"], s["uptime_s"]))
    return 0


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "sample":
        return cmd_sample()
    if cmd == "daily":
        return cmd_daily(argv[1:])
    if cmd == "status":
        return cmd_status()
    if cmd == "html":
        return cmd_html(argv[1:])
    if cmd == "set-home":
        return cmd_set_home()
    if cmd == "monthly":
        return cmd_monthly()
    if cmd == "alert":
        status, msg = check_alert(load_samples(), dry_run="--dry-run" in argv)
        print(status)
        if msg:
            print("----\n" + msg)
        return 0
    if cmd == "test-line":
        line_push("✅ router_traffic 測試訊息:LINE 推播可用。")
        print("已送出,請看 LINE。")
        return 0
    print("未知指令: %s" % cmd, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
