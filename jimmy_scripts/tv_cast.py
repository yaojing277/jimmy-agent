#!/usr/bin/env python3
"""tv_cast.py — 以 DLNA／UPnP 控制區網內的智慧電視（BenQ Smart TV 實測可用）

短指令：~/.local/bin/tv 轉呼叫本檔 → tv（播剪貼簿網址）／tv "網址"／tv pause｜play｜stop

用法：
    python3 tv_cast.py discover              # SSDP 搜尋區網內的 DLNA 播放端
    python3 tv_cast.py status                # 播放狀態、目前網址、音量
    python3 tv_cast.py push 照片.jpg          # 推圖片：電視抓完就收工
    python3 tv_cast.py push 片名              # 只給檔名＝到 ~/Downloads/Temp 找（副檔名可省）；含 / 才當路徑
    python3 tv_cast.py push 影片.mp4          # 推影片／音樂：持續供檔到播完或 Ctrl-C
    python3 tv_cast.py yt "影片網址"          # 下載（≤1080p，必要時轉 H.264＋AAC）→ 存到 ~/Downloads/Temp → 推到電視
                                             #   YouTube 以外的網站也行（yt-dlp 支援的網站或影片直連）
    python3 tv_cast.py yt                    # 不給網址＝讀剪貼簿（免去 zsh 把網址的 ? 當萬用字元）
    python3 tv_cast.py yt "網址" --keep ~/Movies/電視   # 改存到指定資料夾（檔名＝片名）
    python3 tv_cast.py yt "網址" --no-keep   # 不保留，播完刪除
    python3 tv_cast.py yt "網址" --volume 10 # 順便設音量；不給就不動音量
    python3 tv_cast.py play | pause | stop
    python3 tv_cast.py ff [秒] | rw [秒]      # 快轉／倒轉，預設 5 秒
    python3 tv_cast.py seek 1:05:30          # 跳到指定時間
    python3 tv_cast.py remote                # 顯示手機遙控網頁的 QR 碼（網頁在播放期間才連得上）
    播放中的視窗可直接按鍵：→／← 5 秒、↑／↓ 5 分鐘、空白鍵 暫停／繼續
    python3 tv_cast.py volume                # 讀音量
    python3 tv_cast.py volume 15             # 設音量
    python3 tv_cast.py mute on|off

電視位置：--host IP > 環境變數 TV_HOST > SSDP 自動搜尋（DHCP 會換 IP，所以預設不寫死）。

⚠ 成功與否的判準：**電視有沒有真的來抓檔案**（伺服器收到來自電視 IP 的 GET），
   不是 SOAP 回 200。指令被接受但電視沒來抓＝靜默失敗，這裡會 exit 1。
⚠ DLNA 做不到開關機、切訊號源、開 App——那些要電視開啟 ADB 網路偵錯。
"""
import argparse
import http.server
import json
import mimetypes
import os
import re
import secrets
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import termios
import threading
import time
import tty
import urllib.parse
import urllib.request
from xml.sax.saxutils import escape

SSDP_ADDR = ("239.255.255.250", 1900)
RENDERER_ST = "urn:schemas-upnp-org:device:MediaRenderer:1"
FETCH_TIMEOUT = 20          # 推送後等電視來抓檔的秒數
POLL_SEC = 2
KEEP_DEFAULT = "~/Downloads/Temp"      # 沒指定 --keep 資料夾時存這裡
YT_TRIES = 3
FETCH_LOG = os.path.expanduser("~/Library/Logs/tv_cast_fetch.log")
# 2016 年的電視：H.264＋AAC 最保險；DLNA 宣稱支援 MKV/WebM 只代表認得容器，不代表解得了 VP9/AV1
YT_FORMAT = ("bv*[vcodec^=avc1][height<=1080]+ba[acodec^=mp4a]/b[vcodec^=avc1][acodec^=mp4a][height<=1080]"
             # 其他網站常不標編碼或高度（<=? 表示未知也收），抓下來再由 tv_ready() 檢查
             "/bv*[height<=?1080]+ba/b[height<=?1080]/bv*+ba/b")


# ───────────────────────── 搜尋與裝置描述 ─────────────────────────

