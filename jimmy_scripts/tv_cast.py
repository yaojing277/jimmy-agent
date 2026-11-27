#!/usr/bin/env python3
"""tv_cast.py — 以 DLNA／UPnP 控制區網內的智慧電視（BenQ Smart TV 實測可用）

用法：
    python3 tv_cast.py discover              # SSDP 搜尋區網內的 DLNA 播放端
    python3 tv_cast.py status                # 播放狀態、目前網址、音量
    python3 tv_cast.py push 照片.jpg          # 推圖片：電視抓完就收工
    python3 tv_cast.py push 影片.mp4          # 推影片／音樂：持續供檔到播完或 Ctrl-C
    python3 tv_cast.py play | pause | stop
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
import mimetypes
import os
import re
import secrets
import socket
import sys
import threading
import time
import urllib.parse
import urllib.request
from xml.sax.saxutils import escape

SSDP_ADDR = ("239.255.255.250", 1900)
RENDERER_ST = "urn:schemas-upnp-org:device:MediaRenderer:1"
FETCH_TIMEOUT = 20          # 推送後等電視來抓檔的秒數
POLL_SEC = 2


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
    devs = discover()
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


def cmd_push(dev, path, title=None, keep=False):
    if not os.path.isfile(path):
        sys.exit(f"✗ 找不到檔案：{path}")
    mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
    if not mime.startswith(("image/", "video/", "audio/")):
        sys.exit(f"✗ 不支援的檔案類型：{mime}")
    is_image = mime.startswith("image/")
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
        while True:
            time.sleep(POLL_SEC)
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
        srv.close()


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
    p.add_argument("file")
    p.add_argument("--title")
    p.add_argument("--keep", action="store_true", help="圖片也持續供檔（給會重抓的電視）")
    for c in ("play", "pause", "stop"):
        sub.add_parser(c)
    v = sub.add_parser("volume")
    v.add_argument("level", nargs="?", type=int)
    m = sub.add_parser("mute")
    m.add_argument("state", choices=["on", "off"])
    a = ap.parse_args()

    if a.cmd == "discover":
        sys.exit(0 if discover(verbose=True) else 1)
    dev = find_tv(a.host)
    try:
        if a.cmd == "status":
            cmd_status(dev)
        elif a.cmd == "push":
            sys.exit(cmd_push(dev, a.file, a.title, a.keep))
        elif a.cmd == "play":
            soap(dev, "AVTransport", "Play", InstanceID=0, Speed=1)
        elif a.cmd == "pause":
            soap(dev, "AVTransport", "Pause", InstanceID=0)
        elif a.cmd == "stop":
            soap(dev, "AVTransport", "Stop", InstanceID=0)
        elif a.cmd == "volume":
            if a.level is not None:
                if not 0 <= a.level <= 100:
                    sys.exit("✗ 音量需介於 0~100")
                soap(dev, "RenderingControl", "SetVolume", InstanceID=0,
                     Channel="Master", DesiredVolume=a.level)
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
