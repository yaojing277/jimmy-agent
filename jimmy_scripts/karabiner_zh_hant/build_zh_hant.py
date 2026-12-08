#!/usr/bin/env python3
"""Karabiner-Elements 繁體中文（zh-Hant）翻譯初稿產生器。

流程：
  1. 下載官方翻譯來源檔（src/apps/localization，釘在指定 commit）
  2. 以既有 zh-Hans 為底稿，OpenCC s2twp 轉成繁體＋台灣用語
  3. 套用 TERM_FIXES（macOS 繁中官方用語、OpenCC 誤轉修正）
  4. 驗證：佔位符 {name}、英文識別字、換行數都必須與 zh-Hans 一致
  5. 寫回 22 個 JSON（加上 "zh-Hant" 欄位），依官方 localizations.py 的規則驗證、格式化並編譯
     （規則在本檔重寫一份，不執行下載來的程式碼）
  6. 產生 review.md：需人工確認的條目

用法（需要 opencc：pip install opencc）：
  python3 build_zh_hant.py                 # 下載＋轉換＋驗證＋編譯
  python3 build_zh_hant.py --commit <sha>  # 改用其他 commit
輸出：
  upstream/              官方來源檔（已加 zh-Hant，可直接拿去送 PR）
  build/localizations.json  編譯後的翻譯檔（本機安裝用）
  review.md              校對清單
"""
import argparse
import json
import pathlib
import re
import sys
import urllib.request

import opencc

HERE = pathlib.Path(__file__).resolve().parent
REPO = "pqrs-org/Karabiner-Elements"
DEFAULT_COMMIT = "e46de9369a9b975767913d37c86e5988c1140a1e"  # 2026-12-09 的 main
LOC = "src/apps/localization"
FILES = [
    "Resources/event_viewer.json",
    "Resources/menu_bar_extra.json",
    "Resources/multitouch_extension.json",
    "Resources/shared.json",
    *[f"Resources/settings/{n}.json" for n in (
        "changed_settings complex_modifications debug devices expert function_keys "
        "general key_picker log misc profiles setup sidebar system_extensions ui "
        "uninstall update virtual_keyboard").split()],
    "Makefile",
    "README.md",
]

# (舊, 新)：依序套用。先處理長詞，避免被短詞規則拆壞。
TERM_FIXES = [
    # 標點：台灣用「」
    ("“", "「"), ("”", "」"), ("‘", "『"), ("’", "』"),
    # macOS 繁中「系統設定」裡的官方名稱
    ("隱私與安全", "隱私權與安全性"),
    ("登入項與擴充套件", "登入項目與延伸功能"),
    ("完全磁碟訪問許可權", "完整磁碟取用權限"),
    ("驅動程式擴充套件", "驅動程式延伸功能"),
    ("系統擴充套件被阻止", "系統延伸功能已被阻擋"),
    ("系統擴充套件", "系統延伸功能"),
    ("多點觸控擴充套件", "多點觸控延伸功能"),
    ("擴充套件選擇鍵", "延伸選擇鍵"),
    ("擴充套件", "延伸功能"),
    ("「通用」", "「一般」"),
    ("輔助功能", "輔助使用"),
    ("裝置控制和資料訪問", "裝置控制與資料取用"),
    ("許可權", "權限"),
    ("訪問", "取用"),
    ("宗卷", "卷宗"),
    # 介面用語
    ("配置方案", "設定檔"),
    ("配置", "設定"),
    ("設定設定", "設定"),
    ("設定嚮導", "設定精靈"),
    ("粘滯", "相黏"),
    ("選單欄", "選單列"),
    ("退出登入", "登出"),
    ("退出選單", "離開選單"),
    ("退出", "結束"),
    ("重啟", "重新啟動"),
    ("前臺", "前景"),
    ("後臺", "背景"),
    ("日誌", "記錄"),
    ("捕獲", "擷取"),
    ("採集", "擷取"),
    ("音影片", "影音"),
    ("識別符號", "識別碼"),
    ("當前", "目前"),
    ("高階", "進階"),
    ("通過", "透過"),
    ("檢測", "偵測"),
    ("示例", "範例"),
    ("彈出", "跳出"),
    ("響應", "回應"),
    ("拖動", "拖移"),
    ("列表", "清單"),
    ("打開", "開啟"),
    ("點選", "按一下"),
    ("點擊", "按一下"),
    ("新增專案", "新增項目"),
    ("以下專案", "以下項目"),
    ("恢復預設", "回復預設值"),
    ("回復預設值值", "回復預設值"),
    ("恢復為預設", "回復為預設"),
    ("守護程序", "常駐程式"),
    ("代理程序", "代理程式"),
    ("聚焦（spotlight", "Spotlight（spotlight"),
    ("設備", "裝置"),
    ("重對映", "重新對應"),
    ("對映", "對應"),
    ("自定義", "自訂"),
    ("臺", "台"),
    ("引數", "參數"),
    ("硬體宏", "硬體巨集"),
    ("遊戲手柄", "遊戲控制器"),
    ("手柄", "控制器"),
    ("訪達 Finder", "Finder"),
    ("訪達", "Finder"),
    ("地址", "位址"),
    ("廠商幫助", "廠商說明"),
    ("快退", "倒轉"),
    ("快進", "快轉"),
    ("更改", "變更"),
    ("屏幕", "螢幕"),
    ("程式塢（Dock）", " Dock "),
    ("程式塢", "Dock"),
]
# 正規式修正
REGEX_FIXES = [
    (re.compile(r"驅動(?!程式)"), "驅動程式"),
    (re.compile(r"應用(?!程式)"), "App"),
    # App 與中文之間補半形空格（沿用 zh-Hans 的「中英之間空一格」慣例）
    (re.compile(r"(?<=[\u4e00-\u9fff])App"), " App"),
    (re.compile(r"App(?=[\u4e00-\u9fff])"), "App "),
]