def ssdp_search(timeout=4.0, st=RENDERER_ST):
    """回傳 {location: ip}；同時送 MediaRenderer 與 ssdp:all，有些電視只回後者。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    s.settimeout(0.5)
    for target in (st, "ssdp:all"):
        msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\n"
               'MAN: "ssdp:discover"\r\nMX: 2\r\nST: %s\r\n\r\n' % target)
        s.sendto(msg.encode(), SSDP_ADDR)
    found, end = {}, time.time() + timeout
    while time.time() < end:
        try:
            data, addr = s.recvfrom(8192)
        except socket.timeout:
            continue
        m = re.search(r"^location:\s*(\S+)", data.decode(errors="ignore"), re.I | re.M)
        if m:
            found.setdefault(m.group(1), addr[0])
    s.close()
    return found


def _tag(xml, name):
    m = re.search(r"<%s>([^<]*)</%s>" % (name, name), xml)
    return m.group(1).strip() if m else ""


def describe(location):
    """讀裝置描述，回傳 dict（含各服務的完整 controlURL）；不是播放端回 None。"""
    try:
        xml = urllib.request.urlopen(location, timeout=5).read().decode("utf-8", "ignore")
    except Exception:
        return None
    base = _tag(xml, "URLBase") or location
    services = {}
    for blk in re.findall(r"<service>(.*?)</service>", xml, re.S):
        st = _tag(blk, "serviceType")
        m = re.search(r"service:(\w+):\d", st)
        if m:
            # 實測這台的 controlURL 沒有開頭斜線（control/AVTransport），一律用 urljoin
            services[m.group(1)] = (st, urllib.parse.urljoin(base, _tag(blk, "controlURL")))
    if "AVTransport" not in services:
        return None
    return {"location": location, "host": urllib.parse.urlparse(location).hostname,
            "name": _tag(xml, "friendlyName"), "maker": _tag(xml, "manufacturer"),
            "model": _tag(xml, "modelName"), "services": services}


def discover(verbose=False):
    devs = [d for d in (describe(loc) for loc in ssdp_search()) if d]
    if verbose:
        if not devs:
            print("找不到任何 DLNA 播放端（電視可能關機或待機中）")
        for d in devs:
            print(f"{d['host']:<16} {d['name'] or '?'}  "
                  f"[{d['maker'] or '製造商未提供'} {d['model']}]  {d['location']}")
    return devs


def find_tv(host):
    """--host / TV_HOST 只用來篩選 SSDP 結果；都沒給就取第一台（名稱含 TV 優先）。"""
    host = host or os.environ.get("TV_HOST")
    devs = discover() or discover()      # SSDP 走 UDP，偶爾整輪漏接，空的就再找一次
    if host:
        devs = [d for d in devs if d["host"] == host]
        if not devs:
            sys.exit(f"✗ {host} 沒有回應 SSDP，或不是 DLNA 播放端")
    if not devs:
        sys.exit("✗ 區網內找不到 DLNA 播放端（電視開機了嗎？）")
    devs.sort(key=lambda d: "tv" not in d["name"].lower())
    if len(devs) > 1 and not host:
        print(f"⚠ 找到 {len(devs)} 台播放端，使用 {devs[0]['host']}（{devs[0]['name']}），"
              f"可用 --host 指定", file=sys.stderr)
    return devs[0]


# ───────────────────────── SOAP ─────────────────────────

class SoapError(Exception):
    pass


def soap(dev, service, action, **args):
    st, url = dev["services"][service]
    body = "".join(f"<{k}>{v}</{k}>" for k, v in args.items())
    env = ('<?xml version="1.0" encoding="utf-8"?>'
           '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
           's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
           f'<u:{action} xmlns:u="{st}">{body}</u:{action}></s:Body></s:Envelope>')
    req = urllib.request.Request(url, data=env.encode("utf-8"), headers={
        "Content-Type": 'text/xml; charset="utf-8"', "SOAPACTION": f'"{st}#{action}"'})
    try:
        return urllib.request.urlopen(req, timeout=8).read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")
        msg = _tag(detail, "errorDescription") or _tag(detail, "faultstring") or str(e)
        raise SoapError(f"{action} 失敗：{msg}（HTTP {e.code}）") from None


def transport(dev):
    x = soap(dev, "AVTransport", "GetTransportInfo", InstanceID=0)
    return _tag(x, "CurrentTransportState")


def current_uri(dev):
    return _tag(soap(dev, "AVTransport", "GetMediaInfo", InstanceID=0), "CurrentURI")


def get_volume(dev):
    x = soap(dev, "RenderingControl", "GetVolume", InstanceID=0, Channel="Master")
    return int(_tag(x, "CurrentVolume") or -1)


# ───────────────────────── 臨時檔案伺服器 ─────────────────────────

def local_ip_toward(host):
    """取得「通往電視那張網卡」的本機 IP（不實際送封包）。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((host, 1900))
        return s.getsockname()[0]
    finally:
        s.close()


def dlna_profile(mime):
    if mime.startswith("image/"):
        return "object.item.imageItem.photo", "Interactive", "DLNA.ORG_FLAGS=00f00000000000000000000000000000"
    cls = "object.item.videoItem" if mime.startswith("video/") else "object.item.audioItem.musicTrack"
    # OP=01＝支援 Range 跳轉；不宣告的話部分電視無法快轉或直接拒播
    return cls, "Streaming", "DLNA.ORG_OP=01;DLNA.ORG_CI=0;DLNA.ORG_FLAGS=01700000000000000000000000000000"


