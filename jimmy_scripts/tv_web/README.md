# 電視網頁開發規範（BenQ 55SY700 內建瀏覽器）

2026-11-28 以 `probe.html` ＋ `probe_server.py` 實測（電視開頁面、結果回傳 Mac）。
重測：`python3 probe_server.py`，電視瀏覽器開 `http://<Mac IP>:8800`，回報寫入 `probe_reports.jsonl`（不進版控）。

## 瀏覽器身分

- User-Agent 自稱 **iPad iOS 5.1 Safari**，**是假的**。
- 錯誤訊息格式 `Uncaught exception: ReferenceError: Undefined variable: X` 是 **Opera Presto** 特有寫法（約 2012 年那一代）。
- `webosBrowserControlURLOnChanged`、`windowRaise` 兩個 ReferenceError 是**瀏覽器外殼自己注入的程式出錯**，不是頁面的錯，不用處理。
- **不要用 UA 判斷功能**，一律用功能偵測。

## 操作方式：虛擬滑鼠游標（最重要）

| 遙控器 | 網頁收到的事件 |
|---|---|
| ↑ ↓ ← → | `mousemove`（游標移動）／`mouseover`（游標移到元素上） |
| OK | `click`（在游標所在位置）＋被點元素 `focus` |
| 方向鍵、OK、返回 | **完全不觸發 `keydown`／`keypress`／`keyup`** |

- ❌ **不能自己接管方向鍵做焦點導航**（第一輪實測：按完所有鍵，0 筆按鍵事件）。
- ❌ **返回鍵攔不到**，會直接離開頁面 → 重要狀態要存在 URL hash 或 localStorage。
- ✅ 用 `:hover` 做「游標指到」的視覺回饋、`onclick` 做動作——就是一般滑鼠網頁的寫法。
- ✅ **點擊目標要大**：游標靠方向鍵慢慢移，實測一步約 6～27 px。按鈕至少 200×80（以 1280 寬計），彼此間距要夠。

## 版面

- 可視區 **1280×610**（再放大到 1920×1080 螢幕），**以 1280 寬設計**，字級至少 24px。
- `devicePixelRatio` = 1。

## 支援度

| 類別 | ✅ 可用 | ❌ 不可用 |
|---|---|---|
| JS 語法 | **只有 ES5**（`var`、`function`） | 箭頭函式、`let`／`const`、模板字串、`class`、解構、`async`、`?.` |
| JS API | JSON、`querySelector`、`classList`、localStorage、**WebSocket**、Canvas 2D、SVG、XMLHttpRequest | **Promise、fetch**、`requestAnimationFrame`、WebGL |
| CSS | **Flexbox**、transition、transform | **Grid**、CSS 變數 |
| 媒體 | `<video>` MP4 | — |

⚠ **一行 ES6 就會讓整個 `<script>` 語法錯誤、什麼都不跑**，而且畫面上不會有任何提示。
Mac 上的現代瀏覽器跑得動不代表電視跑得動——**驗證一律在電視上開**，並沿用 probe 的做法：
頁面一載入就回傳一筆「已載入」、`window.onerror` 回傳錯誤，沒收到就是整段死掉。

## 效能（同一份程式與 Mac 比）

| 測試 | 電視 | Mac |
|---|---|---|
| JS 迴圈 200 萬次 | 640～800 ms | 2 ms |
| 建立 1000 個 DOM | 約 80 ms | 3 ms |
| 動畫幀率 | 55～60 fps（首次載入 29） | 75 fps |

→ **運算放在 Mac／伺服器先算好**，電視只負責顯示；資料用 XHR 拿已排好版的小 JSON 或 HTML 片段；
動畫用 CSS transition（還算順），不要用 JS 逐幀改樣式；DOM 一次最多數百個元素。