# 需要人工確認的詞：轉換後若出現就列進 review.md
REVIEW_TERMS = {
    "裝置控制與資料取用": "macOS 27 新權限，繁中官方名稱未確認",
    "設定精靈": "Setup；macOS 繁中也常用「設定輔助程式」",
    "複雜修改": "Complex Modifications；另一譯法「進階修改」",
    "相黏": "Sticky；macOS 繁中輔助使用稱「相黏鍵」",
    "App": "原為「應用」，統一改成 App，請確認語句通順",
    "指令碼": "script；台灣也常用「腳本」",
}

ADDED_TOKENS = {"App", "Spotlight", "Finder"}
PLACEHOLDER = re.compile(r"\{[A-Za-z][A-Za-z0-9_]*\}")
ASCII_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_:.\-]*")


def download(commit: str, dest: pathlib.Path) -> None:
    base = f"https://raw.githubusercontent.com/{REPO}/{commit}/{LOC}/"
    for rel in FILES:
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(base + rel, timeout=30) as r:
            out.write_bytes(r.read())
    (dest / "COMMIT").write_text(commit + "\n")


def convert(text: str, cc: opencc.OpenCC) -> str:
    t = cc.convert(text)
    for old, new in TERM_FIXES:
        t = t.replace(old, new)
    for pat, rep in REGEX_FIXES:
        t = pat.sub(rep, t)
    return t


def join(v):
    return "".join(v) if isinstance(v, list) else v


def ascii_tokens(s: str) -> list:
    # TERM_FIXES 刻意加入的英文詞，不算原文識別字
    return sorted(t for t in ASCII_TOKEN.findall(s) if t not in ADDED_TOKENS)


LANG_TAG = re.compile(r"[a-z]{2,8}(?:-[A-Za-z0-9]{1,8})*")


def validate(strings, path) -> None:
    """與官方 localizations.validate() 同規則。"""
    if not isinstance(strings, dict) or not strings:
        raise ValueError(f"{path}: 必須是非空物件")
    for key, tr in strings.items():
        if not key or not isinstance(tr, dict) or "en" not in tr:
            raise ValueError(f"{path}: {key!r} 缺 en")
        for lang, v in tr.items():
            ok_val = isinstance(v, str) or (isinstance(v, list) and all(isinstance(x, str) for x in v))
            if not LANG_TAG.fullmatch(lang) or lang == "auto" or not ok_val:
                raise ValueError(f"{path}: {key!r} 的 {lang!r} 不合法")