class MediaServer:
    """只供一個檔案、支援 Range，並記錄來自電視的請求（這是唯一可信的成功證據）。"""

    def __init__(self, path, mime, tv_host, bind_ip):
        self.path, self.mime, self.tv_host = path, mime, tv_host
        self.size = os.path.getsize(path)
        self.route = "/media/" + secrets.token_hex(6) + (os.path.splitext(path)[1].lower() or "")
        self.tv_hits = 0          # 電視發出的 GET 次數
        self.tv_bytes = 0         # 已送給電視的位元組
        self.fetches = []         # 電視每次 GET：(開始時刻, 起, 迄, 實際送出, 秒數)
        self.full_sent = threading.Event()
        _, self.transfer_mode, flags = dlna_profile(mime)
        self.features = flags
        srv = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _head(self):
                if self.path.split("?")[0] != srv.route:
                    self.send_error(404)
                    return None
                start, end = 0, srv.size - 1
                rng = self.headers.get("Range")
                m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
                if m and (m.group(1) or m.group(2)):
                    if m.group(1):
                        start = int(m.group(1))
                        end = int(m.group(2)) if m.group(2) else end
                    else:                          # bytes=-N（取最後 N 個位元組）
                        start = max(0, srv.size - int(m.group(2)))
                    end = min(end, srv.size - 1)
                    if start > end:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{srv.size}")
                        self.end_headers()
                        return None
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{end}/{srv.size}")
                else:
                    self.send_response(200)
                self.send_header("Content-Type", srv.mime)
                self.send_header("Content-Length", str(end - start + 1))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("transferMode.dlna.org", srv.transfer_mode)
                self.send_header("contentFeatures.dlna.org", srv.features)
                self.end_headers()
                return start, end

            def do_HEAD(self):
                self._head()

            def do_GET(self):
                r = self._head()
                if r is None:
                    return
                from_tv = self.client_address[0] == srv.tv_host
                if from_tv:
                    srv.tv_hits += 1
                start, end = r
                sent = 0
                t0 = time.time()
                try:
                    with open(srv.path, "rb") as f:
                        f.seek(start)
                        left = end - start + 1
                        while left > 0:
                            chunk = f.read(min(256 * 1024, left))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            sent += len(chunk)
                            left -= len(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass                            # 電視中途斷線（跳轉、停止）屬正常
                if from_tv:
                    srv.tv_bytes += sent
                    srv.fetches.append((t0, start, end, sent, time.time() - t0))
                    if start == 0 and sent == srv.size:
                        srv.full_sent.set()

        class Quiet(http.server.ThreadingHTTPServer):
            # 電視播完會直接切斷 keep-alive 連線（實測每支影片 8 次），屬正常，不印 traceback
            def handle_error(self, request, client_address):
                if not isinstance(sys.exc_info()[1], (ConnectionResetError, BrokenPipeError)):
                    super().handle_error(request, client_address)

        self.httpd = Quiet((bind_ip, 0), H)
        self.httpd.daemon_threads = True
        self.url = f"http://{bind_ip}:{self.httpd.server_address[1]}{self.route}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


    def fetch_report(self, title):
        """把電視每次抓檔的範圍附加到 FETCH_LOG，並印一行摘要。
        2026-12-13 實測 40 MB 的短片被抓了約 12 倍流量，這份紀錄用來看是哪一段在重抓。"""
        rows = sorted(self.fetches)
        if not rows:
            return
        mb = 1e6
        print(f"  抓檔 {len(rows)} 次，共 {self.tv_bytes / mb:.0f} MB（檔案 {self.size / mb:.0f} MB 的 "
              f"{self.tv_bytes / self.size:.1f} 倍），明細 {FETCH_LOG}")
        try:
            with open(FETCH_LOG, "a", encoding="utf-8") as f:
                f.write(f"\n# {time.strftime('%Y-%m-%d %H:%M:%S')} {title} size={self.size}\n")
                for t, start, end, sent, sec in rows:
                    f.write(f"{time.strftime('%H:%M:%S', time.localtime(t))} "
                            f"要求 {start}-{end} 送出 {sent} 歷時 {sec:.1f}s\n")
        except OSError as e:
            print(f"⚠ 抓檔紀錄寫不進去：{e}")


# ───────────────────────── 指令 ─────────────────────────

def set_uri(dev, url, didl, tries=4):
    """正在播放時換網址，這台電視回「Transport locked」(HTTP 500)，且 Stop 後
    要等它真的離開 PLAYING 才收（實測 Stop 後立刻重設仍是 locked）。"""
    args = dict(InstanceID=0, CurrentURI=escape(url), CurrentURIMetaData=escape(didl))
    if transport(dev) not in ("STOPPED", "NO_MEDIA_PRESENT"):
        soap(dev, "AVTransport", "Stop", InstanceID=0)
    for i in range(tries):
        end = time.time() + 5
        while time.time() < end and transport(dev) not in ("STOPPED", "NO_MEDIA_PRESENT"):
            time.sleep(0.5)
        try:
            return soap(dev, "AVTransport", "SetAVTransportURI", **args)
        except SoapError:
            if i == tries - 1:
                raise
            time.sleep(1.5)


# ── 手機遙控網頁：播放期間開在固定埠，網址含隨機金鑰 ──

REMOTE_PORT = 8770
REMOTE_KEY_FILE = os.path.expanduser("~/.config/tv_remote_key")
REMOTE_HTML = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "docs", "tv_remote.html")


