#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
chess_vision_test.py — 象棋麻將 AI 玩家「第 0 步」：棋子影像辨識測試

目的：用「真正那副象棋」實拍，量測 Claude 影像辨識的準確率，決定 AI 玩家可不可行。
手機拍照 → 本機伺服器 → Claude 辨識 → 人工標註正確答案 → 累積準確率統計。

啟動：
  python3 chess_vision_test.py                 # 自動選後端（有 API 金鑰走 API，否則走 claude CLI）
  python3 chess_vision_test.py --backend mock  # 不呼叫 Claude，只測頁面流程（不計入統計）
  python3 chess_vision_test.py --model claude-sonnet-5-5 --effort low   # 換模型／思考深度做對照

手機與 Mac 連同一個網路後，開啟終端機印出的網址（含 ?k= 存取碼）。
拍照用 <input capture>，純 HTTP 即可，不需要 HTTPS 憑證。

產出（私人照片，不進版控）：jimmy_scripts/.chess_vision_cache/
  imgs/<id>.jpg    原始照片
  results.jsonl    每次辨識結果（含後端、模型、耗時、原始回應）
  labels.jsonl     人工標註的正確答案（同一 id 以最後一筆為準）

⚠ 統計只採計「有人工標註」且「非 mock」的照片——mock 的結果混進來會讓準確率失真且不報錯。
"""
import argparse, base64, datetime, json, os, re, secrets, socket, subprocess, sys, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

HERE = Path(__file__).resolve().parent
CACHE = HERE / ".chess_vision_cache"
IMG_DIR = CACHE / "imgs"
RESULTS = CACHE / "results.jsonl"
LABELS = CACHE / "labels.jsonl"
PAGE = HERE.parent / "docs" / "chess_vision_test.html"

DEFAULT_MODEL = "claude-opus-5-5"

# ── 棋子正規化 ───────────────────────────────────────────────────────────────
# 先把各種寫法（繁簡、俥傌砲等異體）歸到「角色」，再依顏色給標準字。
# 與 chess_mahjong 遊戲本體同口徑：紅＝帥仕相車馬炮兵、黑＝將士象車馬包卒。
ROLE_OF = {}
for role, chars in {
    "king": "帥帅將将", "advisor": "仕士", "elephant": "相象",
    "chariot": "車车俥伡", "horse": "馬马傌㐷", "cannon": "炮砲包", "pawn": "兵卒",
}.items():
    for ch in chars:
        ROLE_OF[ch] = role
CANON = {
    "red":   {"king": "帥", "advisor": "仕", "elephant": "相", "chariot": "車", "horse": "馬", "cannon": "炮", "pawn": "兵"},
    "black": {"king": "將", "advisor": "士", "elephant": "象", "chariot": "車", "horse": "馬", "cannon": "包", "pawn": "卒"},
}


def canon(color, ch):
    """回傳 (color, 標準字)；無法辨認回 None。"""
    color = {"紅": "red", "黑": "black"}.get(color, color)
    if color not in CANON or ch not in ROLE_OF:
        return None
    return color, CANON[color][ROLE_OF[ch]]


def key(p):
    return f"{p['color']}:{p['type']}"


# ── 提示詞 ───────────────────────────────────────────────────────────────────
PROMPT = """這是一張實拍照片，桌上有若干顆中國象棋的棋子（圓形、上面刻一個字）。
請由左到右辨識每一顆「正面朝上」的棋子。