def format_strings(strings) -> str:
    """與官方 localizations.format_strings() 相同的輸出格式（逗號前置、en 排第一）。"""
    def fmt(v):
        if isinstance(v, list) and v:
            return "[\n" + ",\n".join("            " + json.dumps(x, ensure_ascii=False) for x in v) + "\n        ]"
        return json.dumps(v, ensure_ascii=False)

    entries = []
    for key in sorted(strings):
        tr = strings[key]
        langs = [f"{json.dumps(l)}: {fmt(tr[l])}" for l in sorted(tr, key=lambda l: (l != "en", l))]
        entries.append(f"    {json.dumps(key, ensure_ascii=False)}: {{\n        " + "\n        ,".join(langs) + "\n    }")
    return "{\n" + ",\n".join(entries) + "\n}\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", default=DEFAULT_COMMIT)
    ap.add_argument("--no-download", action="store_true", help="沿用既有 upstream/")
    args = ap.parse_args()

    up = HERE / "upstream"
    if not args.no_download:
        download(args.commit, up)
    res = up / "Resources"
    cc = opencc.OpenCC("s2twp")

    errors, review, total, converted = [], {}, 0, 0
    for path in sorted(res.rglob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for key, tr in data.items():
            total += 1
            hans = tr.get("zh-Hans")
            if hans is None:
                continue
            if isinstance(hans, list):
                hant = [convert(x, cc) for x in hans]
            else:
                hant = convert(hans, cc)
            src, dst = join(hans), join(hant)
            # 驗證：佔位符、英文識別字、換行數必須與 zh-Hans 完全一致
            if sorted(PLACEHOLDER.findall(src)) != sorted(PLACEHOLDER.findall(dst)):
                errors.append(f"{key}: 佔位符不一致")
            if ascii_tokens(src) != ascii_tokens(dst):
                errors.append(f"{key}: 英文識別字不一致 {ascii_tokens(src)} → {ascii_tokens(dst)}")
            if src.count("\n") != dst.count("\n"):
                errors.append(f"{key}: 換行數不一致")
            tr["zh-Hant"] = hant
            converted += 1
            for term, why in REVIEW_TERMS.items():
                hit = re.search(r"\bApp\b", dst) if term == "App" else term in dst
                if hit:
                    review.setdefault(term, (why, []))[1].append((key, join(tr["en"]), dst))
        path.write_text(json.dumps(data, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")

    if errors:
        print("❌ 驗證失敗：", *errors, sep="\n  ")
        return 1

    # 依官方 localizations.py 的規則驗證、格式化、編譯（本檔自己實作，不執行下載的程式碼）
    resources = {}
    owners = {}
    for path in sorted(res.rglob("*.json")):
        strings = json.loads(path.read_text(encoding="utf-8"))
        validate(strings, path)
        for key in strings:
            if key in owners:
                raise ValueError(f"重複的 key {key!r}: {owners[key]} 與 {path}")
            owners[key] = path
        resources[path] = strings
    for path, strings in resources.items():
        path.write_text(format_strings(strings), encoding="utf-8")
    compiled = {
        key: {lang: join(v) for lang, v in tr.items()}
        for strings in resources.values() for key, tr in strings.items()
    }
    build = HERE / "build"
    build.mkdir(exist_ok=True)
    (build / "localizations.json").write_text(format_strings(compiled), encoding="utf-8")

    lines = [
        "# Karabiner-Elements 繁中初稿校對清單",
        "",
        f"- 來源 commit：`{args.commit}`",
        f"- 字串總數：{total}，已轉繁中：{converted}",
        "- 驗證：佔位符、英文識別字、換行數皆與 zh-Hans 一致",
        "",
    ]
    for term, (why, items) in review.items():
        lines += [f"## {term}（{len(items)} 條）", "", f"{why}", "", "| key | English | 繁中初稿 |", "| --- | --- | --- |"]
        for k, en, zh in items:
            cell = lambda s: s.replace("|", "\\|").replace("\n", " ")[:120]
            lines.append(f"| `{k}` | {cell(en)} | {cell(zh)} |")
        lines.append("")
    (HERE / "review.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"✅ {converted}/{total} 條已轉繁中；輸出 build/localizations.json、review.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