def remote_key():
    """固定金鑰（手機才能存書籤）。沒有它的話，同一個 Wi-Fi 的人都能操作並看到片名。"""
    try:
        with open(REMOTE_KEY_FILE) as f:
            k = f.read().strip()
        if re.fullmatch(r"[0-9a-f]{16,}", k):
            return k
    except OSError:
        pass
    k = secrets.token_hex(8)
    os.makedirs(os.path.dirname(REMOTE_KEY_FILE), exist_ok=True)
    with os.fdopen(os.open(REMOTE_KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(k + "\n")
    return k


def remote_url(host):
    return f"http://{host}:{REMOTE_PORT}/{remote_key()}/"


class Remote:
    """手機遙控伺服器。開不起來只印警告，不影響播放。"""

    def __init__(self, dev, title, bind_ip):
        self.httpd, self.closed = None, False
        base, lock, seen = f"/{remote_key()}/", threading.Lock(), set()

        def do(body):
            act = body.get("act")
            with lock:                          # 連續操作依序送，避免互相蓋掉
                if act == "seek":
                    d, t = body.get("delta"), body.get("target")
                    if type(d) is not int and type(t) is not int:
                        raise ValueError("缺少跳轉秒數")
                    seek(dev, delta=d if type(d) is int else None, target=t if type(t) is int else None)
                elif act == "play":
                    resume(dev)
                elif act == "pause":
                    pause(dev)
                elif act == "stop":
                    soap(dev, "AVTransport", "Stop", InstanceID=0)
                else:
                    raise ValueError("不認得的操作")
            return {"ok": True}

        def state():
            (pos, total), st = position(dev), transport(dev)
            if st == "TRANSITIONING" and time.time() - _last_seek[0] < 10:
                pos = _last_seek[1]             # 跳轉途中電視還在回報舊位置
            return {"title": title, "state": st, "pos": pos, "total": total,
                    "ver": int(os.path.getmtime(REMOTE_HTML))}     # 網頁改版時讓手機自動重新載入

        class H(http.server.BaseHTTPRequestHandler):
            timeout = 15

            def log_message(self, *a):
                pass

            def reply(self, code, data, ctype="application/json"):
                self.send_response(code)
                self.send_header("Content-Type", ctype + "; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)

            def call(self, fn, *a):
                try:
                    out, code = fn(*a), 200
                except ValueError as e:
                    out, code = {"error": str(e)}, 400
                except Exception as e:
                    out, code = {"error": f"電視沒有回應：{e}"}, 502
                self.reply(code, json.dumps(out, ensure_ascii=False).encode())

            def do_GET(self):
                ip = self.client_address[0]
                if self.path.startswith(base) and ip not in seen and ip != bind_ip:
                    seen.add(ip)
                    print(f"  📱 手機已連上（{ip}）")
                if self.path == base:
                    with open(REMOTE_HTML, "rb") as f:
                        self.reply(200, f.read(), "text/html")
                elif self.path == base + "state":
                    self.call(state)
                else:
                    self.reply(404, b"{}")

            def do_POST(self):
                n = self.headers.get("Content-Length") or ""
                if self.path != base + "do":
                    return self.reply(404, b"{}")
                if not n.isdigit() or int(n) > 1000:
                    return self.reply(400, b"{}")
                try:
                    body = json.loads(self.rfile.read(int(n)))
                except ValueError:
                    body = None
                self.call(do, body if isinstance(body, dict) else {})

        class S(http.server.ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, request, client_address):
                pass                            # 手機鎖屏、切頁會直接斷線，屬正常

        def start():
            # 換片時上一個播放程式要幾秒才會退場、放開這個埠，所以等它一下
            for i in range(12):
                try:
                    httpd = S((bind_ip, REMOTE_PORT), H)
                    break
                except OSError as e:
                    err = e
                    time.sleep(1)
                    if self.closed:
                        return
            else:
                print(f"⚠ 手機遙控開不起來：{err}（不影響播放）")
                return
            self.httpd = httpd
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            if self.closed:
                self.close()
                return
            print("  📱 手機遙控已開啟（第一次用：另開視窗執行 tv remote 掃 QR 碼）")

        threading.Thread(target=start, daemon=True).start()

    def close(self):
        self.closed = True
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()


def cmd_remote():
    name = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True).stdout.strip()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.0.1", 9))           # 只為了問出本機區網 IP，不會真的送封包
        ip = s.getsockname()[0]
    finally:
        s.close()
    url = remote_url(f"{name}.local" if name else ip)   # .local 不受 DHCP 換 IP 影響，書籤不會失效
    print(f"手機和 Mac 連同一個 Wi-Fi，播放中打開：\n  {url}\n打不開時改用：\n  {remote_url(ip)}")
    png = os.path.join(tempfile.gettempdir(), "tv_remote_qr.png")
    code = ('import AppKit;import CoreImage;let a=CommandLine.arguments;'
            'let f=CIFilter(name:"CIQRCodeGenerator")!;f.setValue(a[1].data(using:.utf8),forKey:"inputMessage");'
            'let i=f.outputImage!.transformed(by:CGAffineTransform(scaleX:12,y:12));'
            'let b=NSBitmapImageRep(ciImage:i);'
            'try! b.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:a[2]))')
    try:
        r = subprocess.run(["swift", "-", url, png], input=code, capture_output=True, text=True, timeout=120)
        if r.returncode == 0 and os.path.isfile(png):
            subprocess.run(["open", png])
            print("QR 碼已開啟，用手機相機掃描即可。")
            return
    except (OSError, subprocess.TimeoutExpired):
        pass
    print("（QR 碼產生失敗，請手動輸入上面的網址）")


# ── 快轉／倒轉：遙控器按鍵只有電視收得到，所以由 Mac 送 DLNA Seek（2026-12-13 實測這台支援）──

STEP, BIG_STEP = 5, 300            # 左右鍵、上下鍵一次跳的秒數
_last_seek = [0.0, 0]               # (送出時刻, 目標秒數)：連按時以上次目標接著算，不等電視回報


def to_sec(s):
    """'1:05:30'／'5:30'／'90' → 秒；格式不對回 None。"""
    if not re.fullmatch(r"\d+(:[0-5]?\d){0,2}", s or ""):
        return None
    n = 0
    for part in s.split(":"):
        n = n * 60 + int(part)
    return n


def hms(sec):
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


_known = [0, 0]                     # 最後一次有效的 (位置, 總長)


def position(dev):
    """回傳 (位置, 總長)。⚠ 這台電視暫停時兩者都回報 0（2026-12-13 實測），
    照用會讓暫停中的快轉從頭算起，所以總長為 0 時改用最後一次有效值。"""
    x = soap(dev, "AVTransport", "GetPositionInfo", InstanceID=0)
    pos, total = (to_sec(_tag(x, k).split(".")[0]) or 0 for k in ("RelTime", "TrackDuration"))
    if total:
        _known[:] = [pos, total]
    return tuple(_known)


_last_cmd = [0.0]


def control(dev, action, **args):
    """送播放控制指令，先等電視離開 TRANSITIONING。
    ⚠ 切換期間這台電視對 Pause／Play／Seek 一律回成功卻直接丟掉（2026-12-13 實測），
    不等的話指令會無聲消失；等不到就報錯，不假裝成功。"""
    time.sleep(max(0, 0.6 - (time.time() - _last_cmd[0])))      # 指令剛送出時狀態還沒變，先讓它反應
    end = time.time() + 7
    while transport(dev) == "TRANSITIONING":
        if time.time() > end:
            raise SoapError("電視卡在載入中，不接受操作；若一直這樣請停止後重播")
        time.sleep(0.25)
    soap(dev, "AVTransport", action, InstanceID=0, **args)
    _last_cmd[0] = time.time()


def pause(dev):
    position(dev)                   # 先記住位置，暫停後就問不到了
    control(dev, "Pause")


def resume(dev):
    control(dev, "Play", Speed=1)


def seek(dev, delta=None, target=None):
    pos, total = position(dev)
    if target is None:
        if time.time() - _last_seek[0] < 3:
            pos = _last_seek[1]
        elif not total:
            raise SoapError("電視暫停時不回報位置，請先繼續播放，或用 tv seek 指定時間")
        target = pos + delta
    target = max(0, target)
    if total:
        target = min(target, max(0, total - 5))     # 留 5 秒，免得跳過頭直接結束
    control(dev, "Seek", Unit="REL_TIME",
            Target="%02d:%02d:%02d" % (target // 3600, target % 3600 // 60, target % 60))
    _last_seek[:] = [time.time(), target]
    _known[0] = target
    return f"{hms(target)} / {hms(total)}" if total else hms(target)


class Keys:
    """播放中讀鍵盤；不是在前景終端機（背景執行、被導向）時自動停用，只負責等待。"""

    def __enter__(self):
        self.fd = self.old = None
        try:
            fd = sys.stdin.fileno()
            if os.isatty(fd) and os.tcgetpgrp(fd) == os.getpgrp():
                self.old = termios.tcgetattr(fd)
                tty.setcbreak(fd)               # cbreak 保留 Ctrl-C
                self.fd = fd
                print(f"  按鍵：→／← 快轉倒轉 {STEP} 秒，↑／↓ {BIG_STEP // 60} 分鐘，空白鍵 暫停／繼續")
        except (OSError, ValueError, termios.error):
            pass
        return self

    def __exit__(self, *a):
        if self.fd is not None:
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old)

    def wait(self, dev, sec):
        if self.fd is None:
            return time.sleep(sec)
        if not select.select([self.fd], [], [], sec)[0]:
            return
        time.sleep(0.25)                        # 連按合併成一次跳轉
        data = os.read(self.fd, 1024).decode("utf-8", "ignore")
        if not data:                            # 終端機關閉，別再讀，免得空轉
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old)
            self.fd = None
            return
        delta = sum({"C": STEP, "D": -STEP, "A": BIG_STEP, "B": -BIG_STEP}[k]
                    for k in re.findall(r"\x1b[\[O]([ABCD])", data))
        try:
            if delta:
                print(f"  {'⏩' if delta > 0 else '⏪'} {seek(dev, delta)}")
            if data.count(" ") % 2:
                if transport(dev) == "PLAYING":
                    pause(dev)
                    print("  ⏸ 暫停")
                else:
                    resume(dev)
                    print("  ▶ 繼續")
        except Exception as e:
            print(f"  ⚠ 操作失敗：{e}")


def keep_awake():
    """供檔期間不讓 Mac 閒置睡眠；-w 綁本程序，結束即自動解除（闔上螢幕仍會睡）。"""
    try:
        subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
    except OSError:
        print("⚠ 無法啟動 caffeinate，播放期間請別讓 Mac 睡眠")


def find_media(words):
    """push 的檔案：含 / 當路徑；只有檔名就到 KEEP_DEFAULT 找，找不到才看目前資料夾。
    檔名有空格而沒加引號時 shell 會拆成多段，這裡接回來。"""
    name = " ".join(words)
    if "/" in name:
        return os.path.expanduser(name)
    folder = os.path.expanduser(KEEP_DEFAULT)
    for d in (folder, os.getcwd()):
        for n in (name, name + ".mp4"):
            if os.path.isfile(os.path.join(d, n)):
                return os.path.join(d, n)
    msg = f"✗ {KEEP_DEFAULT} 裡找不到：{name}"
    try:
        files = sorted(f for f in os.listdir(folder)
                       if (mimetypes.guess_type(f)[0] or "").startswith(("video/", "audio/", "image/")))
        msg += "\n  裡面有：" + "".join(f"\n    {f}" for f in files) if files else "（資料夾裡沒有影片）"
    except OSError as e:
        msg += f"（{e.strerror}）"
    sys.exit(msg)


def cmd_push(dev, path, title=None, keep=False):
    if not os.path.isfile(path):
        sys.exit(f"✗ 找不到檔案：{path}")
    mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
    if not mime.startswith(("image/", "video/", "audio/")):
        sys.exit(f"✗ 不支援的檔案類型：{mime}")
    is_image = mime.startswith("image/")
    if not is_image or keep:
        keep_awake()                    # 圖片抓完就收工，不需要
    srv = MediaServer(path, mime, dev["host"], local_ip_toward(dev["host"]))
    upnp_class, _, features = dlna_profile(mime)
    title = title or os.path.basename(path)
    didl = ('<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" '
            'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/">'
            f'<item id="1" parentID="0" restricted="1"><dc:title>{escape(title)}</dc:title>'
            f'<upnp:class>{upnp_class}</upnp:class>'
            f'<res protocolInfo="http-get:*:{mime}:{features}" size="{srv.size}">'
            f'{escape(srv.url)}</res></item></DIDL-Lite>')
    remote = None
    print(f"→ {dev['name']}（{dev['host']}）：{title}  [{mime}, {srv.size:,} bytes]")
    try:
        set_uri(dev, srv.url, didl)
        soap(dev, "AVTransport", "Play", InstanceID=0, Speed=1)

        # 判準：電視自己來抓檔。SOAP 200 只代表指令被收下。
        deadline = time.time() + FETCH_TIMEOUT
        while time.time() < deadline and srv.tv_hits == 0:
            time.sleep(0.3)
        if srv.tv_hits == 0:
            print(f"✗ 電視接受了指令，但 {FETCH_TIMEOUT} 秒內沒有來抓檔案"
                  f"（狀態 {transport(dev)}）。可能格式不支援，或 Mac 防火牆擋住連入。")
            return 1

        if is_image and not keep:
            srv.full_sent.wait(FETCH_TIMEOUT)
            time.sleep(1)
            state = transport(dev)
            ok = srv.full_sent.is_set()
            print(f"{'✓' if ok else '⚠'} 電視已抓取 {srv.tv_bytes:,}/{srv.size:,} bytes，狀態 {state}")
            return 0 if ok else 1

        print("✓ 電視已開始抓取。持續供檔中，播完或按 Ctrl-C 結束（Ctrl-C 會一併停止電視播放）")
        seen_playing = False
        remote = Remote(dev, title, local_ip_toward(dev["host"]))
        with Keys() as keys:
            while True:
                keys.wait(dev, POLL_SEC)
                try:
                    state, uri = transport(dev), current_uri(dev)
                except Exception as e:
                    print(f"⚠ 讀不到電視狀態：{e}（繼續供檔）")
                    continue
                if uri and uri != srv.url:
                    print("■ 電視已改播其他內容，結束供檔")
                    return 0
                if state in ("PLAYING", "PAUSED_PLAYBACK"):
                    seen_playing = True
                    try:
                        position(dev)           # 持續記住位置，用別的方式暫停時才有得用
                    except Exception:
                        pass
                elif seen_playing and state in ("STOPPED", "NO_MEDIA_PRESENT"):
                    print(f"■ 播放結束（{state}），共送出 {srv.tv_bytes:,} bytes")
                    return 0
    except KeyboardInterrupt:
        try:
            soap(dev, "AVTransport", "Stop", InstanceID=0)
        except Exception:
            pass
        print("\n■ 已中止並停止電視播放")
        return 130
    except SoapError as e:
        print(f"✗ {e}")
        return 1
    finally:
        if remote:
            remote.close()
        srv.close()
        if not is_image:
            srv.fetch_report(title)


def yt_url(arg):
    """取得影片網址：參數優先，沒給就讀剪貼簿。只收單一個 http(s) 網址。"""
    url = (arg or subprocess.run(["pbpaste"], capture_output=True, text=True).stdout).strip()
    u = urllib.parse.urlparse(url) if not re.search(r"\s", url) else None
    if not u or u.scheme not in ("http", "https") or not u.hostname:
        sys.exit("✗ " + ("這不是網址" if arg else "剪貼簿裡不是網址，請先複製影片網址，或寫成 tv \"網址\""))
    if not arg:
        print(f"  剪貼簿網址來自 {u.hostname}")
    return url


def is_fragmented(path):
    """分段式 MP4（fMP4，頂層有 moof）？串流網站抓下來的常是這種。"""
    if not path.lower().endswith((".mp4", ".m4v", ".mov")):
        return False
    with open(path, "rb") as f:
        while True:
            h = f.read(8)
            if len(h) < 8:
                return False
            size, kind, head = int.from_bytes(h[:4], "big"), h[4:], 8
            if kind == b"moof":
                return True
            if size == 1:
                size, head = int.from_bytes(f.read(8), "big"), 16
            if size < head:                     # 0＝直到檔尾；其餘是壞檔
                return False
            f.seek(size - head, 1)


def defrag(src, tmp):
    """⚠ 這台電視播 fMP4 正常，但只要跳轉一次就永久卡在 TRANSITIONING、之後只收 Stop
    （2026-12-13 以同一內容的兩種封裝對照實測）。重新封裝成一般 MP4 即可，不重新編碼、畫質不變。"""
    if not is_fragmented(src):
        return src
    print("⚙ 整理檔案結構，讓電視能快轉（不重新編碼）…", flush=True)
    dst = os.path.join(tmp, "defrag.mp4")
    rc = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", src, "-map", "0:v:0?", "-map", "0:a:0?",
                         "-c", "copy", "-movflags", "+faststart", dst]).returncode
    if rc != 0 or is_fragmented(dst):
        print("⚠ 整理失敗，改用原檔播放：可以看，但不要快轉，否則遙控會失靈")
        return src
    return dst


