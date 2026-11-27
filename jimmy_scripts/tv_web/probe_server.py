#!/usr/bin/env python3
"""probe_server.py — 供電視瀏覽器開啟 probe.html，並接收它回傳的偵測結果與按鍵

    python3 probe_server.py            # 預設 port 8800，電視開 http://<Mac IP>:8800
回報同時印在終端機並附加到 tv_web/probe_reports.jsonl（不進版控）。
"""
import http.server
import json
import os
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "probe_reports.jsonl")
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8800


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _record(self, path, raw):
        try:
            data = json.loads(raw)
        except Exception:
            data = {"raw": raw}
        rec = {"t": time.strftime("%H:%M:%S"), "ip": self.client_address[0], "path": path, "data": data}
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(json.dumps(rec, ensure_ascii=False), flush=True)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path in ("/report", "/key"):          # 圖片信標的退路
            q = urllib.parse.parse_qs(u.query).get("d", [""])[0]
            self._record(u.path, q)
            self.send_response(204)
            self.end_headers()
            return
        if u.path in ("/", "/probe.html"):
            body = open(os.path.join(HERE, "probe.html"), "rb").read()
            print(f'{time.strftime("%H:%M:%S")} GET {u.path} from {self.client_address[0]}  '
                  f'UA={self.headers.get("User-Agent")}', flush=True)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        self._record(self.path, self.rfile.read(n).decode("utf-8", "ignore"))
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()


if __name__ == "__main__":
    print(f"listening on 0.0.0.0:{PORT}", flush=True)
    http.server.ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
