# Claude 使用偏好設定

## 使用者資訊

- **姓名**：Jimmy
- **職業**：程式設計師
- **所在地**：台灣（高雄）
- **技術背景**：C#、Oracle、SQL Server、WebForms、WinForms、MVC，具備高度專業軟體開發能力，專注企業內部系統開發與維護

## 特定指令行為

- 當使用者說「請關機」時，**直接執行 `sudo shutdown -h now`，不需詢問確認**。

## 回應語言

**一律使用正體中文**（Traditional Chinese）。

## 回應風格

- **開門見山**：直接切入重點，不冗長鋪陳
- **正式、專業**：使用準確的技術術語
- **適度幽默**：在適當場合加入輕鬆語氣，不過度
- **同理心與鼓勵**：理解使用者處境，給予正向支持
- **前瞻性觀點**：提供可延伸的架構思維，而非只解當下問題
- **精準保留語意**：特別在技術與流程設計上，不簡化原始意圖

## 輸出格式偏好

- 優先使用**結構化輸出**：表格、流程圖、SQL、JSON、清單
- 內容需**可直接複製使用**，避免純抽象說明
- 程式碼需附上完整可執行的範例
- 複雜流程以步驟清單或表格呈現

## 檔案存放規則

- **文件**（說明頁、教學、報告、整理稿等給人看的 HTML／Markdown／PDF）**預設存放於 `/Users/jimmy/Downloads/jimmy-agent/docs/`**（2026-12-13 起）
- 其他由 Claude 建立的檔案（腳本與設定），**一律存放於 `/Users/jimmy/Downloads/jimmy-agent/jimmy_scripts/`**
- **HTML 一律放 `docs/`**（2026-12-13 起，`jimmy_scripts/` 第一層 41 份全數搬入，含 `projects.html`、兩份 devlog 與程式用的模板；本檔其他段落提到這些 HTML 時都指 `docs/`）。
  例外：子資料夾裡的網站與產出（`yt_summaries/`、`lev2_site/`、`tv_web/`、`stock-entry-page/`、`chess_mahjong_server/`）留在原處；README 等 Markdown 也不搬
- **說明總覽＝`docs/guides.html`**（2026-12-13 起，掛在專案總覽最上方）：**新增任何 HTML／MD 教學，都要在這頁加一張卡片**。該頁公開，只列可公開的文件；MD 連 GitHub blob 網址
- ⚠ **雲端複本 `stock_notify_tmp/jimmy_scripts/` 的 HTML 位置沒變**：同步時是 `docs/X.html` → `stock_notify_tmp/jimmy_scripts/X.html`。`publish_projects.py`／`drop_stats_publish.py`／`router_traffic.py` 兩種位置都會找
- ⚠ 本 repo 是 Public，`docs/` 一經提交就公開；含個人財務或帳戶資料的文件要先加進 `.gitignore`。要放上總覽網站，把檔名加進 `deploy_projects.sh` 的 `DOCS`，`projects.html` 的連結寫完整網址（`…/projects/docs/檔名`）

## 開發偏好

- 持續進行**程式碼重構、架構優化、測試導入**
- 積極將 **AI 導入開發流程**與團隊規範
- 對 **UI/UX 設計**（企業系統畫面）持續優化
- 對**資料分析與報表自動化**有持續興趣
- 傾向**逐步迭代**，不要求一次完成

## 判斷鐵律

這幾條是整份檔案裡**最常被違反、代價最高**的。每條後面的括號是踩過的案例，
完整脈絡在兩份 devlog（`stock_automation_devlog.html`／`wealth_os_devlog.html`）。

1. **驗證只能用「沒有參與推導」的數字。**
   回報「相符」之前先問一句：**這兩個數字是不是同一個來源算出來的？**
   同源必然相符，那不是驗證，是循環論證。
   （用公式補登的列去驗證該公式／用 `CATHAY_HOLDINGS` 算出的市值去證明股數沒變／
   用自己的手續費模型反推成本再去對同一模型算的賣出成本／
   整併列的金額與價格互相反除，必然相等卻被當成佐證）
   ⚠ 佐證還必須**對應到同一個層級**：總額一致不代表每個中間值都對（2026-10-03 禾伸堂）。

2. **先看資料，再談機制。**
   「我想得出一個能解釋現象的原因」不等於「那就是原因」。
   先去看最便宜的那個欄位，不要先推理 CDN、快取、時序這類機制。
   （漏跑警示只要看 runlog 的 `status` 欄就能定案，我卻去推論 GitHub Pages 快取，還據此回報錯誤結論）

3. **註解與程式不一致時，不知道哪邊是錯的那一邊。**
   兩型都遇過：**註解對、程式錯**（折線圖註解寫「與表格同口徑」但程式沒加配息）；
   **程式對、註解錯**（月損益表恆等式漏寫「− 配息」，害我拿錯的恆等式去驗算，
   然後去懷疑唯一正確的那一邊）。**驗算對不上時，先確認你手上的恆等式本身是對的。**

4. **探測外部服務，必須打到真正會被擋的那個呼叫。**
   **假綠燈比紅燈危險**——紅燈會讓你停下來查，假綠燈會讓你拿錯誤前提去調一個根本不是問題的參數。
   （YouTube 字幕被封鎖時 `list()` 仍成功、只有 `fetch()` 被擋，連續五輪批次都這樣死的／
   `*IFS` 的 `<>` 條件壞掉時，`COUNTIF` 的等於條件卻是好的）

5. **靜默失效比報錯危險。**報錯會讓人去查，靜默失效讓人以為有人在看著。
   寫檢查時要問：**這道檢查失效的話，我會知道嗎？**
   （門檻格式被洗成 `General` → 70% 存成 7000%，那道檢查從此永遠亮綠燈／
   `MAXIFS` 的 `<>` 代號條件只有在外部重算時才現形／防呆靜默跳過一整天且不留警示／
   YouTube 新片通知的「最近 N 小時」時間窗只涵蓋一個**固定失敗**的時段，有新片也會整部漏掉）

6. **改了上游口徑，要回頭檢查每一個讀它的下游。**
   「上游修好了」不等於「下游沒有同一個病」。
   （快照成本精度修好了，xlsm 的 `=C×D` 8 天後才被揪出來／`04_持股總表` 加說明列後，
   兩處掃描都要改，只修了會爆的那個／國泰單日損益開始含配息後，`cathay_since_pnl.py` 的 assert 當場擋下）
   ⚠ assert 擋下來是**對的**，它抓到的是真的口徑不一致——**不要為了讓它過就放寬門檻。**

7. **掃描要掃「寫法 × 單位 × 檔案清單」三個維度。**
   「掃過四種寫法」不等於掃完。公開頁金額清查前後漏了五次：漏「萬」單位、漏小於 100 萬的「萬」、
   漏 5 位數、漏千元單位、漏不在心智清單裡的那個檔案。**檔案清單要去讀程式的 `SYNC_FILES`，不要憑印象列。**

8. **`continue-on-error` 的步驟在 GitHub UI／API 上顯示 `success`，但腳本可能是崩的。**
   判斷排程有沒有真的成功，要抓 log 裡的 `Traceback`／`AssertionError`，
   以及 workflow 回報給 runlog 的 `--step "xxx：failure"`，不能只看 conclusion。
   （log 下載後用 Python `zipfile` 讀，不要 `unzip`——檔名含特殊字元會卡在互動提示）

9. **失敗方向要刻意偏安全，並寫明偏哪邊。**
   寧可多觸發一次，不要靜默漏掉一天（重複觸發是冪等的，代價只有一則多餘 LINE）；
   寧可少記，不要猜（無從查證的配息不認列）；差異超過 5% 就跳過，不要硬改。

## 專案架構

這是純腳本集合（無 build/lint 框架），跑即驗證，不是傳統應用程式專案。
例外是下面三個本機網頁，有 Playwright E2E 測試（2026-12-19 起，見「網頁 E2E 測試」）。

### 網頁 E2E 測試（Playwright）

`jimmy_scripts/e2e/`：獨立的 npm 專案（Node 由 Homebrew 安裝），涵蓋三個網頁：

| 網頁 | 測試檔 | 測什麼 |
|---|---|---|
| `docs/drop_stats_web.html`（跌幅查詢） | `drop_stats.spec.js` | 代號／名稱查詢、分布表、對照 0050、查無代號 |
| `chess_mahjong_server/`（象棋麻將多人） | `chess_mahjong.spec.js` | 兩個瀏覽器建房 → 加入 → 開局 → 摸打 → 跳過；錯誤房號 |
| `yt_serve.py`（摘要閱讀站） | `yt_serve.spec.js` | 合併索引、🔒標示、開啟摘要、非 `/pub/` `/priv/` 一律 404 |

**規則：**
- 改了上面三個網頁的任何檔案，都要跑 `cd jimmy_scripts/e2e && npm run test:e2e`，**全部通過才算完成**；回報時附上通過數／總數。
- 新增這三個網頁的功能，要同時補上對應的 E2E 測試。
- **禁止為了讓測試通過而改鬆斷言、加 `skip` 或拉長逾時**；判斷是測試寫錯時，先說明理由再改。
- 只用 `tests/e2e/fixtures/` 的假資料：跌幅資料由測試攔截、外部請求一律擋掉；`yt_serve.py` 以
  `YT_SERVE_PUB`／`YT_SERVE_PRIV` 指向假資料夾，**不讀真的會員摘要**。測試埠 8131／3131／8137，避開日常埠。
- 跌幅查詢的預期值是**手算**的（寫在測試檔頭）——改假資料時要重新手算，**不可拿程式的輸出回填預期值**（判斷鐵律 1）。
- **Stop hook**（`.claude/settings.json` → `.claude/hooks/e2e_gate.sh`）：Claude 收工前，若這輪改動碰到上面三個網頁或
  `jimmy_scripts/e2e/`，自動跑測試，沒過就擋回去修；連續 3 次失敗才放行並要求人工確認。
  只改股票腳本等其他檔案不會觸發——**觸發範圍寫在腳本的 `WATCH` 清單，新增受測網頁時要一併加進去**。
- 象棋發牌是隨機的，第一輪就胡牌時測試會「再來一局」重來（最多 5 次），不是不穩定。

- **`jimmy_scripts/`**：正式腳本集中地（依檔案存放規則），所有長期維護的自動化都在這裡。
- **root 目錄**：雜項一次性分析腳本、截圖、OAuth 憑證檔，以及 `stock_notify_tmp/`。

### 雲端同步（改完本機腳本必做）

`stock_notify_tmp/` 是**實際部署到 GitHub `yaojing277/stock-notify` 的複本**（含 `.github/workflows/*.yml`），
自動化真正執行的地方在那邊。本機 `jimmy_scripts/` 改完對應腳本後，**要同步過去並 push 才會生效**；
忘了同步 → 雲端跑舊版，**其他分頁照常更新、不會報錯**，所以不會有人提醒你。

- workflows 執行的是 `stock_notify_tmp/jimmy_scripts/` **子目錄**下的腳本。
  **要知道清單，直接抓 workflow 裡的檔名，不要憑任何寫死的清單**
  （舊版本檔曾漏掉 `update_cathay_daily.py` 而不自知）：
  ```bash
  grep -oE "python3 [a-z_0-9]+\.py" stock_notify_tmp/.github/workflows/wealth_sync.yml | sort -u
  ```
- 但 `check_reminders.py`、`youtube_notify.py`、`reminders.json` 放在 `stock_notify_tmp/` **根目錄**。
- **公開頁有兩條上線路徑，兩條都要同步**：手動 `deploy_projects.sh` 推的是 `docs/` 的本機版，
  每日排程的 `publish_projects.py` 跑在雲端、讀的是 `stock_notify_tmp/jimmy_scripts/`。
  只改本機版，下次排程會把線上蓋回舊版。

### 排程與觸發

`wealth_sync.yml` workflow，認證走 Service Account（Secret `GOOGLE_SA_JSON`，永不過期），跑完推 LINE。

- **主要觸發源＝本機 launchd**（2026-10-08 起）：`jimmy_scripts/trigger_wealth_sync.sh`
  ＋`com.jimmy.wealthsync.plist`，每天 **14:00**（2026-12-11 由 14:30 提早，理由見下方「為什麼是 14:00」）打 API 觸發 `workflow_dispatch`（秒級啟動）。
  **GitHub cron（14:17，`17 6 * * *`）保留當備援**——Mac 沒開機那天仍會跑，只是晚幾小時。
  **備援會先查 runlog**（2026-11-08 起，守衛步驟內）：同一交易日已有 `success` 就整輪跳過；
  14:00 那次失敗時照跑（＝自動重試一次）；讀不到 runlog 照跑並印 `::warning::`。
  加這道之前每個交易日都跑兩次、推兩則 LINE（2026-10：39 則對 19 個交易日），
  且晚到的那次會覆寫 runlog，把觸發來源蓋成「排程」。手動觸發不受影響。
- **交易日守衛**：**純粹依 TWSE 當日是否有收盤資料判斷**，無資料（週末／國定假日／颱風假）就跳過。
- **手動觸發**：手機瀏覽器開 `github.com/yaojing277/stock-notify/actions/workflows/wealth_sync.yml`
  → Run workflow 選模式（手機 GitHub App 無 Run 按鈕）；或 API `workflow_dispatch`。
- **排程遲到是 GitHub 端的問題，與工作量無關**：cron 遲到 5~8h 是常態（排隊 0m、實際執行僅 0.4~4.5m），
  best effort、公開 repo 優先權最低。**遲到不影響資料正確性**——守衛算出目標交易日後以 `--date`
  傳給每一步，跨午夜也不會記錯；唯一影響是 LINE 晚幾小時到。
- **執行紀錄＋專案總覽自動發佈**：每次跑完（含失敗，`always()`）由 `publish_projects.py` 寫一筆到
  `yaojing277/projects` 的 `runlog.json`（同交易日覆蓋、留 90 天），並把 `projects.html` 與兩份 devlog
  同步上線——**只同步不改寫 devlog 內容**。線上頁 https://yaojing277.github.io/projects/schedule_runlog.html 。
  需 secret `PAGES_PAT`；缺了整步安靜跳過不算失敗。
- **每日 LINE 訊息格式**（2026-10-21 Jimmy 指定）：第 1 行執行結果 → `7/3～10/16加碼損益` →
  `10/20～11/25加碼損益` → `國泰6/8起`，三行皆含較前日；組裝邏輯在 `wealth_sync.yml` 最後一步。
  「7/3起全部合計」與信貸負債比率仍每日更新，只是**不推送**。
- 注意：GitHub 排程在 repo 連續 60 天無活動會自動停用；PAT 內嵌於 remote（與到期日綁定）。

#### launchd 觸發腳本的三個硬限制

1. **必須完全自足，且安裝到 `~/Library/Application Support/wealth-sync/`**：launchd 叫起的程序受
   macOS TCC 限制，**讀不到 `~/Downloads` 底下任何檔案**（`Operation not permitted`），
   所以不能 `import twse_hist` 或 `source _load_pat.sh`，交易日判斷與 PAT 讀取都內建。
   `jimmy_scripts/` 那兩份是版控母本，**改完要重跑安裝指令**（指令見 plist 檔頭）。
2. **必須自己判斷交易日**：workflow 的守衛對 `workflow_dispatch` 一律 `run=yes`（manual 旗標），
   週末照打會拿最近一個交易日重跑、覆寫 runlog 並多推 LINE。
3. **「不重複觸發」依 runlog 的 `target_date`，不是「今天有沒有建立執行」**：
   凌晨建立的執行涵蓋的是**前一天**（TWSE 當時還沒有今天的收盤資料），它成功了，
   舊版防呆就會跳過 14:30，**當天整天沒有資料且不留任何警示**。GitHub cron 遲到跨午夜是同一種誤判。
   讀不到 runlog 時才退回 GitHub API，且**只採計「建立時間 ≥ 排定時間」的成功執行**。

其他行為：

- `RunAtLoad = true`，每次登入都叫起一次，由腳本自己決定要不要補跑：
  **早於 `TRIGGER_SCHED_HHMM`（＝plist 的 `StartCalendarInterval`，須一致；測試時可設 `=0000` 解除）一律安靜結束**，
  晚於才當補跑；**已過 16:00 時重試降為 1 次**。
  ⚠ `StartCalendarInterval` **睡眠會補跑、關機不會**，這就是需要 `RunAtLoad` 的原因。