def tv_ready(src, tmp):
    """確保是電視解得了的 MP4（8-bit H.264＋AAC/MP3）；已符合就原檔返回，否則轉檔。失敗回 None。"""
    def probe(kind):
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", kind + ":0", "-show_entries",
                              "stream=codec_name,pix_fmt", "-of", "json", src],
                             capture_output=True, text=True).stdout
        return ((json.loads(out or "{}").get("streams") or [None])[0])
    v, au = probe("v"), probe("a")
    if not v:
        print("✗ 下載到的檔案裡沒有影像")
        return None
    v_ok = v.get("codec_name") == "h264" and v.get("pix_fmt") in ("yuv420p", "yuvj420p")
    a_ok = au is None or au.get("codec_name") in ("aac", "mp3")
    if v_ok and a_ok and src.endswith(".mp4"):
        return defrag(src, tmp)
    print(f"⚙ 轉成電視相容格式（原為 {v.get('codec_name')}＋{au.get('codec_name') if au else '無聲'}），長片會花一些時間…",
          flush=True)
    dst = os.path.join(tmp, "tv_ready.mp4")
    # 硬體編碼；偶數寬高是 H.264 yuv420p 的要求
    vopt = ["-c:v", "copy"] if v_ok else [
        "-vf", "scale=-2:'min(1080,trunc(ih/2)*2)'", "-c:v", "h264_videotoolbox", "-b:v", "8M", "-pix_fmt", "yuv420p"]
    aopt = ["-c:a", "copy"] if a_ok else ["-c:a", "aac", "-b:a", "192k", "-ac", "2"]
    rc = subprocess.run(["ffmpeg", "-v", "error", "-stats", "-nostdin", "-y", "-i", src, "-map", "0:v:0",
                         "-map", "0:a:0?", *vopt, *aopt, "-movflags", "+faststart", dst]).returncode
    print()
    if rc != 0:
        print("✗ 轉檔失敗（原因見上方 ffmpeg 訊息）")
        return None
    return dst


