---
name: line-push
description: 推一則 LINE 訊息給 Jimmy 自己（JimmyLineBot，Messaging API push）。當使用者說「傳 LINE 給我」「推 LINE」「LINE 通知我」「把結果傳到 LINE」，或要在新腳本／排程裡加 LINE 推播、檢查 LINE 金鑰是否有效、查本月 LINE 則數時使用。
---

# LINE 推播（推給自己）

共用腳本：`jimmy_scripts/line_push.py`（CLI 與 Python 模組兩用）。
金鑰讀取順序、限制與錯誤碼都寫在該檔檔頭；**不要另寫一套 push**。

## 一次性推送（使用者說「傳 LINE 給我…」）

1. **確認內容**：直接用使用者的原話。若內容是從檔案、網頁、程式輸出整理出來的，
   先把要送的全文給使用者看、得到同意再送（推播送出就收不回）。
2. 多行或含引號的內容一律走 stdin，避免 shell 跳脫出錯：
   ```bash
   python3 jimmy_scripts/line_push.py - <<'MSG'
   第一行
   第二行
   MSG
   ```
   單行可直接 `python3 jimmy_scripts/line_push.py "訊息"`；不確定就先 `--dry-run`。
3. 回報「已推送（N 字）」或錯誤原文。**失敗不要重試超過一次**，先看錯誤碼：
   401＝token 失效（多半是有人在後台按了 Reissue）／429＝本月則數用完／400＝內容或 User ID 有誤。

## 在新腳本或排程裡加推播

- 同目錄的 Python 腳本：`from line_push import push, LinePushError`，`push("訊息")`。
  **失敗會拋 `LinePushError`**——呼叫端要決定「失敗時下次重試」還是「整步失敗」，不可吞掉
  （判斷鐵律 5：靜默失效比報錯危險；`router_traffic.py` 的做法是推播成功才登記、失敗下次取樣重試）。
- **launchd 叫起的腳本讀不到 `~/Downloads`**：要把 `line_push.py` 一起裝到該腳本的
  `~/Library/Application Support/<專案>/`，金鑰則複製一份 `line_secrets.json` 過去（`chmod 600`）。
- **GitHub Actions** 用環境變數 `LINE_TOKEN`／`LINE_USER_ID`（repo secrets，已設好），不需要金鑰檔。
  ⚠ `stock-notify` 是 **Public repo**：Actions log 任何人看得到，**訊息內容不可含個人金額或私人資訊**再 echo 到 log。

## 檢查與維護

| 指令 | 用途 | 會送訊息嗎 |
|---|---|---|
| `python3 jimmy_scripts/line_push.py --check` | 驗 token、看金鑰來源 | 否 |
| `python3 jimmy_scripts/line_push.py --quota` | 本月已推／上限則數 | 否 |
| `python3 jimmy_scripts/line_push.py --dry-run "…"` | 預覽內容 | 否 |

⚠ `--check` 只驗得到 token，**驗不到 User ID 與推播權限**（判斷鐵律 4：要打到真正會被擋的那個呼叫）——
要確定推得出去，只能真的推一則。

## 金鑰

- 主檔 `jimmy_scripts/line_secrets.json`（已在 `.gitignore`，**絕不提交、絕不印出內容**；檢查時只看長度與開頭）。
- 遺失時：私人 repo `yaojing277/dotfiles` 的 `jimmy_scripts_private/` 有備份；
  或從 LINE Developers 後台重取（步驟見 CLAUDE.md「家用網路流量統計」——**只複製、不可按 Reissue**，
  否則舊 token 立即失效、所有雲端每日通知一起停）。
- 換過 token 要同步：本機主檔 → `backup_private.sh --push` → 各 Application Support 副本 → GitHub secret `LINE_TOKEN`。