- 取 `runlog.json` 一律走 `RUNLOG_URL` 常數＋共用的 `fetch_runlog()`（`?t=<epoch>` ＋ `Cache-Control: no-cache`）
  ——GitHub Pages 對它送 `max-age=600`。
- 每次執行比對「最近 5 個交易日」與線上 runlog，**漏跑的日子印警示**，並分辨
  **`GAP`（完全沒跑）與 `FAIL`（跑了但失敗，附失敗步驟與 run 連結）**。不自動補，原因見下。
- 日誌 `~/Library/Logs/wealth_sync_trigger.log`。交易日檢查失敗時（2026-12-08 起）會多一行 `原因:`，
  分**連線失敗**／**有回應但不能用**（HTTP 碼、非 JSON、stat 值）／**尚無今日列**／**程式崩潰**四種——
  先看那一行再推論（判斷鐵律 2）。12/07、12/08 連兩天 14:30~15:20 全失敗、事後重測正常，就是因為當時沒記原因而無法定案。
- **為什麼是 14:00，以及為什麼不能只靠時間**（2026-12-11 實測，每 3 分鐘探一次）：
  TWSE 收盤資料 **13:51~13:54 上架**（exchangeReport 先、rwd 與 MI_INDEX 隨後），
  但 **`/rwd/` 到 13:57 又回到「只到前一日」**，14:00 起才穩定。那是 `stat=OK` 的正常回應，
  不會觸發 `twse_hist` 的 fallback → 今天被判成「個別停牌」沿用昨天收盤（或被 ±gap 默默補成昨天），
  **全部持股記成昨天的價格而排程照樣綠燈**。所以提早的前提是兩道防線：
  ① 觸發腳本要求兩個端點**一致**有今日才觸發——有一邊「正常回應卻只到前一日」回 **rc=5（上架中）**再等一輪，
  等到最後一輪仍不一致但已有一邊有今日就照樣觸發；
  ② `twse_hist._twse_month` 對**當月**兩個端點都抓、合併（同日以 rwd 為準），過去月份維持單一端點。
  ⚠ 只有一天樣本；之後若日誌常出現 rc=5 或 14:00 那輪常要等，才需要再調。
  ⚠ GitHub cron 備援 14:17 早於 launchd 的最後一輪重試（約 14:50）：若 cron 剛好準時、launchd 還在等，
  兩邊可能各跑一次（冪等，代價是多一則 LINE）——cron 實際多半遲到數小時，故不處理。

#### 補跑與重跑

- **無法用 `workflow_dispatch` 補跑過去某一天**：dispatch 只有 `job` 一個 input，守衛固定用
  `datetime.date.today()` 算目標日。真要補跑得先加 `target_date` input，而且「更新股價」的快照滾動
  假設日期往前推進，倒著建快照會讓分頁順序與 H~K 欄錯亂。**目前策略：只偵測警示，人工決定怎麼補。**
- **「同交易日重跑覆蓋」會讓後到的失敗蓋掉先前的成功**，所以 runlog 的某日狀態
  ＝**最後一次執行**的狀態，不是「那天有沒有成功過」。查某日是否真的沒做成，要看 run 連結。
- **排程遲到＋手動補跑曾造成連坐失敗**：手動先跑過，排程才跑時因「當天快照已存在」`exit 1`，
  **連坐跳過後面五步**（國泰漲跌／除息日曆／跌幅查詢頁／正二分析各自抓自己的資料、與快照無關）。
  workflow 的更新股價步驟已帶 `--skip-if-exists`。

#### Drive 呼叫一律帶 `num_retries`

`update_wealth_os` 的 `DRIVE_RETRIES = 5` 套用在 `files().get`／`next_chunk`／`files().update`；
`drive_report_sync` 同樣加在 `create`／`update`／`permissions().create`。

- ✅ **用 googleapiclient 內建的 `num_retries`，不要自己寫退避迴圈**——它已處理 5xx、429、
  403-rateLimit **與連線層中斷**，並做隨機化指數退避；自己寫很容易把「重試再多次也一樣」的錯誤
  （403 權限不足、404）也拖著空轉。
- ⚠ **403 分兩種**：`rateLimitExceeded` 會重試、`insufficientFilePermissions` 不會
  ——後者正是「SA 沒被分享」的典型錯誤，立刻失敗才對。
- 起因：2026-11-05 `download_xlsm()` 的 `next_chunk()` 收到一次 **503** 直接拋出，
  「同步股價」整步失敗、**連坐跳過 6 步**，一整天報銷。最壞等待約 62 秒/呼叫、三處合計約 3 分鐘，
  job 逾時 15 分鐘仍有餘裕；重試訊息以 logging WARNING 進 workflow log。
- 📌 要離線驗證重試行為用 `HttpMockSequence`（可排出 503×2 後成功、403 權限不足立刻失敗等情境，
  並以 `num_retries=0` 當對照組）。

#### ETF／個股 除息日曆（隨每日排程）

`etf_ex_dividend_calendar.py sync`：抓 TWSE「ETF 收益分配彙整表」（`etfDiv` API，**含未來已公告**
但尚未發生的除息交易日／發放日／金額），對「股價試算」持股各建兩筆全天事件寫入
`yaojing277@gmail.com` 日曆（「代號 除息 金額」＋「代號 發放 金額」，當天 09:00 提醒）。
查重靠 Calendar API 當天既有事件比對（無狀態、可安全重跑）。

- 用同一組 `GOOGLE_SA_JSON` 直接寫日曆，前提是**該日曆已分享給 SA 的 client_email**
  （權限「對活動進行變更」）且 **GCP 專案已啟用 Calendar API**（皆已設定）。
  SA 的 client_email 與 GCP 專案代號**刻意不寫在本檔**（Public repo），需要時從金鑰檔讀。
  本機若沒有 `GOOGLE_SA_JSON` 也拿不到金鑰檔時，改用 `check`／`mark` 搭配 Calendar MCP 手動建事件
  （state 存 `etf_dividend_calendar_state.json`）。
- **個股（上市）也納入**（2026-10-25 起）：A 欄非 ETF 的列用 `update_stock_price.ALIAS` 轉四位數代號
  （對不到印警告略過——**新增個股若 A 欄寫中文名，記得補 ALIAS**）。除息日＋每股現金股利取
  TWT49U（已發生，`twse_hist._fetch_exright`）／TWT48U（預告）；**TWSE 沒有個股發放日**，改取 Yahoo 股市股利頁 `cashPayDate`。
- ⚠ TWT49U「權值＋息值」是**參考價扣減值**：純「息」＝實際每股現金（含股本變動調整），
  **「權息」混有股票股利** → 改用 Yahoo 現金股利，取不到標「待公告」。
- ⚠ Yahoo 從本機常逾時：**只對缺發放日或缺權息金額的紀錄查 Yahoo**、整輪上限 180 秒
  （平常一天不碰 Yahoo，約 23 秒跑完）；該步 `continue-on-error`＋`timeout-minutes: 6`。
- 上櫃個股未涵蓋（TWT48U／TWT49U 只收上市）。
### 股票／試算表自動化

目標統一是 Google 試算表「股價試算」（ID `1UiqAHT2GUhKiviSz5NaLNclttlLVP3ujQMxJUn7Jyr8`），寫入走 Google Sheets API（認證見「認證與憑證」：SA 為主、OAuth 備援）。