def keep_dir(path):
    """下載前就確認資料夾能寫，免得下載完才發現存不進去。不存在就建立。"""
    d = os.path.abspath(os.path.expanduser(path))
    try:
        os.makedirs(d, exist_ok=True)
        with tempfile.TemporaryFile(dir=d):
            pass
    except OSError as e:
        sys.exit(f"✗ 無法存到 {d}：{e.strerror}")
    return d


def save_to(src, folder, title):
    """以片名存進 folder，同名不覆蓋、加 (2)(3)…。"""
    name = re.sub(r'[/:\\\x00-\x1f]+', " ", title).strip(" .") or "影片"
    # 檔名上限 255 位元組，中文一字 3 位元組
    name = name.encode("utf-8")[:200].decode("utf-8", "ignore").strip()
    ext, n = os.path.splitext(src)[1], 1
    dst = os.path.join(folder, name + ext)
    while os.path.exists(dst):
        n += 1
        dst = os.path.join(folder, f"{name} ({n}){ext}")
    shutil.move(src, dst)
    return dst


def cmd_yt(dev, url, volume=None, keep=None):
    exe = shutil.which("yt-dlp") or "/opt/homebrew/bin/yt-dlp"
    if not os.path.exists(exe):
        sys.exit("✗ 找不到 yt-dlp，請先執行 brew install yt-dlp")
    # 暫存檔隨 with 區塊清掉：播完、Ctrl-C、失敗都一樣
    with tempfile.TemporaryDirectory(prefix="tv_cast_") as tmp:
        print("↓ 下載中…（Ctrl-C 取消）", flush=True)
        cmd = [exe, "--no-playlist", "--playlist-items", "1", "--no-write-playlist-metafiles",
               "--match-filter", "!is_live",       # 直播沒有結尾，會一直下載不停
               "--no-warnings", "--quiet", "--progress",
               "-f", YT_FORMAT, "--merge-output-format", "mp4",
               "--postprocessor-args", "Merger:-movflags +faststart",
               "--write-info-json", "-o", os.path.join(tmp, "video.%(ext)s"), "--", url]
        try:
            for i in range(YT_TRIES):
                r = subprocess.run(cmd, stderr=subprocess.PIPE, text=True)
                rc = r.returncode
                if r.stderr.strip():
                    print("\n" + r.stderr.strip())
                # YouTube 會偶發 403（2026-12-13 實測同一支重跑就好）；重跑會重新取得下載網址。
                # 影片不存在、私人影片這類錯誤重試也沒用，直接放棄。
                if rc == 0 or not re.search(r"HTTP Error (403|429|5\d\d)", r.stderr) or i == YT_TRIES - 1:
                    break
                print(f"↻ 下載中斷，重試第 {i + 1} 次…", flush=True)
                time.sleep(3)
        except KeyboardInterrupt:
            print("\n■ 已取消下載")
            return 130
        files = [f for f in os.listdir(tmp) if not f.endswith((".json", ".part", ".ytdl"))]
        if rc != 0 or not files:
            print("✗ 下載失敗：網站不支援、需要登入、有版權保護或是直播，詳見上方 yt-dlp 訊息"
                  "（平常能用卻突然失敗，先試 brew upgrade yt-dlp）")
            return 1
        try:
            path = tv_ready(os.path.join(tmp, files[0]), tmp)
        except KeyboardInterrupt:
            print("\n■ 已取消轉檔")
            return 130
        if not path:
            return 1
        try:
            with open(os.path.join(tmp, "video.info.json"), encoding="utf-8") as f:
                title = json.load(f).get("title") or "影片"
        except (OSError, ValueError):
            title = "影片"
        if keep:                        # 播放前就存好，中途停止也不會丟
            try:
                path = save_to(path, keep, title)
                print(f"💾 已存到 {path}")
            except OSError as e:
                print(f"⚠ 存檔失敗（{e.strerror}），這次照常播放但不會保留")
        if volume is not None:
            set_volume(dev, volume)
        return cmd_push(dev, path, title)


