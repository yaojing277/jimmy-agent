/**
 * yt_queue_appscript.gs —— 手機捷徑把 YouTube 網址排入「摘要佇列」的收件端點
 *
 * 為什麼要這一層：iOS 捷徑無法方便地做 Google OAuth，但可以打一個 URL。
 * Apps Script 以「你本人」的身份執行，所以不必再處理任何憑證。
 *
 * 部署（在「股價試算」試算表裡做）
 * ------------------------------------------------
 * 1. 擴充功能 → Apps Script，貼上本檔內容
 * 2. 把 SECRET 改成一串只有你知道的隨機字（下方有產生指令）
 * 3. 部署 → 新增部署作業 → 類型「網頁應用程式」
 *      執行身分：我
 *      具有存取權的使用者：**任何人**（捷徑沒有登入狀態，只能這樣）
 * 4. 複製那個 /exec 網址，填進 iOS 捷徑
 * 5. 把網址與密鑰記進 jimmy_scripts/yt_queue_secrets.json（**不進版控**，
 *    由 backup_private.sh 備份到私人 dotfiles），格式：
 *      {
 *        "exec_url": "https://script.google.com/macros/s/<部署ID>/exec",
 *        "secret":   "<上面那串隨機字>",
 *        "deployed": "YYYY-MM-DD"
 *      }
 *    ⚠ 這個網址**無法重新產生**——重新部署會換成新的一個，手機捷徑就得跟著改。
 *    所以它不屬於「憑證能重發、不必備份」那一類。
 *
 * 📌 Mac 端完全用不到這兩個值（取件走 Service Account），它們只給手機捷徑用。
 *
 * ⚠ 「任何人」＝網址等於鑰匙。所以一定要帶 SECRET，並且：
 *    - 這支腳本**只會 append 一列到「摘要佇列」**，不讀也不改其他分頁
 *    - SECRET 不符一律回 403，不透露任何內容
 *    - 不要把 /exec 網址或 SECRET 貼進任何公開的地方（本 repo 是 Public）
 *
 * 產生 SECRET：
 *    python3 -c "import secrets; print(secrets.token_urlsafe(24))"
 */

const SECRET = "改成你自己的隨機字串";   // ⚠ 絕對不要留預設值
const TAB = "摘要佇列";

function doGet(e) { return handle(e); }
function doPost(e) { return handle(e); }

function handle(e) {
  const p = (e && e.parameter) || {};
  if (p.key !== SECRET) {
    return out({ ok: false, error: "forbidden" }, 403);
  }
  const url = (p.url || "").trim();
  if (!/^https?:\/\/(www\.)?(youtube\.com|youtu\.be|m\.youtube\.com)\//.test(url)) {
    // 只收 YouTube 網址：捷徑有時會把整段分享文字送過來
    const m = url.match(/(?:v=|youtu\.be\/|shorts\/)([A-Za-z0-9_-]{11})/);
    if (!m) return out({ ok: false, error: "not a youtube url" }, 400);
  }
  const sh = SpreadsheetApp.getActive().getSheetByName(TAB);
  if (!sh) return out({ ok: false, error: "tab not found" }, 500);

  const now = Utilities.formatDate(new Date(), "Asia/Taipei", "yyyy-MM-dd HH:mm");
  sh.appendRow([now, url, "待處理", "", ""]);
  return out({ ok: true, queued: url, at: now });
}

function out(obj, code) {
  // Apps Script 的 Web App 無法自訂 HTTP 狀態碼，狀態放在 JSON 裡
  return ContentService
    .createTextOutput(JSON.stringify(Object.assign({ status: code || 200 }, obj)))
    .setMimeType(ContentService.MimeType.JSON);
}