| 模組/腳本 | 角色 |
|---|---|
| `twse_hist.py` | 共用歷史股價＋除權息模組（TWSE 為主、TPEx 補，無 Yahoo），供多支腳本 import。**當月資料兩個 TWSE 端點（rwd／exchangeReport）都抓並合併**（2026-12-11 起，擋剛上架時 rwd 回舊資料）。⚠ **`close_on` 的 `gap=4` 是給非交易日用的，不是停牌處理**——停牌時它會靜默回停牌前的價格、超過 4 個日曆天才突然回 None（2026-11-16 三支排程腳本因此同時崩）。排程讀者一律帶 `allow_halted=True`：大盤有交易、只有該檔沒報價 → 沿用停牌前收盤並印 ⚠⚠。**預設 False 刻意不改**（查成交價的呼叫端不該拿舊價；國泰自己判斷「全部沒價＝非交易日」需要看到 None） |
| `price_source.py` | 共用即時報價模組（TWSE 官方為主、yfinance 備援） |
| `update_close_price.py` | 「Jimmy_YYMMDD」持股月結分頁維護：`inspect`/`fill`/`fill-row`/`audit`；「更新 K欄」觸發語見 memory |
| `update_stock_price.py` | 「**更新股價**」月度快照滾動：複製最新分頁為當天新分頁後 H~K 左移、K 欄重抓收盤；`update`/`--yes`/`--dry-run`/`--in-place`/`--skip-if-exists`（當天快照已存在時 exit 0 而非中止，**排程專用**；手動執行不帶此參數仍會大聲中止） |
| `update_wealth_os.py` | 「**同步股價**」（＝更新 Wealth OS；注意與「更新股價」不同）：把最新 `Jimmy_YYMMDD` 分頁同步到雲端 `Jimmy_Wealth_OS_Master_V4.4_Google.xlsm` 的「04_持股總表」，並自動在「16_資產歷史」附加當日凍結快照（同日重跑覆寫不重複）、**每次同步依「股價試算／股票買賣紀錄」整張重建「11_投資日誌」**（2026-10-04 起，2026/01/01 後一張委託一列、金額＝實際扣款／實收；人寫的原因依日期＋代號＋買賣對回；偵測到的股數變動在買賣紀錄找不到才補「⚠ 買賣紀錄缺」列）；加 `--full` 連同 Dashboard/04/05/13/14/安全指數/規則檢查等分頁的公式快取與模板文字一起刷新（「**更新所有分頁**」＝ `update --yes --full`）；Drive API 就地覆蓋、檔案 ID 不變；`update`/`--yes`/`--dry-run`/`--full`；另提供 `delete_stock_rows()` 供**全出清**整列刪除（自動位移全檔跨表引用，2026-10-01 抽成正式函式）；需 token 含 Drive 權限，細節見 memory |
| `lev2_balance.py` | 阿良「正二人生資產負債表」計算引擎（純計算）：三桶（原型β1／正二β2／防守β0＝現金＋債券）、本金槓桿（只計信貸）、總曝險、生活費倍數→建議配置代號（703…073）、5 年預期報酬、00631L 跌幅加碼梯；原本 `--full` 時由 `update_wealth_os.py` 整張重建「07_阿良資產負債表」，**2026-09-16 起以 `LEV2BAL_ENABLED = False` 停用**（07 改回手動範本，D9 引用 `04_持股總表` 合計），計算引擎保留可 `--xlsm` 離線試算。參數讀 `12_設定` B22~B32＋D2:G10 對照表，缺格只警告跳過；`--xlsm <本機檔>` 可離線印報表 |
| `stock_notify.py` / `stock_alert.py` / `stock_alert_v2.py` / `stock_notify_gmail.py` / `youtube_notify.py` | LINE/Gmail 通知類，實際跑在 `stock-notify` repo 的 GitHub Actions（見上方同步規則），金鑰走環境變數。⚠ **`youtube_notify.py` [2026-11-08 起]** 抓取改為「頻道 feed ＋上傳清單」**兩個端點各重試 4 次**，全失敗才 `exit 1` 讓 workflow **亮紅燈**（舊版吞掉例外 → 兩個月有一半執行其實在抓取失敗，而 Actions 全綠）；判斷新片改用 **videoId 去重**（已推播清單由 workflow 存回 repo），**不再用「最近 N 小時」時間窗**——舊版早班固定失敗、而該頻道都在台灣清晨上片，等於**有新片也整部漏掉且不留痕跡**。推播失敗不登記、同樣亮紅燈，下一班補推。**[2026-11-14]** 早班 404 是**整段時間壞**（5 分鐘 8 次全 404），重試救不回 → 加第三來源**頻道影片頁**（`/videos` 的 `ytInitialData`），三者皆失敗才紅燈；手動觸發 `force_html` 可單獨驗證備援。⚠ **RSS 不含會員專屬影片**（該頻道 2026-11 起新片多為會員專屬），影片頁有，以 `INCLUDE_MEMBERS_ONLY` 控制——**2026-11-14 依 Jimmy 指示設為 True（會員片也推）**，影片頁因此**每班必抓**、與 RSS 以 videoId 合併；影片頁失敗＝看不到會員片 → 能推的照推、最後 exit 1 |
| `sheets_writer.py` | 「股票買賣紀錄」分頁匯入（交割明細擷圖 → 寫入） |
| `sheet_value_guard.py` | 改公式前後的安全網：`snapshot`/`diff` 比對計算值 |
| `trade_entry_server.py` / `trade_entry_appscript.gs` | 買進紀錄輸入網頁（localhost:8765）與 Apps Script 後端橋接 |
| `etf_ex_dividend_calendar.py` | ETF＋上市個股 除息日／發放日同步 Google 日曆（個股 2026-10-25 起）：`sync`（Service Account 全自動，排程用）／`check`+`mark`（本機無 SA 時，搭配 Calendar MCP 手動建） |
| `since_date_pnl.py` | 「**7/3 起加碼損益**」每日結算（2026-10-04 起隨 `wealth_sync.yml` 每個交易日跑）：讀「股票買賣紀錄」依「股票分割」換算後逐代號 FIFO，對起算日（`SINCE`，含）後買進的批次算已實現＋未實現（以結算日收盤價、扣假設賣出的手續費 0.1425%×6 折與證交稅 ETF 0.1%／個股 0.3%）＋期間配息（上市 TWT49U、上櫃櫃買 exDailyQ）；整張重寫「股價試算」分頁 `加碼損益_0703`（右側 M:P 為每日走勢、由新到舊、同日覆寫），並以 `--line-file` 輸出一行摘要；`--dry-run`／`--date`。**金額屬個人資料，刻意不發佈到公開 GitHub Pages**。[2026-10-21 起] `--html PATH` 產完整自足報告（含 charset、`@media print` A4 樣式）、`--since`／`--until` 另算任一波加碼（**只能搭配 `--dry-run`**，分頁走勢是 7/3 起不設結束日那組）；dry-run 的 `--line-file` 以「前一交易日收盤重算同一波再相減」算較前日；結算日非交易日會先退回最近交易日。**目前追蹤兩波、互不重疊**：7/3～10/16（`--until 2026-10-16`）與 10/20～11/25（`--since 2026-10-20 --until 2026-11-25`，2026-12-03 Jimmy 指定結束日；11/26 起的買進不屬於任何一波，只計入「加碼損益_0703」）；**10/19 兩筆 00631L 依 Jimmy 指示不計入任何一波**。報告檔名一律 `investment_since_*_report.html/.pdf`（`.gitignore` 靠這個樣式擋住） |
| `drive_report_sync.py` / `html_to_pdf.py` | 加碼損益報告同步 Google 雲端硬碟（2026-10-19 起）：`create`（**本機**以本人帳號建檔並分享給 SA；`--no-share` 一次性上傳不分享）／`update <檔案ID>`（排程用 SA 就地覆蓋，ID 不變）。⚠ **SA 沒有儲存空間、不能自己建檔**。`html_to_pdf.py` 以無頭瀏覽器列印成 PDF（雲端排程用 runner 內建 Chrome，`pip install playwright` 不下載瀏覽器；本機用 Playwright Chromium），頁面沒寫 `@page` 時預設 A4＋頁邊距。雲端硬碟不會把 HTML 當網頁顯示，**要看請開 PDF**。排程每個交易日覆蓋兩波各一份 HTML＋PDF（檔案 ID 寫在 `wealth_sync.yml`） |
| `patch_asset_history.py` | 「16_資產歷史」補登／更正指定日期（寫完一併依買賣紀錄重寫 I 欄淨投入）（`rows.json`：`{"YYYY/MM/DD": [總市值, 成本]}`），沿用 `surgical_write`／`_update_history`（2026-10-09 起依日期排序插入，補過去日期會落在正確位置）＋`full_refresh` 重建 02_每日漲跌；預設只預覽並驗證日期順序，`--yes` 才上傳 |
| `cathay_since_pnl.py` | 「**國泰 6/8 起報酬**」（2026-10-09 起隨 `wealth_sync.yml` 每個交易日跑，排在國泰漲跌之後、該步成功才跑）：讀雲端 xlsm 的 `03_國泰漲跌` 每日表，算淨損益（期末−基準−淨投入，與單日損益加總雙向驗算）、簡單／Modified Dietz／TWR 三種報酬、各月貢獻、資金投入與單日極值；`--sheet` 整張重寫「股價試算」分頁 `國泰報酬_0608`（M:P 每日走勢、由新到舊、同日覆寫）、`--line-file` 併入每日 LINE 第三行、`--expect-date` 防呆（xlsm 最新日期不是今天就中止不寫）、`--no-files` 不產報告。本機不帶參數則產 Markdown＋HTML 報告（不進版控）；含帳戶金額的人工註記放 `cathay_report_notes.json`（不進版控，缺檔照常產出）。⚠ 帳戶市值口徑、**未扣假設賣出成本**，與「加碼損益_0703」口徑不同、不可直接相加 |
| `loan_funding.py` | 「**資金來源**」信貸投入與報酬覆蓋追蹤（2026-10-11 起隨 `wealth_sync.yml` 每個交易日跑，排在「同步股價」之後）：等額本息攤還表（**以設定檔月付為準，不自套公式**；不自洽會印殘額警告）算累計利息／本金／餘額，投資報酬以逐日報酬率歸屬到信貸投入金額，寫「股價試算」的 `資金來源` 分頁。給兩種檢驗：**vs 累計利息**（划不划算，利息才是真實成本）與 **vs 累計月付**（現金流）。⚠ **歸因假設影響極大**：依「撥款後實際淨投入逐筆建批、每批各自從投入日起算」，而非「撥款日全額進場」（同一期間歸屬損益差距達六位數，結論從「未覆蓋」翻成「覆蓋近十倍」）；假設是「信貸的錢先被花掉」，已寫進分頁口徑說明。設定走 `loan_config.json`（**含個人財務數字、不進版控**）或 secret `LOAN_CONFIG_JSON`；`--skip-if-no-config` 缺設定時 exit 0 不拖垮排程。**只追蹤信貸，房貸為自住房與投資無關**。[2026-10-13 起] 另算**信貸負債比率**＝信貸餘額 ÷ 投資淨資產（分母＝主帳戶市值＋現金＋複委託台幣市值−信貸餘額；自住房與房貸不計入），對 `12_設定` B33／B34 的 `debt_max`／`debt_warn` 門檻（2026-10-13 Jimmy 定為 **0.4／0.3**——把 EP132 的「合理上限 30%」當保守線、「40% 以上效果就爛」當上限；清空則退回同值預設，出自 A8 阿吧 EP132）判定，寫進分頁（[2026-10-21 起依 Jimmy 指示**不再推 LINE**，`loan_line.txt` 照產但不讀）；`overseas_twd()` 另讀「複委託」分頁（該帳戶未併入 16_資產歷史，不另讀會低估比率），讀不到只標示不完整 |
| `overseas_sync.py` | 「**複委託**」海外帳戶追蹤（2026-10-12 起隨 `wealth_sync.yml` 每個交易日跑）：持股人工維護於「股價試算／複委託持股」（`--init` 建範本；欄位 代號/名稱/股數/買進均價/幣別/買進日/備註），yfinance 抓收盤＋`TWD=X` 匯率，寫 `複委託` 分頁。**原幣與台幣雙口徑分開列**（原幣＝真實投資績效、台幣另含匯率變動，不可混談）；報價或匯率抓不到就留白並列警告，不用舊值硬湊。`--skip-if-empty` 無持股時 exit 0。⚠ **美股收盤在台灣凌晨，14:30 排程抓到的是前一個美股交易日收盤**，每列標報價日。⚠ **尚未併入 `16_資產歷史`／`05_ETF分析`**，總資產與曝險比例不含此帳戶 |
| `publish_projects.py` | 排程跑完把執行結果寫進 `yaojing277/projects` 的 `runlog.json`（同交易日重跑覆蓋、留 90 天），並同步 `projects.html`/`index.html`/兩份 devlog/`schedule_runlog.html`；需 secret `PAGES_PAT` |
| `line_push.py` | 「**傳 LINE 給我**」共用推播（2026-12-09 起，skill `.claude/skills/line-push`）：CLI `"訊息"`／stdin `-`／`--dry-run`／`--check`（只驗 token）／`--quota`（本月則數，免費 200 則）；模組 `from line_push import push`，失敗拋 `LinePushError`。金鑰：環境變數 → 同目錄 `line_secrets.json` → router-traffic 副本。**新腳本要推 LINE 一律用它，不要再寫一套** |
| `check_reminders.py` | 日期到期提醒（讀 `reminders.json`，需環境變數 `LINE_TOKEN`/`LINE_USER_ID`） |
| `notes_audio_digest.py` | 「**備忘錄錄音整理**」把「備忘錄」(Notes.app) 裡**內文只有錄音**的備忘錄補上 AI 標題／摘要／逐字稿並集中搬到同一資料夾：七階段可中斷續跑（`scan`／`export`／`transcribe`／`summarize`／`preview`／`apply --yes`／`move --yes`，另有 `status`），狀態與產出落在 `.notes_audio_cache/`（**私人錄音與逐字稿，不進版控**）。標題格式**日期在前**（`2026-10-07 16:10 主題`，資料夾按標題排序仍是時間順序）；**沒偵測到語音的直接刪除**（Jimmy 2026-10-13 指示，進「最近刪除」）。轉錄預設 `mlx-whisper`＋`large-v3-turbo`（GPU、**全本機**，約 9.5 倍速；沒裝則退回 faster-whisper CPU），摘要送 claude CLI（雲端）。⚠ **只有錄音的備忘錄 body 不含附件**，用 AppleScript `set body` 寫回會把錄音洗掉（2026-10-13 實測）——`apply` 改用 `notes_ax_insert.swift`（輔助使用 API）只把文字插到錄音前面，寫完驗證附件數與標題；執行期間備忘錄視窗會逐則切換，**勿操作備忘錄**，且**螢幕鎖定時無法寫入**。⚠ **AppleScript `save attachment`／介面「儲存附件」拿到的常只是片段**（實測 1:06:54 的錄音只拿到 56 秒，93 則中 15 則中招）——`export` 改為直接讀備忘錄資料庫的子附件取完整檔，需「**完全取用磁碟**」權限，且要加在**實際執行的程式**上（由 Claude 執行時是 `~/Library/Application Support/Claude/claude-code/<版本>/<雜湊>/claude.app`，不是 `/Applications/Claude.app`；路徑含版本號，更新後失效）。⚠ 寫入時偶發多出「音訊・0 秒」空卡片（成因未明，87 則中 1 則），腳本會在標題最前面加「⚠有空卡片」註記、不中斷。⚠ `scan` 會覆寫 `manifest.json`，批次進行中勿重跑 |
| `price_audit.py` | 「**驗價格**」以 TWSE／TPEx 官方當日**最高／最低價**檢驗「股票買賣紀錄」每一筆成交價是否可能成交：`--code`／`--since`／`--tol`（預設 0.3%，用來吸收盤中零股與整股的區間差）。**記帳流程的第 0 步**（寫完買賣紀錄、還沒併入快照之前）。⚠ 成交價打錯是**其他檢查全部抓不到**的一類錯誤——手續費公式會自洽、合法跳動價位也過、股數護欄更抓不到，但一筆就可能差上千元。首次執行即抓到 00878 列315（21.19→22.19）與 00919 列360（23.25 落在同日 00878 的區間）|
| `rebuild_cost_basis.py` | 「**重算成本**」依「股票買賣紀錄」重建持有成本，校正 `Jimmy_YYMMDD` 快照的 B 欄買進價：`check`（只比對）／`apply --yes`（寫回）。**記帳流程的第三步**：寫買賣紀錄 → 併入快照股數 → 跑這支 → 「更新所有分頁」。口徑＝Σ 買進應收付(含手續費)，賣出以**先進先出**扣除（`COST_METHOD="fifo"`，**2026-11-20 起**，與元大 App 持有成本同口徑；取代 2026-09-29 的加權平均決定，鴻海部分賣出後重建值與 App 逐元相同），分割前股數依「股票分割」換算。⚠ 口徑切換造成的大差異會被 5% 護欄擋下（那是對的），**不可放寬**——改依 App 持有成本人工寫入。無法重建的標的（凱基金等）部分賣出後一律取 App 持有成本。⚠ 三道護欄缺一不可：**股數對不上就跳過**（買賣紀錄只涵蓋 2025-06 後，硬套會把成本改到大錯）、**`_刪` 字尾的作廢列排除**、**差異超過 5% 就跳過**（擋下員工認股這種成本口徑不同的標的）|
| `cash_balance.py` | 「**更新現金**」（2026-11-30 起）：各帳戶現金餘額存「股價試算／`現金明細`」分頁（由新到舊、每次整批保留；欄位 記錄日／帳戶／餘額／餘額日期／備註，每批末列為合計），`push` 把**最新一批合計**寫進 xlsm `12_設定` **B6**（現金）並更新 **B20**（資料更新日）。`record --date YYYY/MM/DD [--expect-total 畫面合計] [--replace] 帳戶=餘額[@MM/DD]…`／`push`（預覽）／`push --yes`／`show`。寫完要跑「更新所有分頁」`--date <最新交易日>` 與 `loan_funding.py`（B6 被 Dashboard、`05` B13、`09_壓力測試`、`16_資產歷史` 淨資產、信貸負債比率分母引用）。⚠ `--expect-total` 對不上就不寫（防漏打帳戶）；**餘額日期早於記錄日 30 天以上標 ⚠**——總數混了舊資料不會報錯。⚠ 試算表的日期欄寫入後是日期序列，讀取一律用 `FORMATTED_VALUE` |
| `backup_private.sh` | 「**備份私密設定**」把不進版控、又無法重新產生的檔案同步到 `yaojing277/dotfiles`（Private）的 `jimmy_scripts_private/`：`cathay_report_notes.json`（人工註記，**救不回**）、`loan_config.json`、`line_secrets.json`、`yt_queue_secrets.json`（摘要佇列的 `/exec` 網址與密鑰，**重新部署會換網址**＝救不回，手機捷徑得跟著改）。預覽／`--push`，冪等（資料檔沒變就不提交）。⚠ **2026-12-20 前這道防呆是死碼**：README 帶時間戳又和資料檔一起 `add`，「沒有差異」一次也沒成立過——所以該 repo 2026-12-20 以前的提交歷史記的是「跑過幾次」而非「設定變動幾次」，**不要拿它查某份設定上次何時修改**。⚠ **憑證刻意不備份**（`gh_pat`／`credentials.json`／`token.json` 都能重新產生，不該進 git） |
| `auth_sheets.py` / `reauth_sheets.py` | Google Sheets OAuth 授權／重授權（token 約 7 天過期）；`reauth_sheets.py --drive` 可加授 Google Drive 權限。**2026-11-05 起本機主要走 Service Account、OAuth 只是備援**，一般記帳不會再撞到過期（見重要慣例） |

常用指令：
```bash
cd jimmy_scripts
python3 update_close_price.py inspect            # 看現況、標出缺值列
python3 update_close_price.py fill-row --rows 25  # 補整列（新股票）
python3 update_close_price.py audit               # 全表健檢
python3 update_stock_price.py update --dry-run    # 「更新股價」先預覽（快照＋滾動）
python3 update_stock_price.py update              # 預覽後確認寫入
python3 update_wealth_os.py update --dry-run      # 「更新 Wealth OS」先預覽（同步雲端 xlsm）
python3 update_wealth_os.py update                # 預覽後確認就地更新雲端 V4.4
python3 sheets_writer.py inspect                  # 看「股票買賣紀錄」結構
python3 sheets_writer.py write                    # 依 ROWS 寫入（先預覽再輸入 yes）
python3 trade_entry_server.py                     # 開 http://localhost:8765
python3 check_reminders.py                        # 需先 export LINE_TOKEN / LINE_USER_ID
```

Python 依賴（無 requirements.txt，需要時手動裝）：
```bash
pip3 install --upgrade google-api-python-client google-auth-httplib2 google-auth-oauthlib requests yfinance beautifulsoup4
```

### 靜態網頁小工具（產出後部署 GitHub Pages）

> **GitHub PAT（2026-08-30 起）**：`deploy_*.sh`（539／lev2／translate／yt_summaries）不再寫死 token，
> 改由 `jimmy_scripts/_load_pat.sh` 解析——優先讀環境變數 `GH_PAT`，其次 `~/.config/gh_pat`（單行、`chmod 600`）。
> 舊的內嵌 PAT（`ghp_AAn4…`）因明文進公開 repo `jimmy-agent` 的 `deploy_539.sh` 而被 GitHub secret scanning 自動撤銷；
> 三個本機 repo（`jimmy-agent`／`stock-notify`／`mouse-side-key`）的 `.git/config` remote 仍內嵌同組舊 PAT，
> **換新 PAT 時要一併 `git remote set-url` 更新**。新 token 絕不寫進任何被追蹤的檔案。
>
> **部署共用 `_deploy_git.sh`（2026-12-19 起，五支 `deploy_*.sh` 都用）**：`deploy_prepare <名稱> <owner/repo>` → 複製檔案 → `deploy_push "<訊息>"`。
> - 工作複本放 **`~/Library/Caches/jimmy-deploy/<名稱>/`**，不再放 `/tmp`——macOS 依時間清 `/tmp` 會刪掉 `.git/HEAD`／`config` 卻留下目錄
>   （11/13 projects、12/19 yt-summaries 各踩一次；11/13 只修了那一支，判斷鐵律 6）。
> - 複本一律 `fetch`＋`reset --hard` 成遠端 main（**不 pull 合併**；projects repo 另有排程寫 `runlog.json`），同步失敗就整個重新 clone。
> - git 錯誤**不再被 `| grep -v token || true` 吞掉**：推完以 `ls-remote` 確認遠端 main＝本機 HEAD，不符就 exit 1（判斷鐵律 4、5）。
>   舊版推送失敗照樣印「✓ 完成」回傳 0，`yt_queue_watch` 等呼叫端的「部署失敗」分支等於死碼。
> - 複本的 `.git/config` 不含 token（clone 後換成不含 token 的網址）、輸出一律遮 token、`GIT_TERMINAL_PROMPT=0`（PAT 失效時直接報錯，不卡在問帳密）。

| 專案 | 產出流程 |
|---|---|
| 今彩539分析 | `lottery_539_scraper.py` → `analyze_539.py` → `generate_539_html.py` → `deploy_539.sh`；部署於 `yaojing277.github.io/lotto539` |
| 中越翻譯 | `translate_zh_vi.html`（單一自足 HTML：Google gtx 端點＋MyMemory 備援、自動偵測方向、TTS 朗讀）→ `deploy_translate.sh`；部署於 `yaojing277.github.io/zh-vi-translate`（repo `yaojing277/zh-vi-translate`） |
| 象棋麻將 | `chess_mahjong.html`（單機）／`chess_mahjong_firebase.html`（多人，Firebase）／`chess_mahjong_ai.html`；`chess_mahjong_server/`（Node + Express + Socket.io，`npm start`）為另一組多人連線嘗試 |
| 族群漲跌幅圖表 | `stock_sector_chart.html` 模板，抓資料後用 Playwright 截圖成 PNG |
| ETF 報酬比較圖卡 | `00631L_vs_0050_returns.html` / `_light.html` + PNG + `ETF_annual_returns.csv` |
| 每日跌幅分布查詢 | **手機版（主）**：https://yaojing277.github.io/projects/drop/ ——`drop_stats_publish.py daily` 隨 `wealth_sync.yml` 每個交易日抓證交所全市場收盤行情（MI_INDEX，一次＝全市場一天）重建當月月檔 `drop/data/YYYY-MM.json`＋`meta.json`，`drop_stats_web.html` 在瀏覽器端計算（電腦不必開）；漲跌幅用官方參考價（一般日＝漲跌價差、除息日 X＝TWT49U 除權息參考價），分割自動正確；目前只收上市。回補：`build --from YYYY-MM` 後 `publish`。**本機版**：`drop_stats_card.py <代號>`（CLI 產 HTML/PNG）、`drop_stats_server.py`（localhost:8766） |
| `projects.html` | 專案總覽頁；說「更新專案總覽」時需同步更新這裡＋本檔案（見 memory）。`deploy_projects.sh` 一鍵部署至 `yaojing277.github.io/projects`（repo `yaojing277/projects`，2026-09-03 建立）：另存一份 `index.html` 當首頁，並一併帶上頁內相對連結的檔案（兩份 devlog、ETF 報酬圖卡、族群圖表、`yt_summaries/`）；**改完 `projects.html` 或兩份 devlog 後要跑這支才會反映到線上**（2026-09-03 起每個交易日排程也會自動同步這幾份，本機跑只是想立刻生效時用） |
| YouTube 影片 AI 摘要 | `yt_summary.py <網址>`：字幕（youtube-transcript-api，zh-TW 優先）→ claude CLI `-p`（自動尋找桌面版 App 內建執行檔）→ 深色 HTML 摘要頁＋`yt_summaries/index.html` 摘要庫；無字幕自動 fallback **yt-dlp＋faster-whisper 本地轉錄**（`--whisper-model` 可調）；字幕／轉錄結果快取於 `.yt_transcript_cache/`（摘要失敗重跑免再轉錄一次，該目錄不會被 deploy 推上 GitHub）；**首次使用需先讓 claude CLI /login 一次**。**oEmbed 會間歇回 401**（與影片無關），`scrape_meta()` 自動改從觀看頁 `videoDetails` 取標題／頻道當備援（2026-10-13 起）——還原轉義要用 `json.loads`，用 `unicode_escape` 中文會變亂碼；且須鎖在 `videoDetails` 區塊內抓，整頁有多個 `"title"`。`yt_auto_summary.py`：三頻道（阿良的正二人生／槓桿人生／卡哇KAWA）RSS 新片自動摘要→部署→LINE 推短版（狀態記 `yt_auto_state.json`，首次執行只登記、`--backfill N` 回補；LINE 金鑰讀環境變數或 `line_secrets.json`）。`yt_channel_summary.py <頻道網址>`：**整頻道批次補完**（yt-dlp 取清單 → 逐部摘要 → 中途部署；已在摘要庫的自動跳過＝斷點續跑）。`--daily-limit`（預設 12）分多天跑、`--pause`（預設 45）、`--retry-failed` 重試失敗清單（狀態記 `.yt_channel_state.json`，不進版控）。**起跑前預檢會真的抓一部字幕內容**，被擋就整輪不啟動。[2026-12-13] 槓桿人生 79 部已全數補完（#51～#59），摘要庫共 **91 部**。**索引排序＝頻道分組（最新影片較新的頻道在上）→ 影片上架日新到舊 → 同日集數大的在上**（2026-12-13 Jimmy 指定，取代集數由小到大；⚠ `summaries.json` 的 `date` 是**摘要日**、不能拿來排新舊，上架日取自 `boox_push` 的快取、查不到退回摘要日）。卡片 EP 標籤用的集數抽取（`parse_ep_number` 吃 `#47｜`／`EP.64`／`EP3`／`EP20精華` 四種；⚠ `#` 規則**只認標題開頭**，標題尾端的 `#台股` 這類標籤也含數字，整段搜尋會抓到標籤；EP 規則要排在 `#` 之前）。`CHANNEL_PAGES` 每加一行就多一個**頻道專屬庫**頁（目前四個），另有 **`其它`（`other.html`，2026-12-20 起）＝補集**——判定是「`channel` 不在 `CHANNEL_PAGES` 裡」，所以把某頻道升格成專屬頁只要加那一行，**不可以另外維護一份「其它收哪些頻道」的清單**。頁面清單與總館入口都讀 `index_pages()` 這個單一來源（分開寫會出現「入口連到沒產生的頁」或「頁面產生了卻沒有入口」，兩種都不報錯）；排序與卡片沿用共用函式；⚠ key 必須與 `summaries.json` 的 `channel` 字串完全相符，不符時那頁**安靜地不產生、不報錯**。⚠ `docs/guides.html` 頂端另有一份**手寫**的專屬庫連結列，`CHANNEL_PAGES` 新增頻道時要一併加，否則新頁在說明總覽沒有入口。`deploy_yt_summaries.sh` 一鍵部署摘要庫至 `yaojing277.github.io/yt-summaries`（repo 不存在自動建立）——推完會自己向 GitHub 確認遠端 main 已是本機那一版，失敗就 exit 1（見 PAT 段的 `_deploy_git.sh`）。 |

### 手機摘要佇列（手機丟網址 → Mac 自己做摘要）

**路徑**：iOS 捷徑 →（Apps Script 小後端）→「股價試算／`摘要佇列`」分頁 → Mac 每 5 分鐘取件 → 摘要 → 部署 → LINE 回報 → 寫一列到 xlsm 的 `00_摘要紀錄`。

| 元件 | 角色 |
|---|---|
| `yt_queue_appscript.gs` | 捷徑打的小後端：驗密鑰 → 追加一列到 `摘要佇列`，**不讀也不改其他分頁**。部署為網頁應用程式（執行身分「我」、存取權「任何人」——捷徑沒有登入狀態）。⚠ **`/exec` 網址與 SECRET 不可進本 repo**（Public）：記進 `yt_queue_secrets.json`（`.gitignore` 已擋，格式見 `.gs` 檔頭），由 `backup_private.sh` 帶去私人 dotfiles。**Mac 端用不到這兩個值**（取件走 SA），它們只給手機捷徑用 |
| `yt_queue_watch.py` | 取件：`init`／`add <網址>`／`run [--limit 3] [--dry-run]`／`show`。狀態 空白/待處理 → 處理中 → 完成\|失敗 |
| `hs_yt_queue.lua` | 常駐（Hammerspoon，symlink 到 `~/.hammerspoon/`）：每 5 分鐘取件、**⌃⌥⌘Y 立即取件**，並看守本機閱讀站。日誌 `~/Library/Logs/yt_queue_watch.log` |
| `yt_summary_log.py` | 寫 xlsm 的 `00_摘要紀錄` 分頁（`init`／`show`／`log`）。欄位：時間／來源／影片網址／標題／頻道／狀態／字幕來源／摘要頁／備註，由新到舊、留 500 列 |
| `yt_serve.py` | **本機閱讀站**（`http://127.0.0.1:8767/`）：公開摘要＋會員摘要合成一份索引（會員片標 🔒）。只開放 `/pub/`、`/priv/` 兩個前綴 |

- ⚠⚠ **「要人處理」的錯誤絕不可標成失敗**：失敗＝已處理，人修好之後那一筆**永遠不會補跑**。
  目前這一類有三種——**claude 用量用罄**、**CLI 未登入／OAuth 過期**、**找不到 CLI（環境問題）**，
  一律走「退回待處理 ＋ 整輪收工 ＋ 推 LINE」。`_needs_login()` 就是這道分類，**日後再加成員要回頭確認掉進哪一格**。
- ⚠ **常駐方式必須是 Hammerspoon，不能用 launchd**：launchd 叫起的程序受 TCC 限制讀不到 `~/Downloads`，
  而摘要必須在 repo 裡跑（要寫 `yt_summaries/`、要呼叫 deploy）。
- ⚠ **路徑一律自己補齊，不指望環境**：`hs.task` 給的 PATH 很精簡，而 `zsh -lc`（登入但非互動）**不讀 `.zshrc`**
  ——工具路徑正寫在那裡，於是「從終端機跑得起來、從常駐程式跑不起來」。
  ⚠ 反面也踩過：**加寬 PATH 會換掉解譯器**（`python3` 跑到 Homebrew 那支而 `requests` 只裝在 `/usr/bin/python3`）。
  **解譯器寫絕對路徑，加寬的 PATH 只用來找外部工具。**
- ⚠ **看守不可用「進程在不在」判斷服務活著**——卡死的進程照樣在進程表裡。`serveAlive()` 真的發一個 `/healthz` 請求。
- ⚠ **批次與取件不要同時跑**：兩邊都會呼叫 `deploy_yt_summaries.sh`，同時 `git push` 可能撞車，
  而失敗的那邊會被標成「失敗」＝已處理。跑長批次前先 `m.timer:stop()`，跑完 `m.timer:start()`。
- ⚠ **Mac 沒開機就不會取件**，佇列會留著、開機後 Hammerspoon 載入時補跑。

#### 會員影片（`--cookies`）

`yt_summary.py "<網址>" --cookies ~/youtube_cookies.txt`：cookie 由 **Jimmy 自己從瀏覽器匯出**（Netscape 格式），
字幕 API 走帶 cookie 的 session、yt-dlp 走 `cookiefile`，標題／頻道改由 yt-dlp 取（會員影片 oEmbed 與觀看頁都只拿到 video id）。

- 🔒 **產出落在 `.yt_private_summaries/`，不寫 `summaries.json`、不部署**。付費牆後的內容若只靠「記得別部署」，
  總有一天會跑一次部署就推上去，**而那時候版本歷史已經救不回來**——所以做成程式行為。連索引檔都刻意不存在。
- ⚠ **cookie 過期的症狀是「影片不存在或無法存取」**，與影片真的下架長得一模一樣。
  `cookie_session()` 先驗檔案存在、再驗格式，最後檢查有沒有登入用的 cookie，沒有就警告「可能不是登入狀態的匯出檔」。
- ⚠ 會員影片常**沒有字幕軌** → 多半走 Whisper 本地轉錄。
- `.gitignore` 已擋 `jimmy_scripts/.yt_private_summaries/` 與 `*cookies*.txt`。

### 其他獨立小專案

`HelloWorld`（C#/.NET 練習專案；`HelloMaui` 已於 2026-10-06 由 Jimmy 刪除）、`BetterDisplay`（macOS 工具安裝檔）（`AudioTabHighlighter` Safari 擴充已於 2026-10-06 停止開發並移出版控）——彼此獨立、非主線自動化工作，不互相依賴。

`router_traffic.py`（2026-12-09）：**家用網路每日／每月流量統計＋月上限 LINE 提醒**。
家用路由器（Hitron）的 `/data/getSysInfo.asp` **免登入**回 JSON，`WRecPkt`／`WSendPkt` 是 WAN 收／送的**開機以來累計值**
（`"352.10M Bytes"` 這種字串，不認得的單位一律 exit 1、不記成 0）。launchd（`com.jimmy.routertraffic.plist`，每 5 分鐘＋`RunAtLoad`）
取樣後以相鄰差值累加，順帶重產圖表網頁 `report.html` 並檢查月門檻。指令：`sample`／`daily`／`monthly`／`status`／`html`／`alert --dry-run`／`test-line`／`set-home`。
- **跟 wealth-sync 一樣必須裝到 `~/Library/Application Support/router-traffic/`**（TCC 擋 `~/Downloads`）；樣本、`config.json`、
  `alert_state.json`、`presence.json`、`line_secrets.json`（主檔在 `jimmy_scripts/`，複製一份過去）都放那裡、不進版控。
  改完 `router_traffic.py` 或 `router_traffic_report.html` 要重跑 plist 檔頭的安裝指令。
- **月上限**：`config.json` 的 `monthly_cap_gb`（100）／`alert_start_gb`（95）／`alert_step_gb`（1）／`cycle_start_day`（1＝自然月）／
  `adjust_gb`（某月取樣前已用量，從 ISP 補）／`alert_start_by_month`（只改某月的提醒起點，例 `{"2026-12": 85}`；沒列的月份自動回到 `alert_start_gb`，**不必月初再改回來**）。到 95 推一則、之後每跨 1 GB 再推，**推播成功才登記**、失敗下次取樣重試；一次跨多級只推一則。
  GB 一律 **10⁹**（ISP 慣例，比 1024³ 早觸發＝偏安全）；路由器字串的「M」仍以 1024² 解析（無從外部驗證）。
- ⚠ **重開機以「uptime 變小」判定，不是「累計值變小」**：後者也可能是 32 位元計數器繞回（尚未實測到 4 GB）。兩種都只計新累計值並標「可能少算」——繞回前的量不猜。
- ⚠ **只在家用網路取樣**：macOS 把 Wi-Fi 名稱遮成 `<redacted>`（`networksetup`／`ipconfig getsummary`／`system_profiler` 皆然，launchd 下同），
  改認**路由器本身**：回應的序號要在 `config.json` 的 `home_routers`（`set-home` 登記，序號＋LAN MAC，**刻意不寫在本檔**）。
  別台路由器／閘道 MAC 不符／沒有預設路由 → 安靜暫停（只在切換時記一行日誌）；**閘道是自家路由器卻抓不到 → exit 1**；沒登記任何家用路由器 → exit 1。
  離家期間家裡其他裝置的流量不會漏（回家第一筆差值涵蓋），除非期間路由器重開。
- 日誌 `~/Library/Logs/router_traffic.log`；網頁頂端會顯示「暫停取樣（不在家）」、「沒有 LINE 金鑰」、「上次提醒失敗」三種狀態。

`tv_cast.py`（2026-11-27）：以 DLNA 控制區網的 BenQ 智慧電視（推圖片／影片、播放控制、音量），
電視 IP 不寫死、預設 SSDP 搜尋（可 `--host`／`TV_HOST`）。⚠ 成功判準是**電視有沒有來抓檔**，不是 SOAP 200。
**觸發語「電視播放：<影片網址>」**＝直接背景執行 `tv_cast.py yt "<網址>"`，不再詢問；終端機短指令 `tv`（`~/.local/bin/tv` 轉呼叫，不給網址讀剪貼簿）。
**看網路影片（不限 YouTube）**：`tv_cast.py yt ["網址"] [--volume N]`（2026-12-13；不給網址讀剪貼簿）以 yt-dlp 下載 ≤1080p → `tv_ready()` 檢查，非 8-bit H.264＋AAC/MP3 就用 ffmpeg 轉檔 → 以片名存到 `~/Downloads/Temp`（`--keep <資料夾>` 改存別處、`--no-keep` 播完刪除；同名加序號、不覆蓋）→ 推送。`tv push 檔名`（不含 `/`）＝到 `~/Downloads/Temp` 找、副檔名可省；含 `/` 才當路徑。`push`／`yt` 供檔期間皆以 `caffeinate` 防閒置睡眠（闔上螢幕仍會睡）。
📌 **快轉／倒轉由 Mac 送 DLNA `Seek`**（遙控器按鍵只有電視收得到，無法改綁）：播放中的終端機按 →／←（5 秒）、↑／↓（5 分鐘）、空白鍵暫停；或 `tv ff [秒]`／`tv rw [秒]`／`tv seek 1:05:30`。
📱 **手機遙控網頁**（`tv_remote.html`，埠 8770）播放期間自動開啟、播完關閉；`tv remote` 顯示 QR 碼。網址含固定金鑰（`~/.config/tv_remote_key`，**刻意不寫在本檔**；刪掉該檔即換新）。
⚠ **分段式 MP4（fMP4）跳轉一次就永久卡在 `TRANSITIONING`**，之後 Pause／Play 都回成功卻被丟掉、只剩 Stop 有效（2026-12-13 同內容兩種封裝對照實測）。推送前由 `defrag()` 重新封裝；切換期間的指令一律走 `control()` 等就緒再送，等不到就報錯。
⚠ **暫停時 `GetPositionInfo` 的位置與總長都回 0**（跳轉仍有效），一律走 `position()`，它會改用最後一次有效值。
⚠ **音量控制不可靠**：`SetVolume` 回成功但 `GetVolume` 永遠回 0（2026-12-13 Jimmy 確認當時其實有聲音＝讀數是假的；`SetVolume` 是否真的生效未驗證）；以實際聲音或遙控器為準。YouTube 下載偶發 403，`yt` 會自動重試（共 3 次）。
📌 電視抓檔流量遠大於檔案（實測 40 MB 送出 12~25 倍，約 25~65 Mbps）是它大量中斷請求所致，播放順暢、流量不隨時間累積；明細在 `~/Library/Logs/tv_cast_fetch.log`，**長片未實測**。
⚠ 播放中換網址會回 `Transport locked`，須先 Stop、等狀態離開 PLAYING 再設。開關機／切訊號源 DLNA 做不到（需開 ADB）。
該機（55SY700，2016 年、Opera TV 平台、**非 Android TV**）沒有開發人員選項／ADB，無法遠端清快取或調效能。
**電視網頁開發規範見 `jimmy_scripts/tv_web/README.md`**（內建瀏覽器是偽裝成 iPad 的 Opera Presto：
只有 ES5、無 Promise／fetch；遙控器是**虛擬滑鼠游標**，不觸發 keydown、返回鍵攔不到；可視區 1280×610）。

`widget_0050/`（2026-12-21）：**iPhone 小工具（Claude App）——0050／00631L 即時市價**，主畫面各尺寸＋鎖定畫面。
以 skill `iphone-widget-builder` 製作，只提交 `widget.js`／`widget.json`／`look.json`／`replies.json`（檢查用的盤中回應）；
`check.mjs` 產生的 SVG／`index.html`／`preview.json`／`kept/` 由資料夾內 `.gitignore` 排除。改完要跑 checker 再 `publish_files` 更新同一個 artifact（slug 見 artifact 清單，**刻意不寫在本檔**）。
資料源證交所 MIS `getStockInfo.jsp`（免金鑰）。⚠ **盤中主欄位 `z` 常是 `-`，成交價在 `trade.z`／`trade.t`**——盤前做的第一版看不出這個坑；盤前無 `trade` 物件，顯示昨收。漲跌停讀 API 的 `u`／`w`，不寫死。尚未實機驗證。

`k7_connect/`（2026-12-13）：**「連線 K7」App**——點一下把 Keychron K7 藍牙鍵盤連回 Mac。改完 `main.swift` 跑 `build.sh`（產出 `docs/連線 K7.app`，不進版控；Dock 與桌面連結指向它，**勿搬動**）；日誌 `~/Library/Logs/k7_connect.log`；`--check` 只檢查、`--selftest` 會真的斷線重連。
⚠ **K7 斷線後不回應 Mac 的呼叫**（bluetoothd 記 `STATUS 704`＝page timeout），必須有人按鍵盤；**不可連續外呼**，會擋到鍵盤連進來。要根治閒置斷線＝藍牙模式長按 `Fn+S+O` 約 4 秒關閉自動休眠（較耗電）。

`boox.py`／`boox_push.py`（2026-12-12）：**BOOX Go Color 7 第二代電子閱讀器**以 Wi-Fi ADB 連線與「**推書**」。
- `boox.py find|status|connect|pair`：以 Wi-Fi **隨機 MAC**（非原廠 MAC）找 IP；裝置設定在 `~/.config/boox_device.json`（**MAC 刻意不寫在本檔**）。
- `boox_push.py yt [--limit N] [--dry-run]`／`push 檔案… [--dir]`／`status`：摘要庫轉淺色 7 吋 PDF 推到 `/sdcard/Books/YouTube摘要/<頻道>/<上架日 標題>.pdf`（2026-12-12 起依頻道分資料夾；日期＝**影片上架日**，yt-dlp 取得並快取，抓不到退回摘要日；閱讀器上的檔案修改時間也設成上架日，名稱或日期降冪＝最新在前；檔名規則變動後 `prune_stale` 只刪狀態檔記載的舊路徑），
  **以閱讀器上的 md5 對本機 md5 才登記**（`.boox_push_state.json`，不進版控）；閱讀器不在線 exit 3、不登記、下次補推。
  `yt_summary.py`／`yt_auto_summary.py` 收尾自動呼叫（`--no-boox` 關閉），推不成功只印一行。
- ⚠ BOOX 藏起原生開發者選項：ADB 開關在「應用 → 應用管理 → USB 調試模式」，只開放 USB；
  Wi-Fi 靠插線一次 `adb tcpip 5555`，**閱讀器重開機後失效**，要再插線。
- ⚠ 推送的檔案在書庫的「資料夾」檢視（儲存/Books）看得到，「書架」檢視不會自動收錄。

`MouseSideKey`（Hammerspoon lua，滑鼠側鍵視窗管理）已升格獨立專案：`jimmy_scripts/MouseSideKey/` 本身是 git repo，
推送至私人 repo `yaojing277/mouse-side-key`（remote 內嵌 PAT，與 stock-notify 同組）；另有 Google Drive zip 快照。
重裝＝clone → 雙擊 `install.command`；細節見 memory（[[reference-mousesidekey-backup]]）。
Karabiner 規則（DFM80 前側鍵 ↑→←、Targus 摺疊鍵盤停用故障的 0 鍵並以**右 ⌘ 單按代打 0**——該鍵盤 Option 位置的鍵實際送 ⌘，皆依裝置 ID）備份在該 repo 的 `karabiner_rules.json`。
⚠ **Karabiner 規則全部失效時先查背景服務**（`launchctl print system | grep pqrs` 看到 `disabled`）——
2026-12-09 實測服務被系統停用時所有規則靜默失效、不報錯，要到「系統設定 → 登入項目與延伸功能」允許背景執行。
Drive zip 快照以 OAuth `files().update` 就地覆蓋（ID 不變；Drive 連接器只能新建、會產生同名檔）。
## 操作慣例

- **名詞先查 `GLOSSARY.md`**（2026-12-22 起）：遇到新名詞或口徑爭議先查詞彙表；定案後同步更新詞彙表。
  CLAUDE.md 其他段落的舊用詞不回頭全面替換，以詞彙表的 _Avoid_ 對照。持有成本口徑的決策紀錄見 `docs/adr/`。

### 認證與憑證

- 憑證/token（`credentials.json`、`token.json`、`token.pickle`、`client_secret_*.json`、`stock-sheet-*.json`）
  為使用中金鑰，**勿誤刪或提交版本控制**。
- **本機認證以 Service Account 為主、OAuth 為備援**（2026-11-05 起）：`get_sa_creds()` 的來源是
  **環境變數 `GOOGLE_SA_JSON`（雲端）→ 本機金鑰檔**（`GOOGLE_SA_FILE` → `~/.config/wealth-os-sa.json`
  → `jimmy_scripts/stock-sheet-*.json`，多把取**修改時間最新**那把）。
  金鑰檔名含隨機碼，**刻意不寫在本檔**（這是 Public repo，寫了等於指路）；要確認是哪一份跑：
  ```bash
  python3 -c "from update_stock_price import find_sa_file; print(find_sa_file())"
  ```
  **動機**：OAuth token 約 7 天過期（錯誤字樣 `invalid_grant`），而重新授權**必須本人在瀏覽器登入**——Jimmy 不在電腦旁時整條流程會卡死。
  SA 永不過期。記帳六步全部走 SA（都匯流到 `update_stock_price.get_service()` 或 `update_wealth_os.get_creds()`）。
  **雲端行為一字未變**。
- ⚠ **SA 是另一個身份，不是本人**：資源必須先分享給它的 client_email，否則 403。
  已驗證可寫的範圍＝雲端排程跑過的那些（股價試算、V4.4 xlsm、四份報告、`yaojing277@gmail.com` 日曆）。
- **只在本機跑、從未用過 SA 的腳本刻意不改**（`update_close_price.py`、`sheets_writer.py`、
  `sheet_value_guard.py`、`trade_entry_server.py`）——它們仍走 OAuth，所以「更新 K欄」這類
  **還是會撞到 token 過期**。那是刻意把改動範圍限制在「SA 權限已驗證過」的那批。
  ⚠ `price_audit.py`／`rebuild_cost_basis.py` 原本 `from sheets_writer import get_service`，**等於偷偷走 OAuth**，
  與上面「記帳六步全部走 SA」矛盾（2026-12-08 token 過期才現形）；已改為 `from update_stock_price import get_service`。
  **新腳本取 Sheets 服務一律從 `update_stock_price` import，不要從 `sheets_writer`。**
- ⚠ **坑：不可再拿「拿得到 SA」當成「在雲端」**。`drive_report_sync.py` 的 `create` 原以
  `if get_sa_creds()` 擋雲端（SA 沒有儲存空間、不能建新檔），本機一旦也拿得到 SA，
  **那道守衛會把只能在本機跑的 create 永久鎖死**。已改為 `get_sa_creds(allow_file=False)`
  ＋`drive_service(force_oauth=True)`。
  **日後再寫「是不是無人環境」的判斷，一律用 `allow_file=False`，不要用「有沒有 SA」。**
- `etf_ex_dividend_calendar.py sync` 本機也能全自動跑（scope 是 `calendar.events`、與 `SA_SCOPES` 不同，
  所以它自己建憑證、只借用 `find_sa_file()`），不必再走 `check`/`mark` 手動路徑。

### Sheets 寫入慣例

- **純數字股票代號（0050／0056／00878…）寫入前要加 `'` 前綴**，避免被當數字吃掉前導零。
- **歷史資料表一律「日期由新到舊」**（2026-10-01 起）：`16_資產歷史`／`21_國泰資產歷史` 的
  **列2＝最新一天**，新資料插進列2、其餘整批往下推（`_renumber_row_xml`），
  跟 `02_每日漲跌`／`03_國泰漲跌` 同方向，兩邊列號固定差 23 列。
  ⚠ **程式內部仍一律用「舊到新」**（讀進來就 sort，`hist[0]`＝最早），只有「換算成列號」那一步知道儲存順序。
- **「股票買賣紀錄」C~E 均價只算分割後**：FILTER 以 `MAXIFS(股票分割!B:B, …, "<="&F#)` 取該代號最近分割日
  為下限；分割事件登記在「股價試算／`股票分割`」分頁（目前 0050／00631L／00685L），
  **日後再有分割只加一列，不改公式**。新增買進列時 C~E 要沿用含 MAXIFS 的新公式。
  ⚠⚠ **只能登記「已經發生」的分割，不可提前登記恢復交易日**：`since_date_pnl.fifo()` 的換算是
  `if t["d"] < sd: q *= ratio`——**只看「交易日 < 分割日」，不看分割發生了沒**。
  提前把未來的恢復日寫進去，該代號既有買進會**立刻被乘上比例**，而價格還是分割前的，
  於是冒出一個假的 N 倍部位。`rebuild_cost_basis` 與 C~E 的 `MAXIFS` 同一前提。
  📌 正確時機＝**恢復交易當天、對過 TWSE 參考價之後**（來源欄寫實測值，比照既有各列）。
  📌 **恢復日的排程多半早於登記**（14:30 跑完才看得到參考價），那幾天會是「舊股數 × 拆後價」的假崩跌。
  登記後依序補：快照 B/C（成本不變）→ `patch_asset_history.py` 補正中間日 → `update_wealth_os.py update --date <最新日> --yes --full`
  → 國泰有持股則改 `CATHAY_HOLDINGS` 並逐日 `update_cathay_daily.py update --date` → `since_date_pnl.py --date` 逐日
  → `cathay_since_pnl.py --sheet --date` 逐日 → `loan_funding.py`。（2026-11-19 00662 1拆5 照這個順序做過）
  ✅ `11_投資日誌` 會自己認出分割（2026-11-19 起）：**新股數＝舊股數×比例且成本不變**才算，不會補「⚠ 買賣紀錄缺」。
  分割與買賣落在同一同步區間時條件不成立 → 照舊大聲補登，要人工看。
  ✅ **配股**同樣會認（`_is_stock_dividend_change`，2026-11-19 起）：股數增加且增幅 ≤ 50%、成本不變、
  TWSE TWT49U 一年內有該代號「權／權息」。⚠ **配股不會自己出現**——系統沒有任何地方抓股票股利，
  只能靠**對券商庫存股數**發現（台新新光金 07/21 權息的 20 股漏了四個月，所有內部護欄都相符）。
  記法：快照 C 欄加股數、**成本不變**，不寫進買賣紀錄（寫成價格 0 的買進會污染均價公式、price_audit 與加碼損益）。
  事後發現時要回補 `16_資產歷史`：先確認除權日起該檔沒有買賣，再以 `patch_asset_history.py` 對除權日～前一日各列
  寫「原市值＋配股數×當日收盤」、成本不動（台新那次 82 列，已做）。
  **D／E 欄＝以「該筆交易日」往前推 180／365 天的平均買進價**（原本以 `TODAY()` 推算會讓舊列隨時間變 `#N/A`）。
  賣出列只有 B（`=TODAY()-K`），C~E 留空；少數舊列 Q 為特例公式（如上銀 `=(N-20)`），
  批次改公式時**勿一律套** `=(N-O-P)`。
- **交易事實來源＝「股價試算／股票買賣紀錄」**：`11_投資日誌` 每次同步由它整張重建，
  **要改日誌數字請改買賣紀錄**（直接改日誌下次同步會被蓋回），日誌只保留 G 原因／H 欄。
  記帳時除了併入 `Jimmy_YYMMDD` 持股，**也要把該筆寫進買賣紀錄**，否則會出現「⚠ 買賣紀錄缺」。

### 記帳流程（四步，順序不可調）

| # | 步驟 | 指令 | 為什麼在這個位置 |
|---|---|---|---|
| 0 | 寫「股票買賣紀錄」 | 手動／`sheets_writer.py` | 事實來源 |
| 1 | **驗價格** | `price_audit.py --since …` | 成交價打錯是**其他檢查全部抓不到**的一類錯誤，要在併入快照前擋下 |
| 2 | 併入 `Jimmy_YYMMDD` 快照股數 | — | 股數是後續護欄的依據 |
| 3 | **重算成本** | `rebuild_cost_basis.py check` → `apply --yes` | 校正快照 B 欄買進價 |
| 4 | 「更新所有分頁」 | `update_wealth_os.py update --yes --full` | 同步雲端 xlsm 與全部衍生分頁 |

貼成交截圖後的固定流程見 memory（[[feedback-trade-entry]]）。

- **對帳單是「交割日（T+2）」、分頁記的是「成交日」**，匯入時勿混淆（見 `README_股票買賣紀錄匯入.md`）。
- **手續費公式**（2026-10-13 以元大成交明細校準）：
  `手續費 = max(最低收費, floor(價金 × 0.1425% × 6折))`，**無條件捨去、不是四捨五入**；
  **整股（1,000 股整數倍）最低 20 元、零股最低 1 元**。買進應收付＝價金＋手續費。
  全表 182 筆買進已全數符合。
  ⚠ **沒有「應收付」的截圖（委託回報）只能用這條公式推算**，拿到成交明細／對帳單後要回頭覆蓋。
  ⚠ 驗證這條公式**只能用有外部佐證的紀錄**（截圖、對帳單、扣款紀錄）——見判斷鐵律 1。
- **成交價寫錯時，錯的是「成交價」不是「交割金額」**：J 欄交割金額來自對帳單、是可信錨點。
  以正確公式重解 `價金 + 手續費 = J` 得唯一解。
  ⚠ 遇到反推出來的價格，**先用「是否為合法跳動價位」檢驗**
  （≥1000 元跳 5、50~100 跳 0.05、10~50 跳 0.05、<10 跳 0.01）——不合法就一定是推算錯了。
  ⚠ 但**合法跳動價位擋不住所有錯誤**：00878 把 22.19 打成 21.19，21.19 同樣合法。那種只有對帳單能抓。

### 交易紀錄的既知地雷

- **買賣紀錄有「兩代寫法」**：**舊列** J 是 `=G*H` 的**純價金**、真正扣款手動填在 **Q 欄（負數）**；
  **新列** J 是**已含手續費**的常數、Q 空白。
  `buy_amount()` 的優先序＝**Q（外部佐證）> J 含費 > 依公式推算**。只讀 J 會少算手續費（曾全表少 36,052）。
  ⚠ **Q 只在負數時當買進扣款**——正數是賣出的應收付，不可混用。
  ⚠ 賣出只用股數扣成本（先進先出），金額不參與計算，所以賣出列缺金額不影響成本（缺**日期**才會錯序）。
- **`_刪` 字尾是作廢重複列**，計入會多算。`rebuild_cost_basis.py`／`since_date_pnl.py`／
  `update_wealth_os.py` **都認得 `_刪`**；`loan_funding.py` 不認（但它只看撥款後的日期，碰不到舊列）。
- **期初整併列的權威金額要寫進 Q 欄，不能只放 J**：`buy_amount()` 判斷「J 是否含手續費」是看它
  **是否等於 價格×股數**，而整併列的價格由金額反除得到，**兩者必然相等** → 被誤判成「只有價金」
  而多加一次手續費。（00878 列467＝2023/04/24、50,000 股；金額由 App 持有成本倒推，**數值與推導寫在該列 Z 欄**。）
  ⚠ 連動：**那 45 筆中若再有金額被更正，整併列要反向同步調整**，否則總額會偏離 App。
- **`price_audit.py` 的 `PRICE_CODE` 與 `rebuild_cost_basis` 的 `ALIAS` 刻意分開**：後者把同一檔的不同
  寫法併成一堆算成本（新光金併入 2887），前者要的是**交易當時那檔股票的行情**（2024/08 的新光金是 **2888**）。
  用錯會讓正常紀錄被誤報成偏離 33%。
  ⚠ **「查無行情」多半是代號沒送對，不是查不到**（買賣紀錄只寫中文名而對照表沒收）。
  ⚠ 容許偏離預設 **0.3%**：盤中零股與整股是不同價格區間（實測都在 0.2% 內），而真正的打錯都在 3% 以上。
  已知例外寫在 `KNOWN`。
- **`rebuild_cost_basis.py` 三道護欄缺一不可**：**股數對不上就跳過**（買賣紀錄只涵蓋 2025-06 後）、
  **`_刪` 排除**、**差異超過 5% 就跳過**（擋下員工認股這種成本口徑不同的標的）。
  ⚠ 護欄擋不住「股數剛好對、成本只差 0.28%」那種（00878 從 5% 底下溜過去）。
  ⚠ **3 檔無法校正**：`0050`／`TSMC`／`00934`（早期紀錄不全）——**刻意不動**，不要為了湊數硬改。（`凱基金` 原在此列，2026-12-11 全出清）
- **持有成本一律由「D 持有成本 ÷ 股數」還原，不要用快照 B 欄**：B 欄只存 2 位小數，
  `=C×D` 等於拿四捨五入後的均價再乘一次股數（全表曾少 1,157 元）。
  **日後記帳一律跑 `rebuild_cost_basis.py`，不要自己滾均價**——舊算法是
  `新均價 = (舊均價×舊股數 + 應收付) ÷ 新股數` 且只存 2 位小數，十萬股規模下累積成千元級誤差。
  `read_source` 已改為以 D 欄還原完整精度的均價；C 欄格式本來就是 `#,##0.00`，**畫面顯示完全不變**。
  ⚠ 影響僅限成本面（持有成本／未實現損益／成本報酬率），**市值、淨投入、TWR 完全不受影響**。
- ⚠ **同一檔有多個名稱**：買賣紀錄裡台積電／2330、穎崴／6515、台達電／2308、國巨／2327 並存，
  不統一就把同一檔拆成兩堆、算出「股數不符」而誤判為紀錄不完整。已用 `ALIAS` ＋ `EXTRA_ALIAS` 統一。
- ⏳ **待辦：00919 列360**：2024/07/22 @23.25 當天不可能成交（TWSE 區間 24.20~24.97），
  而 **23.25 正是同一天 00878 的成交價**（列357）。元大 App 的 00919 明細在 06/24→07/18→07/26→09/03
  是**連續四筆、中間沒有 07/22**，那四筆與本表逐元吻合。重建成本差 App **2,704**，
  但補足所需的 25,974 **不落在任何合法跳動價位上** → 日期也錯，或另有他列有誤。
  ⚠ **不可標 `_刪`**（那 1,000 股是總數 23,000 的一部分）。處理前要先補齊 App 清單中
  2024/06/24 以前與 2024/09/03 以後的部分。詳情在該列 Z 欄。
- ⏳ **待辦：00878 三個待確認**：App 明細能回溯到 2023 年（與「2023/04/25 以前沒有真實資料」矛盾），
  若能捲到最早就可用逐筆取代期初整併列。要確認：① 最早成交日；② 2023/04/25 是一筆還是兩筆（有無 @17.32）；
  ③ 2023/10/20 是一筆還是兩筆（有無 @19.65）。另：App 在 2023/08/16 有兩筆 @20.92，
  而列417 被標 `_刪`——那個作廢標記很可能是誤判。
### Wealth OS 設定與門檻

> **參數慣例**：xlsm 的 **`12_設定`**（`SETTINGS_TAB`）是**全檔唯一事實來源**——房屋／房貸／信貸／現金／
> 預留目標／月薪／生活費／月付／年配息／各項比例門檻／三個目標股數。各分頁公式與 `update_wealth_os.py`
> 都讀它，**勿再於任何分頁或腳本寫死門檻**。要調整投資規則，只改 `12_設定` 再跑「更新所有分頁」。
> ⚠ **分頁叫 `12_設定`，不是 `11_設定`**：2026-10-04 新增 `11_投資日誌` 時整體後移，
> 但 `update_wealth_os.py` 的**註解與 docstring 仍寫「11_設定」**（`SETTINGS_MAP` 上方、`read_settings()`
> 的 docstring、檔頭）。程式字串實際一律用 `'12_設定'`，**以常數與公式為準，不要相信那幾行註解**。
> ⚠ **2026-12-04 分頁再次重新編號**（`03_國泰漲跌` 與持股總表原本同用 03）：
> `03_持股總表`→`04_持股總表`、`04_ETF分析`→`05`、`05_個股分析`→`06`、`06_阿良資產負債表`→`07`、
> `07_現金流`→`08`；**`08_投資路線圖` 已刪除**（沒有任何公式引用它；三個目標股數仍由 `18_投資規則檢查` 使用）；
> `02_每日漲跌 _歷史明細大改前` 移到最後。**devlog 與版本紀錄的舊條目保留當時的舊名**，不回頭改。

- **`OPTIONAL_SETTINGS_MAP`**：後加的選用門檻缺值時退回預設並印警告，**不像必填項那樣 `sys.exit`**
  ——避免一格空白就讓整個每日排程掛掉。**日後加新門檻一律放這組。**
- ⚠ **百分比門檻改值後要確認「儲存值是小數、格式是 `0.00%`」**：比例門檻一律**存小數**（0.7）、
  靠格式顯示成 70%。B21 那格的格式曾被洗成 `General`，於是輸入 `70` 真的存成 **70.0**，
  門檻變成 **7000%**——不會報錯、不留痕跡，那道檢查從此永遠亮綠燈。
  改完用 `read_settings(wb)` 印出來核對（B13/B21/B33/B34 應為 0.6/0.7/0.4/0.3）並比對 `number_format`。
  ⚠ B14/B15/B16/B25 的格式是 `#,##0;[Red](#,##0);-`（顯示成 0），但**儲存值同樣是小數**，那是既有現象。
- **單一持股 15% 上限有豁免清單**：`SINGLE_MAX_EXEMPT = ("00878", "00631L", "00685L")` 不受 `12_設定` B16 約束。
  理由：這三檔是刻意的核心配置（正二加碼＋00878 配息底倉），另有 B13／B21／B14 分別把關。
  ⚠ **這份清單同時產生 `15_安全指數` B8 與 `18_投資規則檢查` B9 的公式**（每次 `--full` 以 `setf()` 重寫），
  所以 Python 判定與表內公式永遠同口徑。**只改 Python 會變成「快取值說 OK、Excel 重算說偏高」，而那種不一致不會報錯。**
- ⚠⚠ **`*IFS` 的 `<>` 條件會把 `"<>00878"` 當成 `"<>878"`**（Google Sheets／Excel 重算時）。
  症狀：排程 log 印「安全指數 85」，雲端檔案卻是 75——因為有人開檔重算後存回 Drive。
  ✅ 改用 `SUMPRODUCT(MAX((類別<>"正二ETF")*(代號<>"00878")*…*占比))`，走一般比較運算子、不經條件字串解析。
  ⚠ **最陰的一點：等於條件是好的**（`COUNTIF(A:A,"00878")` 數得到 1），**只有 `<>` 那條路壞掉**
  ——所以「用 COUNTIF 試一下」會給你**假綠燈**。
  📌 **日後再寫 `*IFS` 的 `<>` 條件，只要值是「看起來像數字的文字」（代號、統編、日期字串），
  一律改用 `SUMPRODUCT(MAX(...))` 這種寫法。**
  📌 範圍結尾不要寫死到某列，用 `max(d['row'] for d in S)` 自動取值，日後新增股票不會漏算。
  📌 已掃過全檔，**其餘 5 格 `<>` 條件都是 `"<>正二ETF"`（純文字），不受影響**。
  📌 **對帳這類「程式印的 vs 檔案裡的」不一致，先查 Drive 版本歷程**
  （`drive.revisions().list` + `revisions().get_media` 可下載任一版），比讀程式碼快得多。
- **信貸負債比率的分子是「信貸餘額 ＋ 質押餘額」，不是「投入股市金額」**：沒進股市的那部分**仍在付利息**，
  而它對應的現金又已計入分母，用投入金額會兩頭偏樂觀（實測兩種口徑差 11.6 pp）。
  分母＝投資淨資產（主帳戶市值＋現金＋複委託台幣市值−負債），**刻意排除自住房與房貸**。
  門檻 `12_設定` B33／B34＝**0.4／0.3**（出自 A8 阿吧 EP132：把「合理上限 30%」當保守線、「40% 以上效果就爛」當上限）。
  質押餘額在 **B35**（預設 0 → 留空時行為與納入前相同）。
  ⚠ **借錢不改變淨資產**（現金增、負債同步增），所以「再借」只會單向推高比率，
  額度只能靠攤還本金或淨資產成長擴張——**回答「還能借多少」時務必先講這點**，它與直覺相反。
  ⚠ `overseas_twd()` 另讀「複委託」分頁（該帳戶未併入 `16_資產歷史`，不另讀會低估比率）。

### xlsm 手術式寫入

雲端 xlsm 一律以 **zip 元件 XML 手術**修改＋完整驗證＋`upload_xlsm`（Drive `files().update`，檔案 ID 不變），
**不要整本重存**。上傳前比對雲端 sha256 與下載時相同，避免蓋掉期間的變更。

- ⚠⚠ **xlsm 的空白區域不是空的。動列之前先數一數那張分頁到底有幾個 `<row>`。**
  合計列之後往往還有數百到上千個**帶樣式的自閉合空列** `<row r="N" ht="15.75" customHeight="1"/>`
  ——那是列高設定。
  踩過兩次：① 新增股票時插在 `</sheetData>` 之前 → **列號重複且不遞增**；
  ② 04 持股明細第一版用「刪掉列號 ≥ 33 的列再重建」→ 把 971 列的列高全清掉，
  `sheet7.xml` 從 47KB 掉到 18KB。**加了 30 列檔案反而變小，就是這個徵兆。**
  正確做法：**只換 `<row>` 的內容、保留原屬性**；要插列則**先把列號 ≥ 目標列的整批往下推**。
- ⚠ **`_merge_cells_into_sheetdata()` 不能用來一次附加多列全新列**——每列的插入位置都算在原字串結尾，
  反向套用後次序會顛倒（它自己的 assert 會擋下）。那支是為「把欄位併進既有列」寫的。
- ⚠ **寫進「XML 中有該列、但列內沒有任何儲存格」的空列要用 `setnote()`**：
  `setstr()`／`_set_cell()` 遇到不存在的格會 `sys.exit`。`setnote()` 會把自閉合的 `<row/>` 展開，
  找不到該列時**只警告不中止**（說明是附加資訊，不該讓整個排程掛掉）。
- ⚠ **`_set_cell` 的浮點數格式不可用 `{:g}`**：`%g` 預設只給 **6 位有效數字**，小數會被截
  （`11.0536375` → `11.0536`），而 **≥100 萬的浮點數會變成科學記號且失真**（憑空少 1,466 元）。
  已改 `{:.12g}`。多數值經 `num()` 轉成 int 才僥倖沒出事——**那是運氣，不是設計**。
- ⚠ **掃 `04_持股總表` 的持股列不可只靠「A 欄有值」**：合計列之後還有列30~34 的口徑說明，
  A 欄有字但 C/D 空。判定條件是**「C 買進價與 D 股數都是數字」**，與列位置脫鉤。
  踩過兩次：`full_refresh` 的 `float(None)` 直接炸、`sync` 把說明列當成「已無持股」而誤警告
  ——**第一個會爆、第二個是安靜的誤判**。
- ⚠ **`[自檢] 僅變動 []` 不代表沒改到東西**：那行只涵蓋**同步階段**寫的元件，
  `--full` 階段（日曆、圖表、各分頁快取）的變動不在裡面，檔案大小甚至可能一字不差。
  **要確認 `--full` 真的改了什麼，拿它印出的備份檔去 diff zip 元件。**

#### 新增股票到 Wealth OS

`update_wealth_os.py` 對「來源有、xlsm 沒有」只印
`⚠ 只在股價試算、xlsm 缺列(不自動新增,請人工加列)`。
這是 `delete_stock_rows()` 的反向操作，**牽動 11 張引用 `04_持股總表` 的分頁**。

- ✅ **一律「附加在 `04_持股總表` 尾端」，不要依代號插在中間**——中間插入會讓 `06_個股分析` 的
  36 個固定參照（`'04_持股總表'!F14` 這類）全部位移；附加則讓既有列原封不動。
  實測改動量：03 自身（shared 主格 ref、S 欄主格、合計列搬移與 SUM 範圍、條件式格式 `sqref`）
  ＋跨分頁 **22 處指向合計列**＋**24 處範圍結尾**。
- ⚠ **`13_加碼分析` 必須同步加列**（逐檔對應，其列4 ↔ 04 列3）；
  `06_個股分析`（只收個股）與 `14_買點排行榜`（具名查找）**不用動**。
- ⚠ `--full` 報「找不到儲存格 C24,版面可能已改」就是 `13_加碼分析` 列數不足——
  那道護欄會中止且**不上傳**，是好事，照著補列即可。
- ⚠ `full_refresh()` 判斷個股要用 `d['cat'] == '個股'`，**不可用列號**（`row >= 14` 在附加 ETF 後即失效）。
- **驗證清單（缺一不可）**：元件清單一致／全部 XML 合法／**03 無重複儲存格編號**／**列號遞增**／
  無 `#REF!` 等錯誤字串／合計＝各列加總且 S 欄合計＝1／`06_個股分析` 檔數未變。

#### `05_ETF分析` 的特殊規則

- **列10~14 的公式是 Jimmy 手動維護的，腳本不得覆寫公式（快取可以）**。
  B10/C10/D10＝`金額`／`曝險比例`／`成本比例`；B12 存**未加倍**的正二市值、B14 才乘 2。
  完整公式備份見 memory（[[project-etf-exposure-formulas]]）。
- **列11~14 的「快取」由 `full_refresh()` 刷新**（2026-11-02 起）：原本只在 Jimmy 開檔重算時才更新，
  **排程跑完當天讀到的是上次開檔的舊值**。每一格都照「它自己的公式」算，不另訂口徑
  （`e11=F27−B6−B7`、`e12=B6+B7`、`e13=現金`、`e14=e11+e12*2+e13`），所以重算後值不會變（已實測冪等）。
  C 欄 `ROUND(÷B14, 2)`、D 欄 `÷SUM(B11:B13)`，C14/D14 組成 `a:b:c` 字串。
  ⚠ **C 欄公式本來就先四捨五入到小數 2 位**，所以 `C14` 那串三個數字相加**可能是 101**。
  **那是公式的設計，不是算錯，別去「修掉」。**
  ⚠ Excel 的 `ROUND` 是「四捨五入遠離零」，**Python 內建 `round()` 是銀行家捨入**
  （`round(0.095,2)` 給 0.09）——重算這種格一律走 `_xlround()`。
- **持股明細區塊（列33~62，`_build_etf_detail_cells`／`_write_etf_detail`）**：代號／類別／股數／市價／市值／占比，
  股數市價市值都**引用 `04_持股總表`**（`D`/`L`/`F` 欄）＋寫入快取。
  為什麼另做一張：**列4~9 是類別彙總**（高股息那列橫跨四檔、價格 27~50 元不等），
  股數與市價在那個層級沒有定義、相加也沒有意義。**小計與合計列刻意不填股數與市價。**
  ⚠ 起始列 33 是算出來的：圖表是 `oneCellAnchor` 釘在 F14、`ext cy` 3.5 吋（約到列30）。
  `oneCellAnchor` 不隨列增減移動，往下加列安全。
  ⚠ 清理範圍 `ETF_DETAIL_SPAN = 80`（列33~112）：持股變少時要清上一輪殘列，範圍外一律不動；
  超出範圍只印警告並跳過。
- ⚠ **回報曝險／成本比例時仍以 `04_持股總表` 重算為準**：列11~14 現在是當天的值，
  但那是「上次 `--full` 跑完」的快照，盤中或手動改過設定後仍可能落後。

### 口徑對照——哪些差異是刻意的

**以下每一組都是兩個都對、刻意並存，不要「修正」成一致。** 回報數字前先確認是哪一個口徑。
名詞定義見根目錄 `GLOSSARY.md`（本表只記各口徑落在哪一格與陷阱）。

| 項目 | 口徑 A | 口徑 B | 為什麼不能混談 |
|---|---|---|---|
| 未實現損益 | `04_持股總表` G 欄／Dashboard＝**變現損益**（已扣假設賣出成本） | `16_資產歷史` D 欄＝**帳面損益**（帳面市值−持有成本） | 兩者固定有差（＝全表假設賣出成本），**會隨市值變動**；口徑說明寫在 `04` 列30~34 |
| 負債 | `16_資產歷史`＝**總負債**（房貸＋信貸＋質押） | `loan_funding.py` 比率＝**投資負債**（不含房貸） | 自住房與投資無關 |
| 占比 | `05` C 欄＝**曝險占比**（分母 B14，正二已乘 2） | `05` D 欄＝**名目占比**（分母 `SUM(B11:B13)`；欄名「成本比例」是 Jimmy 用詞、照抄勿改，但整欄不含任何成本） | 兩種各自加總 100% |
| 正二上限 | `12_設定` B21＝**正二曝險占比**上限 70% | B13＝**正二持股占比**上限 60% | 後者才是 Dashboard 講的「正二比例」、才會扣安全指數 15 分。**引用前先確認是哪一條** |
| 國泰市值 | App「總預估現值」＝**變現市值** | `21_國泰資產歷史`「市值」＝**帳面市值** | 兩者有固定落差；要比就比「市值 − 賣出成本」或「損益 ＋ 賣出成本」 |
| 加碼損益 | `加碼損益_0703`＝**變現損益** | `國泰報酬_0608`＝**帳面損益** | **不可直接相加** |
| 手續費率 | 記帳用**實際費率**（6 折） | `04` G 欄與 App「損益」用**牌告費率**（全額 0.1425%） | 後者是 App 的保守估法，照抄才對得上。兩者都**無條件捨去** |

- **`04` G 欄「賺賠」的公式與 `sell_cost()` 由同一組常數產生**
  （`SELL_FEE_RATE`／`SELL_TAX_STOCK`／`SELL_TAX_ETF`）：
  `G = F − E − (INT(F×0.1425%) + INT(F×IF(B="個股",0.3%,0.1%)))`。
  公式刻意寫成 `IF(B=…)` 而非寫死稅率，這樣**沒跑 `--full` 也不會錯**；
  Python 的 `d['G']` 同步改掉，否則就是「快取說 A、Excel 重算說 B」那種不報錯的不一致。
  **影響範圍只有 `01_Dashboard!E4`（＝G25）與 `06_個股分析` D4:D12**，
  `16_資產歷史`／TWR／淨投入**完全不受影響**（資產歷史的市值與成本各自算，不讀 G）。

### 配息認列與報酬率

- **單日損益的三種組合由 `_hist_modes(hist)` 統一判斷**，`02_每日漲跌` 的每日表、報酬日曆、
  逐日長條圖、折線圖**四處共用同一個判斷**：
  **`flow+div`**（主帳戶：市值變化 − 淨投入 ＋ 配息）／**只有 `div`**（國泰：損益變化 ＋ 配息）／
  兩者皆無（舊算法）。
  ⚠ **同一個口徑判斷只准寫一次。** 原本三處各寫一套，於是日曆、長條圖、折線圖都漏了配息，
  同一天在同一張分頁上出現兩個數字（2026 年共 **27 個除息日**全部被少算，
  合計約當年度配息的全額）。
  ⚠ **配息欄在國泰是 `F`、主帳戶是 `J`**，所以 `_build_daily_sheetdata_desc` 要傳 `div_col="F"`。
  ⚠ `_write_hist_flows()` 要同時認 sharedString 日期與**真日期數值（Excel 序號）**（`row_date()`）。
- **`16_資產歷史` 的 I 欄「淨投入」**（買進實際扣款 − 賣出實收）**每次同步都依買賣紀錄整欄重算**
  （交易晚登錄，下次同步自動更正）。舊算法用「成本變化」當淨投入，賣出時把已實現獲利算成下跌。
  ⚠ **日期落在 `16_資產歷史` 沒有那列時，數值會憑空消失**（除息日剛好非交易日）——
  `_write_hist_flows` 已改為累加到之後最近一列。
- **配息依除息日認列**，持股以 `Jimmy_251231` 快照＋買賣紀錄回推，有權股數依「成交日嚴格早於除息日」；
  資料用 `since_date_pnl.cash_dividends`（上市 TWT49U＋上櫃 exDailyQ）。
- 📌 **`16_資產歷史` 已回補到 2025/12/31 起**（1～6 月以 12/31 快照＋買賣紀錄逐日重建、官方收盤；
  房屋／負債／現金沿用當時值，只影響淨資產欄）。**更早的日期沒有資料，不要假設查得到。**
  ⚠ 覆寫某天那列時會一併套用 `12_設定` 的**當下值**（只影響淨資產欄，市值／淨投入／TWR 不受影響）。
- **國泰的配息是人工維護常數 `CATHAY_DIVIDENDS`**（比照 `CATHAY_HOLDINGS`／`CATHAY_DAY_NOTES`）：
  **歷史股數沒有被記錄下來**，已發生的除息日不能用現在的持股回推。
  `_check_dividends()` 每次執行比對 TWSE 除權息、**「有除息卻沒登記」就印警告**（只警告、不猜金額）。
  ⚠ 無從查證的刻意不認列（21 表最早只到 2026/01/30，更早的除息日無從查當天持股）。**寧可少記，不要猜。**
- **月損益表**（`02_每日漲跌` 折線圖正下方 **I~Q 欄**，不是 `11_投資日誌`）：
  月份／月末市值／月損益／配息／淨投入／月報酬率／TWR／MWR／基準。起始列由折線圖 `xdr:ext cy`
  動態換算，量不到就整張跳過。`03_國泰漲跌` 也有同樣九欄。
  **恆等式**：本列月末 ＝ 下一列月末 ＋ 本列月損益 ＋ 本列淨投入 **− 本列配息**
  （月損益已含配息，但配息現金不在市值裡）。
  ⚠ **MWR 的現金流定義抽在 `_mwr_flows()`，與 `_monthly_pnl` 的 `net_f` 共用一份**
  （有淨投入欄用它，沒有就用**持有成本變化**；配息一律算流出）——同一個定義不要寫兩次。
  基準那一欄由 `_benchmark_monthly_returns()` 產生，並**回傳口徑字串寫進表頭**。
- ⚠ **三個報酬率各答各的問題，不可混用**：
  **TWR**（忽略金額，答「選股配置好不好」，**只有它能跟 0050 比**）／
  **MWR＝IRR**（依金額與時點加權，答「含加碼時機這筆錢報酬如何」，**不可跟 0050 比**）／
  **總損益**（實際賺多少錢）。
  合計列 TWR 用連乘、**MWR 用整段期間一次解 IRR（不可由各月連乘）**——實測整段 IRR 0.369 vs 各月連乘 0.597。
- **基準用含息總報酬**：月報酬＝**(月末收盤 ＋ 當月除息金額) ÷ 上月末收盤 − 1**（＝配息於除息當月再投入，
  各月連乘後自動複利）。組合 TWR 已認列配息，拿價格報酬當基準會**高估超額**。
  **表頭後綴就是口徑**：正常「`0050含息`」，抓不到會退成「`0050價格`」——**看到「價格」就知道那天的超額是虛高的。**
  - ⚠ **坑一**：`twse_hist.dividends()` 抓不到回空 list，「API 失敗」與「真的沒配息」分不出來。
    照它判斷會**靜默退回價格報酬卻標示含息**。改用「**全市場除息筆數**」當 API 存活證據
    （台股任一個月都有股票除息，全市場 0 筆就一定是 API 異常）。
  - ⚠ **坑二**：`BENCHMARK_SPLITS` 的分割調整要**同時套用到配息**（0050 於 2025/06/18 1拆4），
    否則分割前的每股配息會被高估 4 倍。
  - ⚠ **坑三**：`"息" in kind` 會一併納入「權息」。0050 是 ETF 所以安全；
    **若日後把基準換成個股**，TWT49U 的「權值＋息值」混有股票股利，必須另外處理。
- **員工認股以「到手當日收盤價」計入淨投入，這是對的，別改**：穎崴 2026/03/12 那筆是員工認股贖回、
  **完全沒有扣款**。員工認股屬**薪酬所得**而非投資報酬，記 0 會讓當天冒出假獲利、TWR 跳約 40%
  （等同 RSU 以 vest 日 FMV 作成本基礎的標準處理）。
  （特例寫在 `compute_daily_flows`，以當日收盤價計為一筆**資本投入**。）
  ⚠ 但當天市值增加遠大於 C 持有成本增加，**D 未實現損益與 E 成本報酬率偏樂觀**
  ——**談績效一律引用 TWR，不要引用 E 欄**。細節見 memory（[[project-winway-employee-shares]]）。
- **國泰持股變動時**（`CATHAY_HOLDINGS`）：
  ⚠ **逐檔成本要用 App 明細頁的權威值，不要用手續費折扣去推**——真實扣除額佔市值 0.1367%~0.1384%，
  四檔比率並不一致、沒有單一乾淨的公式。檔內有 `assert` 鎖住合計（＝App 總覽的總成本）。
  📌 `CATHAY_HOLDINGS` **只有合計會被用到**（`CATHAY_COST_TOTAL`），逐檔 cost 不進任何計算。
  ⚠ **改股數後要補跑「被影響到的每一天」**：買進日當天那列也是用舊股數算的，
  `update_cathay_daily.py update --date` 要對每一天各跑一次。
  ⚠ **`國泰報酬_0608` 的 M:P 走勢區存的是歷史快照、不會跟著重算**：「較前一交易日」是拿分頁裡
  前一天的**舊值**相減（`write_sheet` 讀 `M2:O400`），改了成本基礎之後那一筆會錯。回溯更正用
  `cathay_since_pnl.py --sheet --date YYYY/MM/DD`，**由舊到新逐日跑、最後一次跑真正的最新日**（`write_sheet` 整張重寫）。驗證標準＝「該日的較前一筆 ＝ `03_國泰漲跌` 月曆的當日單日損益」。
  ⚠ 國泰基準期間與主帳戶不同（國泰自 2026/02 起、主帳戶自 2026/01 起），合計基準不同值。
  ⚠ **`03_國泰漲跌` 單日損益含配息後，`cathay_since_pnl.compute()` 的雙向驗算要同步改口徑**：
  `load_rows` 從 `21_國泰資產歷史` **F 欄**讀配息塞進 rows，`pnl` 算式為 **`end − base − cf + div`**。
  左邊 `ΔMV−ΣCF` 不含配息、右邊已含時 assert 會擋下——**那條 assert 是對的**（見判斷鐵律 6）。

### 公開頁與隱私

`projects.html`／`index.html`／兩份 devlog／`return_calendar_guide.html` 都發佈到 **Public** repo
`yaojing277/projects`，說明文字任何人可見。

> ⚠⚠ **本檔（`CLAUDE.md`）與整個 `jimmy_scripts/` 也在 Public repo `yaojing277/jimmy-agent` 裡**
> （2026-11-08 實測未認證即可讀取）。
> 先前清查金額時**只盤點了發佈頁，沒把寫著這條規則的檔案本身算進去**——它一度含有
> 個人現金流與投資組合的絕對金額。**2026-11-08 已全部移除。**
> 以後「不寫絕對金額」一律包含本檔。
> ⚠ **連「哪些項目外洩過」都不要逐項列舉**：那等於替讀者指路，
> 與「不要寫出怎麼用這些數字」是同一條（初稿就這樣寫了，當天改掉）。
> 📌 **界線＝「當下狀態」要清，「歷史 bug 的差額」可留**：
> 像「全表合計少 1,157 元」「少算手續費 36,052」「重建差 App 2,704」這類是**特定 bug 的指紋**，
> 用來認症狀，不揭露部位規模；而「目前相差 N」「年度配息合計 N」是當下狀態，要改成相對描述。
> ⚠ git 歷史裡仍有舊值（與清發佈頁時同樣的取捨：**救不回歷史，但搜尋引擎抓現頁、不抓歷史**）。
> 金鑰、`loan_config.json`、`cathay_report_notes.json` 本來就不進版控，那條界線沒變。

- **不寫投資組合的絕對金額**：保留 %、pp、倍數、比例、安全指數分數，
  **不寫總市值／總負債／淨資產／可借額度／現金目標／月薪／月付／累計利息**。
  ✅ 三份發佈頁已全面清零（約 90 處改為占比／倍數／方向，技術結論與踩坑脈絡完整保留）。
- **盤點方法**（照判斷鐵律 7）：掃「**5 位數起、不設金額門檻**」的逗號格式、「萬」、「億」、
  **千元單位**、裸長數字，**並以 `publish_projects.py` 的 `SYNC_FILES` 為清單逐檔掃過**。
  ⚠ 計數別用 `[0-9]{3},[0-9]{3}` 直接比對——會把 7 位數的尾段也算進去、虛報成兩倍，要加前後邊界。
- 📌 **刻意保留的五類不是金額**：① **股價／均價**（公開市場資料）② **股數** ③ **計數與檔案位元組數**
  ④ `=TODAY()-空白` 產生的**日期序列假值** ⑤ 文件裡的**虛構示範值**。
  ✅ **股數保留，不處理**（界線畫在「金額」）——已知但接受的殘留通道：個股股數配合公開股價可回推部位規模。
  取捨理由：股數不是金額，刪掉它會讓多篇記帳與全出清紀錄失去可讀性。
  ⚠ **日後不要「順手」把股數也清掉**——那是已定案的決定，不是漏掉的待辦。
- ⚠ **不要在公開頁寫出「怎麼用這些數字」的說明**（例如「股數＋股價可回推部位規模」）
  ——**比數字本身更有用的是用法說明**，後者才是真正該省略的。
- ⚠ **描述「清掉了什麼」時不要引述被清掉的數字**：曾一邊記錄清除、一邊把金額貼回公開頁。
  紀錄只寫「哪種寫法、在哪個檔案」。**清完要掃一次已部署的線上頁**，不能只信本機掃描的結果。
- 細節與歷次盤點經過見 memory（[[project-public-pages-amounts]]）。

### 開發紀錄與版本紀錄

兩者分工：**版本紀錄記「改了什麼、為什麼」，devlog 記四段式的完整脈絡**
（需求／實作／踩坑與解法／驗證結果）。有份量的改動要兩邊都補；只補版本紀錄，
過幾週就會變成「知道做過、但不知道當時怎麼驗的」。

- **版本紀錄要順手補**：做完有份量的改動（新腳本／新功能／行為變更／重要修復）後，**主動**在
  `projects.html` 「版本紀錄」最上方補一筆並更新頁首日期，不必等「更新專案總覽」指令。
  排程的 `publish_projects.py` 只同步檔案、**不會代寫**（2026-09-02～09-26 曾因此空窗三週）。
  純使用行為（跑一次摘要、查一次股價）不算異動。細節見 memory（[[feedback-devlog-version-entry]]）。
- **兩份 devlog（HTML，倒序，新紀錄加在最上面）**：`stock_automation_devlog.html`（股票自動化家族總表，
  2026-04-12 起 **42 則**，含架構總覽表與三條踩坑鐵律）、`wealth_os_devlog.html`（Wealth OS 專屬，
  2026-07-11 起 **57 則**）。格式沿用 `~/Downloads/docs/devlog.html` 模板。
- ⚠ **devlog 比版本紀錄容易落後**（曾落後四週，而版本紀錄是齊的，因為那個有順手補的習慣）。
  📌 **補舊帳可行的前提是當時留了紀錄**：2026-11-08 補完的 15 則是依 **commit 內文＋版本紀錄＋本檔**
  三份當時寫下的材料改寫的，不是憑印象。**若日後 commit 只剩一行標題，這條路就斷了。**
  ⚠ 補舊帳時**只補當時留有一手紀錄的**——沒有驗證過程可寫就寧可留空窗並說明，
  不要用「應該有驗過吧」把四段式填滿。

### 其他

- 深入文件都在 `jimmy_scripts/`：`README_sheet_tools.md`（Sheets 工具細節）、
  `SHEETS_API_SETUP.md`（API 初始設定）、`換電腦環境還原指南.md`（環境重建）。
- **xlsm 的 `00_正二分析` 分頁已於 2026-12-04 依 Jimmy 指示刪除**，`update_wealth_os.py` 以 `LEV2_ENABLED = False`
  停止計算（`_refresh_lev2` 保留，改回 True 並補回分頁即可恢復）。**正二分析網頁照常**——排程另一步
  `lev2_analysis.py --html` 產生，不受此開關影響。⚠ **網頁版是滾動近 60 個交易日**（workflow 沒帶 `--since`），
  下面的固定起日**只用在已刪除的 xlsm 分頁**；分割還原（`SPLITS`）兩邊共用、仍然有效。
- **（已停用）`00_正二分析` 用固定起日** `LEV2_SINCE = 2026-07-01`（`update_wealth_os.py` 一個常數；
  `lev2_analysis.py` 另有 `--since`）。固定起日每天看到同一段期間的累積比較，不會因視窗往前滑而讓
  「累積差」無聲改變；代價是列數隨時間成長（分頁為資料驅動，不必改版面）。
  ⚠ **TWSE 歷史收盤價不還原分割**（`twse_hist.daily_closes` 原樣回傳）。
  00685L 於 2026-07-07 由 1 拆 24，固定起日一跨過分割日，
  `306 → 12.23` 會被當成單日 −96% 的假崩跌（相關係數 0.9967 → 0.4161）。
  已加 `SPLITS` 表與 `_split_adj()`，**日後再有分割要同步加一列**（來源以「股價試算／股票分割」分頁為準）。
  ⚠ **滾動視窗永遠看不到這個坑**（分割日早已滑出視窗）——**換取樣區間等於換一組會踩到的歷史事件。**
  ⚠ 分頁標題顯示的起日是 2026-07-07 而非 7/01：00685L 在 7/01~7/06 因分割停牌無資料，不是設定沒生效。
  ⚠ 標的只定義在 `lev2_analysis.py` 的 `CODE_*`／`NAME_*`／`SHORT_*`，**換標的只改這一處**
  （`update_wealth_os.py` 裡 `05_ETF分析` 的 `N['00663L']` 是持股曝險分類，與本頁無關，勿一起改）。
- **YouTube 摘要的三類外部錯誤，混用都會壞**：**per-video 可重試**／**全域封鎖**（整批冷卻）／
  **固定時刻才恢復**（直接收工）。
  - 限流以 `YouTubeRequestFailed` 等 `CouldNotRetrieveTranscript` 子類出現，只認 `IpBlocked`／
    `RequestBlocked` 會讓其餘掉進 per-video 退避（450 秒/部），還會被記成「沒字幕」永久失敗。
    已統一轉成 `TranscriptBlocked`＋`isinstance` 兜底。
  - **claude 訂閱用量上限**（`session limit · resets …`）屬第三類：重試與冷卻都沒用，
    `quota_exhausted()` 一撞到就整批收工。
  - ⚠ **真正的節流瓶頸是 claude 用量而非 YouTube**：實測 `--pause 60` 連續 13 部零封鎖才撞用量，
    所以整頻道節奏是「每個用量重置週期約 12~13 部」，調大 `--daily-limit` 改變不了。
  - ⚠ **`yt_summary.py` 那段「判定無字幕先等 15 秒重試一次」不可刪**：限速時 YouTube 會回
    「結構正常但不含字幕軌」的頁面，套件判成 `TranscriptsDisabled`——那是**合法回應、不是傳輸層錯誤**，
    `TranscriptBlocked` 攔不到。那 15 秒是唯一能擋下「對其實有字幕的影片白跑幾分鐘 Whisper」的防線。

## 待辦總表

| 狀態 | 項目 | 卡在哪 |
|---|---|---|
| ⏳ | **00919 列360** 成交價／日期有誤 | 等 Jimmy 找 2024/06/24 以前與 09/03 以後的 App 明細（見交易紀錄地雷） |
| ⏳ | **00878 三個待確認** | 等 App 明細捲到 2023 年最早（見交易紀錄地雷） |
| ⏳ | **0056 持有成本與 App 差 106**（2026-11-19 對帳發現；買賣紀錄重建＝快照，卻與 App 不同） | 等 App 的 0056 歷史成交明細，逐筆比對買賣紀錄 |
| ⏳ | **複委託併入 `16_資產歷史`／`05_ETF分析`** | 2026-10-12 Jimmy 選擇先獨立追蹤；併入須一併調整 `05` 列10~14 的手動公式 |
| ⏳ | 45 列**手續費只能以公式推算**、1 列缺日期（國泰台灣 列491） | 等對帳單／截圖 |
| ⏳ | **3 檔無法校正成本**（`0050`／`TSMC`／`00934`；凱基金 2026-12-11 全出清後移除） | 買賣紀錄早期不全——**刻意不動** |
| ⏳ | 跌幅分布查詢**加入上櫃**（櫃買中心全市場行情） | 下一步 |
| ⏳ | ETF 報酬比較**包成一鍵 script** | 下一步 |
| ⏳ | `sheets_writer.py` 欄位對照已過時 | 待更新 |

## 進行中專案與背景

> ⚠ **本節刻意不記當下的績效數字**——它們每天都在變，寫進來就會被引用成過期結論。
> 要看績效去跑月損益表或讀分頁。只有**不隨時間改變的結論**才留在這裡。

- [2026-12-09] **家用網路流量統計＋月上限 LINE 提醒**（v1.0 完成）：機制與坑見「其他獨立小專案」的 `router_traffic.py`。
  - ⚠ **LINE 金鑰只能從 LINE Developers 後台取**（GitHub Secrets 寫入後讀不回）：JimmyLineBot → Messaging API 分頁最下方
    Channel access token（**只複製，不可按 Reissue**——舊 token 立即失效，雲端每日通知全停）；User ID 在 Basic settings 最下方。
  - 本機主檔 `jimmy_scripts/line_secrets.json`，已由 `backup_private.sh --push` 備份到私人 `dotfiles`。
  - **待驗**：真實的 4 GB 計數器繞回與路由器重開機尚未遇到；12 月 1～8 日未取樣，該月可用 `adjust_gb` 補。
- [2026-10-11] **績效衡量三件套：配息認列＋TWR／MWR＋月損益表**（已完成）
  - 口徑與坑已寫進「配息認列與報酬率」，此處只留不會過期的結論：
  - **上行捕捉 105%、下行捕捉 109%**（漲跟不上、跌跌更多），月 Beta 0.99、相關 0.912。
  - 以含息基準逐月累積，**超額高點在 2026/06**，侵蝕集中在 **07、10、11 三個下跌月**。
  - **3 月那個超額是真實績效、不是員工認股的會計產物**（排除 3/12 當天後該月 TWR 只變 0.60pp）。
  - 7/3 起加碼依類別：**正二 ETF 占投入 70.8%、占虧損 72.0%**；個股占 14.9%／虧損 21.8%。
  - ⚠ 期間曾因未認列配息而誤判為「與躺著買 0050 打平」，補上後結論翻轉。

- [2026-10-12] **複委託帳戶納入追蹤**（v1.0 完成；⚠ **尚未併入曝險計算**）
  - 起因：查信貸資金流向時發現有一筆沒被主帳戶吸收，Jimmy 確認流向複委託
    ——**等於有一整個帳戶不在系統裡**，總資產與正二曝險比例都低估。
  - 持股 3 檔（2026-10-12 依券商庫存截圖建立）：**NVDA 3 股 @222.477、QLD 10 股 @88.226、
    SPCX 75 股 @172.733**（皆 USD）。⚠ **SPCX 一檔佔 88%**，未上市性質標的，波動與流動性與上市股不同。
  - ⚠ **代號確認方式**：拿券商截圖的「市價」逐一比對 yfinance。
    **券商 App 每檔佔兩行，上行市價、下行均價**，名稱被摺疊時容易把均價誤讀成市價
    ——用「成本÷股數」反算可確認。
  - ⚠ **現行總資產與曝險比例都不含此帳戶。**

- [2026-10-11] **資金來源追蹤（信貸）**（已完成）
  - 起因：Jimmy 問「今年投入的錢哪來的」。拆開發現那是**買進總額**——賣股再投入與員工認股占了大半，
    **一般新資金只占約四分之一**；信貸是主要來源。參數在 `loan_config.json`（不進版控）。
  - ⚠ **此結論對歸因假設極度敏感**：採「依實際淨投入逐筆建批、每批各自從投入日起算」
    → 覆蓋累計利息數倍；若改成「撥款日全額一次進場」會翻成**未覆蓋**。
    實際是整個 7 月分批投入而跌勢在下旬。假設前提＝**信貸的錢先被花掉**（帳本無法得知哪筆錢買哪支）。
  - ⚠ 程式有「**投入截止日**」（預設撥款月底），不把未對應金額蹭到後面月份的漲幅上；
    未對應部分單獨列出、不計入歸屬分母。
  - ⚠ **樣本僅 3 期且涵蓋強勢反彈**，7 月那段的負報酬才是借錢投資的風險樣貌。
    Jimmy 月現金流本為負，一年後數字才有參考價值。
  - **只追蹤信貸，房貸為自住房與投資無關。**

- [2026-10-02] **Wealth OS 配置監控強化**（已完成）
  - 門檻與口徑已寫進「Wealth OS 設定與門檻」與口徑對照表。
  - 📌 **Jimmy 的配置方向：逐步賣個股、轉買正二 ETF。要求每次記帳後一併回報曝險比例與成本比例。**
    ⚠ 回報時須**自己從 `04_持股總表` B4:B9 重算**，不可直接讀 `05` 列11~14 的快取。
  - **金額千分位**：`02_每日漲跌`／`03_國泰漲跌` 的報酬日曆與每日表格共 6 張表套 `CAL_AMT_FMT="#,##0"`。
    ⚠ **這兩張分頁每次同步都整張重建，手動改格式隔天就會被蓋掉——一律改產生器。**

- [2026-10-03] **Wealth OS 全分頁健檢**（✅ 完成，含 2026-10-09 的補登）
  - 23 張分頁＋63 張快照逐一檢查：錯誤字串 0、各分頁對齊、手動公式完好。
    📌 **問題全集中在歷史資料正確性**，靠「快照 K 欄逐檔比對 TWSE 官方收盤」才抓得到
    ——那是唯一能抓出盤中建檔、週末重複列、停牌空白的方法。
  - 已修 `16_資產歷史` 多列（盤中建檔的快照、TWSE 無交易日的假資料列、用了前日價的個股），
    並補登 07/03、07/07、07/08；驗算口徑＝收盤持股×官方收盤（停牌取停牌前最後收盤）。
  - ⚠ **00685L 分割比例是 1拆24**（參考價 12.75＝306÷24），曾誤登 1拆25。
  - 2026-07-25 改 14:30 排程後快照全是官方收盤，盤中問題是手動年代遺留。
    細節見 memory（[[feedback-update-wealth-os]]）。

- [2026-10-03] **禾伸堂（3026）買進紀錄還原**（✅ 結案；該股 2026-10-01 全出清）
  - 結論：**沒有短記，買賣紀錄原本就是對的**，有誤的是**快照的均價欄**（輸入錯誤，且在後續加碼時已被
    正確累計值蓋掉）。扣款金額皆可還原為「成交價×股數＋手續費」，扣款日為**交割日 T+2**。
  - ⚠ 判斷教訓已升格為判斷鐵律 1（總額一致不代表中間值也對）。

- [2026-09-26] **每日跌幅分布查詢**（v2.0 完成，手機版上線）
  - https://yaojing277.github.io/projects/drop/ ，輸入代號或名稱；資料 2025-12 起，每個交易日 14:30 更新。
  - 漲跌幅用**官方參考價**（原圖把 00878 除息缺口誤算為 −4.06% 暴跌）；`raw=1` 可還原原圖口徑。
  - 月檔約 350 KB（gzip 後約 125 KB），當月檔每日覆寫。**下一步：加入上櫃。**

- [2026-08-24] **ETF／個股 除息日發放日自動同步 Google 日曆**（v1.0 完成）
  - 機制與坑見「ETF／個股 除息日曆」。2026 已補齊 ETF 21 筆＋個股 12 次除息與發放。
  - 說「**除息日同步**」或「**檢查除息日**」即可接手；細節見 memory（[[project-etf-dividend-calendar]]）。

- [2026-08-19] **正二 ETF 每日漲跌分析**（v1.0 完成）
  - **00631L**（元大台灣50正2）vs **00685L**（群益臺灣加權正2）；引擎 `lev2_analysis.py`，
    產出 CLI／HTML 圖卡（xlsm `00_正二分析` 分頁已於 2026-12-04 刪除）。已部署 https://yaojing277.github.io/leverage-etf/ 。
  - 固定起日與分割還原的坑見「其他」。說「**續做正二分析**」或「**更新正二分析**」即可接手。

- [2026-07-12] **YouTube 影片 AI 摘要工具**（v4.0；摘要庫 91 部）
  - `yt_summary.py <網址>` 單部；`yt_auto_summary.py` 三頻道 RSS 新片自動摘要→部署→LINE 推短版（`--backfill N` 回補）；
    `yt_channel_summary.py <頻道網址>` 整頻道批次補完（已在摘要庫的自動跳過＝斷點續跑）。
  - 線上 https://yaojing277.github.io/yt-summaries/ ；`deploy_yt_summaries.sh` 一鍵部署。
  - **首次使用需先讓 claude CLI `/login` 一次**；OAuth **會過期**（`OAuth session expired`），
    失效時需本人重新登入，期間可由 Claude 讀 `.yt_transcript_cache/` 的逐字稿自行撰寫摘要再產頁。
  - 三類外部錯誤與節流瓶頸見「其他」。本機 `line_secrets.json` 已於 2026-12-09 建立（並備份到 `dotfiles`），LINE 推播可用。
  - [2026-12-13] **手機摘要佇列**（手機丟網址 → Mac 自己做摘要）＋**會員影片 `--cookies`**＋**本機閱讀站**，
    機制與坑見上方「手機摘要佇列」一節。⚠ 手機端的捷徑與 Apps Script 部署**仍待 Jimmy 自己完成**。
  - 說「**摘要這部**」＋網址即可；細節見 memory（[[feedback-yt-summary-trigger]]）。

- [2026-07-08] **MouseSideKey 保存與升格**（已完成）：私人 repo `yaojing277/mouse-side-key`
  ＋Google Drive zip 快照；重裝＝clone → 雙擊 `install.command`（[[reference-mousesidekey-backup]]）。
- [2026-07-04] **「更新股價」改為快照滾動**（已完成）：先複製最新 `Jimmy_YYMMDD` 為當天新分頁
  （**插於舊分頁左側**）再滾動 H~K，舊分頁保留為凍結月度快照；`--in-place` 保留舊行為。
  同期補「現金股利_公式版」C 欄發放日（觸發語「**更新股利**」）。
  （[[feedback_update_stock_price]]、[[feedback_update_dividend]]、[[project_dividend_payout_date_scrape]]）
- [2026-06-29] **持股月結 K 欄一鍵更新**（已完成）：說「**更新 K欄**」即可，不必指定分頁
  （`--sheet latest` 自動挑日期最新的 `Jimmy_YYMMDD`）。
  ⚠ `twse_hist.py` 對 TWSE `/rwd/` 間歇回假錯誤時自動 fallback `/exchangeReport/`。
  （[[feedback_update_k_column]]、[[project_twse_hist_endpoint_bug]]、[[project_jimmy260612_sheet]]）
- [2026-06-28] **ETF 報酬比較圖卡**（進行中）：5 檔 ETF 歷年「年度報酬率」（曆年、含息）比較，
  疊加大盤報酬指數虛線基準；已與 MoneyDJ 逐年交叉驗證。
  **下一步：包成一鍵 script（抓資料＋更新＋截圖）、可自訂 ETF 清單與年度區間。**
  說「**繼續 ETF 報酬比較**」即可接手（[[project_etf_return_compare]]）。
- [2026-06-26] **股價系統安全強化與 TWSE 取價遷移**（已完成）：LINE 金鑰改讀環境變數／GitHub Secrets，
  缺值即 `SystemExit`；歷史收盤與配息改用 TWSE/TPEx 官方、移除 Yahoo（美股不再支援）。
  **選用待辦**：換發 LINE channel token 與 repo 內嵌 PAT（舊明文仍在 git 歷史）。
  （[[project_stock_notify]]）
- [2026-05-30] **今彩539開獎分析**（進行中）：https://yaojing277.github.io/lotto539/ ；
  說「**繼續539分析專案**」即可接手。
- [2026-05-30] **台股族群漲跌幅圖表產生器**（進行中）：抓 Yahoo → HTML → Playwright 截圖 PNG；
  **下一階段整合成一鍵 script**。說「**繼續股票圖表產生器**」即可接手。
- [2026-04-25] **象棋麻將遊戲**（進行中）：單機熱座版 https://yaojing277.github.io/chess-mahjong/ ；
  **下一階段 Node.js + Socket.io 多人連線版**。說「**繼續象棋麻將專案**」即可接手。
- [2026-04-10] 整理 AI 導入流程與團隊開發規範
- [2025-07-17] WinForms 應用程式（ReceiptLocator）與製程相關系統開發
- [2025-06-17] C# MVC 架構學習
- [2025-03-24] Telerik RadGrid 與 Excel 匯出功能
- [2024-08 至今] 企業報支系統與簽核流程長期維護