def set_volume(dev, level):
    if not 0 <= level <= 100:
        sys.exit("✗ 音量需介於 0~100")
    soap(dev, "RenderingControl", "SetVolume", InstanceID=0, Channel="Master", DesiredVolume=level)
    # 這台 BenQ 對 SetVolume 回成功，GetVolume 卻永遠是 0（2026-12-13 實測，播放中也一樣），
    # 回成功不代表生效，所以讀回來比對，不一致就講明。
    now = get_volume(dev)
    if now != level:
        print(f"⚠ 已要求音量 {level}，但電視讀回 {now}：可能沒生效，也可能是讀數不準，請以實際聲音為準或改用遙控器")


def cmd_status(dev):
    x = soap(dev, "AVTransport", "GetTransportInfo", InstanceID=0)
    print(f"裝置  {dev['name']}（{dev['host']}）[{dev['maker'] or '製造商未提供'} {dev['model']}]")
    print(f"狀態  {_tag(x, 'CurrentTransportState')} / {_tag(x, 'CurrentTransportStatus')}")
    print(f"網址  {current_uri(dev) or '（無）'}")
    if "RenderingControl" in dev["services"]:
        mute = _tag(soap(dev, "RenderingControl", "GetMute", InstanceID=0, Channel="Master"),
                    "CurrentMute")
        print(f"音量  {get_volume(dev)}{'（靜音）' if mute == '1' else ''}")


