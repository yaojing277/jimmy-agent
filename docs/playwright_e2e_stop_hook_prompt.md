# Playwright 端對端測試＋Stop hook：安裝提示詞

> 出處：YouTube Shorts〈改A壞B? 教你如何有效避免！ Playwright 測試 + Stop hook〉（頻道：Dent | 工程懶一點，2026-11-30）
> https://www.youtube.com/shorts/h8BVC8Yss6s
> 本頁依影片與置頂留言的七個重點改寫，並補上 Claude Code Stop hook 的實作細節。

## 影片在講什麼

| 問題 | 做法 |
|---|---|
| 叫 AI 修 A，結果 B 壞了，客人先發現 | AI 每次改完，自己用真的瀏覽器把核心流程（登入、下單…）從頭點一遍 |
| 每次都重新摸一遍很慢 | 點過的流程存成 Playwright 測試檔，之後一行指令整趟重跑 |
| AI 會忘記要跑測試 | 寫進規則檔（`CLAUDE.md`／`AGENTS.md`）：全過才算完成 |
| 規則檔它偶爾還是會忘 | 加 **Stop hook**：每次要收工就自動跑測試，沒過直接擋回去修 |

## 使用方式

1. 在另一台電腦，`cd` 到**要加測試的專案**根目錄（必須是網頁專案，能在本機啟動）。
2. 開 Claude Code（或 Codex），把下面整段提示詞貼上送出。
3. 它列出核心流程後會停下來等你確認，**點頭後**才開始寫測試。

前置需求：Node.js 18 以上（`node -v` 確認）。Playwright 本身免費。

## 提示詞（整段複製）

```text
幫這個專案加上 Playwright 端對端（E2E）測試，並設定成每次收工前自動跑。請依序完成：

【第一步：盤點，先別寫程式】
1. 讀過專案，找出最重要的核心使用者流程（例如：註冊、登入、搜尋、加入購物車、下單、後台新增資料）。
2. 列成表格：流程名稱／起點頁面／關鍵步驟／預期結果／需要的測試資料。
3. 停下來等我確認清單，我同意後才往下做。

【第二步：安裝與設定】
4. 用 npm 安裝 @playwright/test，並執行 npx playwright install chromium（只裝 Chromium 即可）。
5. 建立 playwright.config：
   - 用 webServer 設定自動啟動本專案的開發伺服器，baseURL 指向它
   - 失敗時自動留截圖、trace（screenshot: 'only-on-failure', trace: 'retain-on-failure'）
   - 測試檔放在 tests/e2e/
6. 在 package.json 加上 "test:e2e" 指令，讓我一行就能整套重跑。

【第三步：寫測試】
7. 每條核心流程一個測試檔，用真的瀏覽器從頭跑到底；選擇器優先用 getByRole／getByLabel／getByTestId，不要用容易變動的 CSS 路徑。
8. 只用測試帳號與測試環境（本機或測試用資料庫）；絕對不准碰正式資料、正式網址或真實金流。測試帳號密碼放在 .env.test 並加進 .gitignore，另提供 .env.test.example。
9. 跑一次全部測試。沒過就修「程式」，不准把斷言改鬆、加 skip、或延長逾時來矇混過關；若你判斷是測試本身寫錯，先說明理由再改。

【第四步：寫進規則檔】
10. 在 CLAUDE.md（若有 AGENTS.md 也一併）加入規則：
    - 每次修改程式後都要跑 npm run test:e2e，全部通過才算完成
    - 回報時附上測試結果（通過／失敗數）
    - 新增功能時，要同時補上對應的 E2E 測試
    - 禁止為了讓測試通過而改鬆或跳過測試

【第五步：設定 Claude Code Stop hook】
11. 在專案的 .claude/settings.json 加入 Stop hook，執行一支腳本 .claude/hooks/e2e_gate.sh，行為如下：
    - 從 stdin 讀取 hook 的 JSON 輸入
    - 本輪若沒有改動任何程式檔（用 git status --porcelain 判斷，排除 .md 等文件），直接 exit 0 放行，避免純問答也要跑整套測試
    - 執行 npm run test:e2e；通過就把失敗計數歸零並 exit 0
    - 失敗時：把精簡的失敗摘要（哪個測試、錯在哪、截圖路徑）寫到 stderr，然後 exit 2，讓你被擋回去繼續修
    - 用一個計數檔（例如 .claude/hooks/.e2e_fail_count，加進 .gitignore）記錄連續失敗次數；連續 3 次仍失敗就改為 exit 0 放行，並在 stderr 註明「已重試 3 次仍失敗，請人工確認」，避免無限迴圈
    - 腳本要 chmod +x
12. 設定完成後，故意弄壞一個核心流程（例如讓登入按鈕失效）驗證：hook 會擋下、你修好後會放行。驗證完把破壞還原。

【最後回報】
- 列出核心流程清單與對應測試檔
- 測試結果（通過數／總數）
- 新增或修改了哪些檔案
- Stop hook 驗證的過程與結果
```

## 補充：Stop hook 設定長相（給你對照用）

AI 應該會產生類似這樣的 `.claude/settings.json`：

```json
{
  "hooks": {
    "Stop": [
      {
        "hooks": [
          { "type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/e2e_gate.sh", "timeout": 600 }
        ]
      }
    ]
  }
}
```

| 重點 | 說明 |
|---|---|
| `exit 2` | 擋下收工，stderr 的內容會回傳給 Claude 當作「還要修的事」 |
| `exit 0` | 放行 |
| `timeout` | 秒數；E2E 整套跑比較久，預設值可能不夠，建議拉到 600 |
| 防無限迴圈 | hook 輸入 JSON 有 `stop_hook_active` 欄位（已被 Stop hook 擋過一次時為 true）；本提示詞改用「連續失敗 3 次放行」，比只看這個欄位寬容一些 |

## 注意事項

- ⚠ **假綠燈**：測試全過不代表沒壞，只代表「有寫到的流程」沒壞。沒列進清單的流程照樣可能壞，新功能記得補測試。
- ⚠ **別讓它改鬆測試**：AI 最常見的「修法」是把斷言改弱或加 `test.skip`。提示詞已明令禁止，review 時仍要看一眼 diff 裡的 `tests/e2e/`。
- 📌 Codex 也支援類似的 hook，設定檔位置不同；提示詞第 11 步可改成「依你所在工具的 hook 機制設定」。
- 📌 純問答、改文件不會觸發測試（第 11 步的 git 檢查），避免每次對話都要等好幾分鐘。
