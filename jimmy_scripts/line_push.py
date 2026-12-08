#!/usr/bin/env python3
"""
line_push.py — 共用 LINE 推播(Messaging API push,推給自己)

CLI:
  line_push.py "訊息"            推一則文字
  echo "訊息" | line_push.py -   從 stdin 讀(多行訊息、程式輸出)
  line_push.py --dry-run "訊息"  只印出會送的內容,不送
  line_push.py --check           檢查金鑰(查 bot 資訊),不送訊息
  line_push.py --quota           本月已用／上限則數,不送訊息

Python:
  from line_push import push
  push("訊息")                    失敗一律拋 LinePushError(不會默默吞掉)

金鑰(找到第一個就用):
  1. 環境變數 LINE_TOKEN + LINE_USER_ID(GitHub Actions 與雲端排程用這個)
  2. 本檔同目錄的 line_secrets.json        {"LINE_TOKEN": "...", "LINE_USER_ID": "..."}
  3. ~/Library/Application Support/router-traffic/line_secrets.json
     (launchd 讀不到 ~/Downloads,裝在那裡的排程靠這份)
  主檔在 jimmy_scripts/(不進版控),備份在私人 dotfiles;取得方式見 CLAUDE.md「家用網路流量統計」。

⚠ --check 只驗 token(查 bot 資訊),**驗不到 User ID 與推播權限**——要確定推得出去只能真的推一則。
⚠ 文字上限 5000 字,超過會截斷並在結尾標註;一次呼叫最多 5 則訊息。
⚠ 免費方案每月則數有上限,超過時 LINE 回 429,用 --quota 查。
"""
import json
import os
import sys
import urllib.error
import urllib.request

API = "https://api.line.me/v2/bot"
MAX_TEXT = 5000
HERE = os.path.dirname(os.path.abspath(__file__))
SECRET_PATHS = [
    os.path.join(HERE, "line_secrets.json"),
    os.path.expanduser("~/Library/Application Support/router-traffic/line_secrets.json"),
]


class LinePushError(RuntimeError):
    pass


def creds():
    """回傳 (token, user_id, 來源說明);找不到拋 LinePushError。"""
    tok, uid = os.environ.get("LINE_TOKEN", ""), os.environ.get("LINE_USER_ID", "")
    if tok and uid:
        return tok, uid, "環境變數"
    for p in SECRET_PATHS:
        if os.path.exists(p):
            try:
                with open(p, encoding="utf-8") as f:
                    d = json.load(f)
            except ValueError as e:  # 格式壞了要大聲,不跳去下一份
                raise LinePushError("%s 不是合法 JSON: %s" % (p, e))
            tok, uid = d.get("LINE_TOKEN", ""), d.get("LINE_USER_ID", "")
            if tok and uid:
                return tok, uid, p
    raise LinePushError("找不到 LINE 金鑰(環境變數 LINE_TOKEN/LINE_USER_ID 或 %s)" % " / ".join(SECRET_PATHS))


def _call(method, path, token, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method, headers={
        "Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read().decode("utf-8", "replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:  # 帶出 LINE 的錯誤說明,但絕不印 token
        detail = e.read().decode("utf-8", "replace")[:300]
        hint = {401: "token 無效或已被 Reissue", 403: "沒有權限", 429: "超過本月則數上限或打太快",
                400: "內容格式或 User ID 有誤"}.get(e.code, "")
        raise LinePushError("LINE HTTP %d %s: %s" % (e.code, hint, detail))
    except urllib.error.URLError as e:
        raise LinePushError("連不上 LINE API: %s" % e.reason)


def _clip(text):
    text = str(text)
    if len(text) <= MAX_TEXT:
        return text
    tail = "\n…(超過 %d 字已截斷)" % MAX_TEXT
    return text[:MAX_TEXT - len(tail)] + tail


def push(*texts):
    """推 1~5 則文字給自己。失敗拋 LinePushError。"""
    texts = [t for t in texts if str(t).strip()]
    if not texts:
        raise LinePushError("訊息是空的")
    if len(texts) > 5:
        raise LinePushError("一次最多 5 則,收到 %d 則" % len(texts))
    tok, uid, _ = creds()
    _call("POST", "/message/push", tok, {"to": uid, "messages": [
        {"type": "text", "text": _clip(t)} for t in texts]})


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    try:
        if argv[0] == "--check":
            tok, uid, src = creds()
            info = _call("GET", "/info", tok)
            print("✅ token 有效:bot「%s」;金鑰來源 %s;User ID 格式 %s" % (
                info.get("displayName", "?"), src,
                "OK" if uid.startswith("U") and len(uid) == 33 else "⚠ 異常(應為 U 開頭 33 字元)"))
            print("※ 這只驗到 token;要確定推得出去,請實際推一則。")
            return 0
        if argv[0] == "--quota":
            tok, _, _ = creds()
            q = _call("GET", "/message/quota", tok)
            used = _call("GET", "/message/quota/consumption", tok).get("totalUsage")
            limit = q.get("value") if q.get("type") == "limited" else "無上限"
            print("本月已推 %s 則 / 上限 %s" % (used, limit))
            return 0
        dry = argv[0] == "--dry-run"
        if dry:
            argv = argv[1:]
        text = sys.stdin.read() if argv == ["-"] else " ".join(argv)
        if dry:
            print("[dry-run] 不送出,內容(%d 字):\n%s" % (len(_clip(text)), _clip(text)))
            return 0
        push(text)
        print("✅ 已推送(%d 字)" % len(_clip(text)))
        return 0
    except LinePushError as e:
        print("✗ %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