def main():
    ap = argparse.ArgumentParser(description="以 DLNA 控制區網智慧電視")
    ap.add_argument("--host", help="電視 IP（預設讀 TV_HOST，否則 SSDP 自動搜尋）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("discover")
    sub.add_parser("status")
    p = sub.add_parser("push")
    p.add_argument("file", nargs="+", help=f"檔名（到 {KEEP_DEFAULT} 找）或含 / 的路徑")
    p.add_argument("--title")
    p.add_argument("--keep", action="store_true", help="圖片也持續供檔（給會重抓的電視）")
    y = sub.add_parser("yt", help="下載網址的影片並推到電視（不限 YouTube）")
    y.add_argument("url", nargs="?", help="不給就讀剪貼簿")
    g = y.add_mutually_exclusive_group()
    g.add_argument("--keep", metavar="資料夾", nargs="?", const=KEEP_DEFAULT, default=KEEP_DEFAULT,
                   help=f"影片存到這個資料夾（不存在會建立）；不給就存 {KEEP_DEFAULT}")
    g.add_argument("--no-keep", dest="keep", action="store_const", const=None, help="不保留，播完刪除")
    y.add_argument("--volume", type=int, help="播放前設定音量 0~100；不給就不動")
    for c in ("play", "pause", "stop"):
        sub.add_parser(c)
    for c, h in (("ff", "快轉"), ("rw", "倒轉")):
        sub.add_parser(c, help=f"{h} N 秒（預設 {STEP}）").add_argument("sec", nargs="?", type=int, default=STEP)
    sub.add_parser("seek", help="跳到指定時間，如 1:05:30").add_argument("time")
    sub.add_parser("remote", help="顯示手機遙控網頁的網址與 QR 碼")
    v = sub.add_parser("volume")
    v.add_argument("level", nargs="?", type=int)
    m = sub.add_parser("mute")
    m.add_argument("state", choices=["on", "off"])
    # 簡寫（~/.local/bin/tv）：tv＝播剪貼簿的網址；tv "網址"＝播該網址；其餘子指令照舊
    argv = sys.argv[1:]
    if not argv or re.match(r"https?://|--(keep|no-keep|volume)\b", argv[0]):
        argv.insert(0, "yt")
    a = ap.parse_args(argv)

    if a.cmd == "discover":
        sys.exit(0 if discover(verbose=True) else 1)
    if a.cmd == "push":
        a.file = find_media(a.file)
    if a.cmd == "remote":
        return cmd_remote()
    if a.cmd == "yt":
        # tv --keep "網址"：資料夾可省略，argparse 會把網址當成資料夾，這裡換回來
        if a.keep and re.match(r"https?://", a.keep):
            if a.url:
                sys.exit("✗ --keep 後面要接資料夾，不是網址")
            a.url, a.keep = a.keep, KEEP_DEFAULT
        a.url = yt_url(a.url)
        if a.volume is not None and not 0 <= a.volume <= 100:
            sys.exit("✗ 音量需介於 0~100")
        if a.keep is not None:
            a.keep = keep_dir(a.keep)
    dev = find_tv(a.host)
    try:
        if a.cmd == "status":
            cmd_status(dev)
        elif a.cmd == "push":
            title = a.title or os.path.basename(a.file)
            with tempfile.TemporaryDirectory(prefix="tv_cast_") as tmp:     # 原檔不動，整理過的放暫存
                rc = cmd_push(dev, defrag(a.file, tmp) if os.path.isfile(a.file) else a.file, title, a.keep)
            sys.exit(rc)
        elif a.cmd == "yt":
            sys.exit(cmd_yt(dev, a.url, a.volume, a.keep))
        elif a.cmd == "play":
            resume(dev)
        elif a.cmd in ("ff", "rw", "seek"):
            if a.cmd == "seek" and to_sec(a.time) is None:
                sys.exit("✗ 時間格式：1:05:30、5:30 或秒數")
            if transport(dev) not in ("PLAYING", "PAUSED_PLAYBACK"):
                sys.exit("✗ 電視目前沒有在播放")
            kw = {"target": to_sec(a.time)} if a.cmd == "seek" else {"delta": a.sec if a.cmd == "ff" else -a.sec}
            print(f"✓ 跳到 {seek(dev, **kw)}")
        elif a.cmd == "pause":
            pause(dev)
        elif a.cmd == "stop":
            soap(dev, "AVTransport", "Stop", InstanceID=0)
        elif a.cmd == "volume":
            if a.level is not None:
                set_volume(dev, a.level)
            print(f"音量 {get_volume(dev)}")
            return
        elif a.cmd == "mute":
            soap(dev, "RenderingControl", "SetMute", InstanceID=0, Channel="Master",
                 DesiredMute=1 if a.state == "on" else 0)
        if a.cmd in ("play", "pause", "stop", "mute"):
            time.sleep(1)
            print(f"✓ {a.cmd}，目前狀態 {transport(dev)}")
    except SoapError as e:
        sys.exit(f"✗ {e}")


if __name__ == "__main__":
    main()