規則：
- 顏色看字的墨色：紅字＝red，黑字（或深綠、深藍）＝black。
- 字照棋子上實際刻的寫（例如 帥 將 仕 士 相 象 車 俥 馬 傌 炮 砲 包 兵 卒）。
- 背面朝上、看不到字的棋子不要列入，只計數到 face_down。
- 棋子可能斜放、旋轉或被手遮住一部分；看不清楚時仍給出最可能的答案，並把 confidence 降低。
- 只輸出一個 JSON 物件，不要任何其他文字、不要 markdown code fence：
{"pieces":[{"color":"red","char":"帥","confidence":0.95}],"face_down":0,"note":"看不清楚的地方簡短說明，沒有就空字串"}
"""


def parse_reply(text):
    """從模型回覆取出 JSON，正規化成 pieces 清單。"""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("回覆裡找不到 JSON")
    data = json.loads(m.group(0))
    pieces, unknown = [], []
    for raw in data.get("pieces", []):
        c = canon(raw.get("color"), (raw.get("char") or "").strip()[:1])
        if c is None:
            unknown.append(raw)
            continue
        pieces.append({"color": c[0], "type": c[1], "raw_char": raw.get("char"),
                       "confidence": raw.get("confidence")})
    return {"pieces": pieces, "unknown": unknown,
            "face_down": data.get("face_down", 0), "note": data.get("note", "")}


# ── 後端 ─────────────────────────────────────────────────────────────────────
class BackendError(Exception):
    pass


def recognize_api(img_path, model, effort):
    import anthropic  # 只有走 API 後端才需要
    client = anthropic.Anthropic()
    data = base64.standard_b64encode(img_path.read_bytes()).decode()
    kwargs = {}
    if effort:
        # 舊版 SDK（Python 3.9 只能裝 0.x）不認得 output_config 參數，走 extra_body 送出
        kwargs["extra_body"] = {"output_config": {"effort": effort}}
    try:
        resp = client.messages.create(
            model=model, max_tokens=4000,
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}},
                {"type": "text", "text": PROMPT},
            ]}], **kwargs)
    except anthropic.AuthenticationError:
        raise BackendError("API 金鑰無效（ANTHROPIC_API_KEY）")
    except anthropic.RateLimitError:
        raise BackendError("API 限流，稍等再拍")
    except anthropic.APIStatusError as e:
        raise BackendError(f"API 錯誤 {e.status_code}：{e.message}")
    except anthropic.APIConnectionError:
        raise BackendError("連不上 Claude API（網路）")
    if resp.stop_reason == "refusal":
        raise BackendError("模型拒絕回應（refusal）")
    return "".join(b.text for b in resp.content if b.type == "text")


def find_claude_cli():
    from shutil import which
    import glob
    path = which("claude")
    if path:
        return path
    cands = sorted(glob.glob(os.path.expanduser(
        "~/Library/Application Support/Claude/claude-code/*/claude.app/Contents/MacOS/claude")))
    if cands:
        return cands[-1]
    raise BackendError("找不到 claude CLI")


def recognize_cli(img_path, model, effort):
    cli = find_claude_cli()
    prompt = f"讀取圖片檔 {img_path} 。\n\n{PROMPT}"
    cmd = [cli, "-p", prompt, "--allowedTools", "Read", "--output-format", "text", "--model", model]
    if effort:
        cmd += ["--effort", effort]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=180, cwd=str(IMG_DIR))
    except subprocess.TimeoutExpired:
        raise BackendError("claude CLI 超過 180 秒沒有回應")
    out = (res.stdout or "") + (res.stderr or "")
    if "OAuth session expired" in out or "Failed to authenticate" in out or "/login" in out:
        raise BackendError("claude CLI 登入已過期：請在終端機執行 claude，輸入 /login 重新登入")
    if res.returncode != 0:
        raise BackendError(f"claude CLI 失敗（exit {res.returncode}）：{out.strip()[-300:]}")
    return res.stdout


def recognize_mock(img_path, model, effort):
    time.sleep(1.2)
    return json.dumps({"pieces": [
        {"color": "red", "char": "帥", "confidence": 0.97},
        {"color": "black", "char": "馬", "confidence": 0.9},
        {"color": "red", "char": "砲", "confidence": 0.62},
    ], "face_down": 0, "note": "mock 假資料，非真實辨識"}, ensure_ascii=False)


def pick_backend(name):
    if name != "auto":
        return name
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            import anthropic  # noqa: F401
            return "api"
        except ImportError:
            print("⚠ 有 ANTHROPIC_API_KEY 但沒裝 anthropic 套件，改走 claude CLI（pip3 install anthropic）")
    return "cli"


BACKENDS = {"api": recognize_api, "cli": recognize_cli, "mock": recognize_mock}


# ── 紀錄與統計 ───────────────────────────────────────────────────────────────
def append_jsonl(path, obj):
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def read_jsonl(path):
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                print(f"⚠ {path.name} 有一行無法解析，略過")
    return rows


def compute_stats():
    results = {r["id"]: r for r in read_jsonl(RESULTS)}
    labels = {}
    for l in read_jsonl(LABELS):
        labels[l["id"]] = l  # 同一 id 以最後一筆為準

    photos = pieces_total = pieces_ok = photos_ok = count_mismatch = 0
    lat, confusion, by_tag, low_conf_wrong = [], {}, {}, 0
    skipped_mock = 0
    for pid, lab in labels.items():
        r = results.get(pid)
        if not r or not r.get("ok"):
            continue
        if r["backend"] == "mock":
            skipped_mock += 1
            continue
        pred, truth = r["pieces"], lab["truth"]
        photos += 1
        lat.append(r["ms"])
        if len(pred) != len(truth):
            count_mismatch += 1
        n_ok = 0
        for i, t in enumerate(truth):
            p = pred[i] if i < len(pred) else None
            pieces_total += 1
            if p and key(p) == key(t):
                n_ok += 1
            else:
                k = f"{key(t)} → {key(p) if p else '（漏看）'}"
                confusion[k] = confusion.get(k, 0) + 1
        for p in pred[len(truth):]:
            k = f"（多看） → {key(p)}"
            confusion[k] = confusion.get(k, 0) + 1
        pieces_ok += n_ok
        all_ok = n_ok == len(truth) and len(pred) == len(truth)
        photos_ok += all_ok
        for tk, tv in (lab.get("tags") or {}).items():
            b = by_tag.setdefault(f"{tk}={tv}", {"photos": 0, "ok": 0})
            b["photos"] += 1
            b["ok"] += all_ok

    lat.sort()
    return {
        "photos": photos, "photos_all_correct": photos_ok,
        "pieces": pieces_total, "pieces_correct": pieces_ok,
        "piece_acc": round(pieces_ok / pieces_total, 4) if pieces_total else None,
        "photo_acc": round(photos_ok / photos, 4) if photos else None,
        "count_mismatch": count_mismatch,
        "latency_ms": {"avg": round(sum(lat) / len(lat)) if lat else None,
                       "p50": lat[len(lat) // 2] if lat else None,
                       "max": lat[-1] if lat else None},
        "confusion": sorted(confusion.items(), key=lambda kv: -kv[1])[:15],
        "by_tag": by_tag,
        "unlabeled": len([i for i, r in results.items() if r.get("ok") and i not in labels and r["backend"] != "mock"]),
        "skipped_mock": skipped_mock,
    }


# ── HTTP ─────────────────────────────────────────────────────────────────────
class Handler(BaseHTTPRequestHandler):
    cfg = {}

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authed(self):
        return self.headers.get("X-Key") == self.cfg["key"]

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if not self._authed():
            return self._send(403, {"error": "存取碼錯誤，請用終端機印出的完整網址開啟"})
        if u.path == "/api/info":
            return self._send(200, {"backend": self.cfg["backend"], "model": self.cfg["model"],
                                    "effort": self.cfg["effort"] or "（模型預設）"})
        if u.path == "/api/stats":
            return self._send(200, compute_stats())
        if u.path.startswith("/img/"):
            name = Path(u.path).name
            f = IMG_DIR / name
            if re.fullmatch(r"[0-9a-f]{12}\.jpg", name) and f.exists():
                return self._send(200, f.read_bytes(), "image/jpeg")
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._authed():
            return self._send(403, {"error": "存取碼錯誤"})
        n = int(self.headers.get("Content-Length", 0))
        if n > 15 * 1024 * 1024:
            return self._send(413, {"error": "照片太大"})
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return self._send(400, {"error": "JSON 格式錯誤"})
        path = urlparse(self.path).path
        if path == "/api/recognize":
            return self.recognize(body)
        if path == "/api/label":
            return self.label(body)
        self._send(404, {"error": "not found"})

    def recognize(self, body):
        m = re.match(r"data:image/\w+;base64,(.*)", body.get("image", ""), re.S)
        if not m:
            return self._send(400, {"error": "沒有收到照片"})
        pid = uuid.uuid4().hex[:12]
        img = IMG_DIR / f"{pid}.jpg"
        img.write_bytes(base64.b64decode(m.group(1)))
        cfg = self.cfg
        rec = {"id": pid, "at": datetime.datetime.now().isoformat(timespec="seconds"),
               "backend": cfg["backend"], "model": cfg["model"], "effort": cfg["effort"],
               "tags": body.get("tags") or {}}
        t0 = time.time()
        try:
            raw = BACKENDS[cfg["backend"]](img, cfg["model"], cfg["effort"])
            rec["ms"] = int((time.time() - t0) * 1000)
            rec["raw"] = raw
            rec.update(parse_reply(raw))
            rec["ok"] = True
        except (BackendError, ValueError, json.JSONDecodeError) as e:
            rec["ms"] = int((time.time() - t0) * 1000)
            rec["ok"] = False
            rec["error"] = str(e)
        append_jsonl(RESULTS, rec)
        print(f"[{rec['at']}] {pid} {cfg['backend']} {rec['ms']}ms "
              + (" ".join(p["type"] for p in rec["pieces"]) if rec["ok"] else f"✗ {rec['error']}"))
        self._send(200, rec)

    def label(self, body):
        pid = body.get("id", "")
        if not re.fullmatch(r"[0-9a-f]{12}", pid):
            return self._send(400, {"error": "id 錯誤"})
        truth = []
        for t in body.get("truth", []):
            c = canon(t.get("color"), t.get("type", ""))
            if c is None:
                return self._send(400, {"error": f"無法辨認的棋子：{t}"})
            truth.append({"color": c[0], "type": c[1]})
        append_jsonl(LABELS, {"id": pid, "truth": truth, "tags": body.get("tags") or {},
                              "at": datetime.datetime.now().isoformat(timespec="seconds")})
        self._send(200, {"ok": True, "stats": compute_stats()})


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    ap = argparse.ArgumentParser(description="象棋棋子影像辨識測試（象棋麻將 AI 玩家第 0 步）")
    ap.add_argument("--port", type=int, default=8767)
    ap.add_argument("--backend", choices=["auto", "api", "cli", "mock"], default="auto")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"], default=None)
    ap.add_argument("--key", default=os.environ.get("CHESS_VISION_KEY"),
                    help="固定存取碼（預設每次啟動隨機產生）")
    ap.add_argument("--stats", action="store_true", help="只印統計後結束")
    args = ap.parse_args()

    IMG_DIR.mkdir(parents=True, exist_ok=True)
    if args.stats:
        print(json.dumps(compute_stats(), ensure_ascii=False, indent=2))
        return

    Handler.cfg = {"backend": pick_backend(args.backend), "model": args.model,
                   "effort": args.effort, "key": args.key or secrets.token_urlsafe(6)}
    srv = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    k = Handler.cfg["key"]
    print(f"後端：{Handler.cfg['backend']}　模型：{args.model}　effort：{args.effort or '模型預設'}")
    print(f"本機：http://localhost:{args.port}/?k={k}")
    print(f"手機：http://{lan_ip()}:{args.port}/?k={k}　（同一個 Wi-Fi／熱點）")
    print("Ctrl+C 結束")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
