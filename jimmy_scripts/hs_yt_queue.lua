-- hs_yt_queue.lua（Hammerspoon 模組）
-- 每 5 分鐘取件一次「股價試算／摘要佇列」，有待處理就跑 yt_queue_watch.py run。
--
-- ⚠ 為什麼用 Hammerspoon 而不是 launchd：
--   launchd 叫起的程序受 macOS TCC 限制,**讀不到 ~/Downloads 底下任何檔案**
--   （wealth_sync 與 router_traffic 都因此必須完全自足、安裝到 Application Support）。
--   但摘要必須在 repo 裡跑（要寫 yt_summaries/、要呼叫 deploy_yt_summaries.sh）,
--   所以改用 Hammerspoon —— 它是一般 GUI App,有使用者層級的檔案存取權。
--
-- 安裝（符號連結,改完即生效,不必再複製一次）：
--   ln -sf /Users/jimmy/Downloads/jimmy-agent/jimmy_scripts/hs_yt_queue.lua ~/.hammerspoon/hs_yt_queue.lua
--   並在 ~/.hammerspoon/init.lua 末端 require（install 區塊已處理）
--
-- 手動立刻取件：⌃⌥⌘Y（不必等下一個週期）

local M = {}

local SCRIPT   = "/Users/jimmy/Downloads/jimmy-agent/jimmy_scripts/yt_queue_watch.py"
local WORKDIR  = "/Users/jimmy/Downloads/jimmy-agent/jimmy_scripts"
local LOG      = os.getenv("HOME") .. "/Library/Logs/yt_queue_watch.log"
local INTERVAL = 300    -- 秒
local LIMIT    = 3      -- 每輪最多幾部（claude 用量每個重置週期約 12~13 部）

local task = nil        -- 進行中的 task；一次只准一個

local function log(line)
  local f = io.open(LOG, "a")
  if f then
    f:write(os.date("[%Y-%m-%d %H:%M:%S] ") .. line .. "\n")
    f:close()
  end
end

-- 沒網路就別叫起整套 Python（省得每 5 分鐘在日誌留一筆連線失敗）
local function online()
  return hs.network.reachability.internet():status()
       & hs.network.reachability.flags.reachable ~= 0
end

function M.runNow(manual)
  if task and task:isRunning() then
    if manual then hs.alert.show("摘要佇列：上一輪還在跑") end
    log("上一輪仍在執行,略過本次")
    return
  end
  if not online() then
    if manual then hs.alert.show("摘要佇列：目前沒有網路") end
    return
  end

  -- ⚠ PATH 一律自己補齊,不要指望 profile。
  --   hs.task 給的環境 PATH 很精簡,而 `zsh -lc`(登入但非互動)**不讀 .zshrc**
  --   —— ~/.local/bin 正是在那裡加的,於是 yt_summary.py「找不到 claude CLI」。
  --   2026-12-12 實測:同一行從終端機跑會成功(它繼承了你 shell 的 PATH),
  --   從 Hammerspoon 叫就失敗。這就是「在我這明明能跑」的來源。
  local cmd = string.format(
    "export PATH=\"$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH\" && "
    .. "cd %q && /usr/bin/python3 -u -W ignore %q run --limit %d 2>&1",
    WORKDIR, SCRIPT, LIMIT)
  task = hs.task.new("/bin/zsh", function(rc, out, err)
    local body = (out or "") .. (err or "")
    -- 佇列空的是常態,不必每 5 分鐘記一行
    if not body:find("佇列沒有待處理項目") then
      log(string.format("rc=%d\n%s", rc, body))
    end
    local done = body:match("本輪完成 (%d+) 筆")
    if manual then
      hs.alert.show("摘要佇列：" .. (body:find("佇列沒有待處理項目")
        and "沒有待處理" or ("本輪完成 " .. (done or "?") .. " 筆")))
    end
    task = nil
  end, {"-lc", cmd})
  task:start()
  if manual then hs.alert.show("摘要佇列：開始取件…") end
end

-- ── 摘要庫私有閱讀站（yt_serve.py）──────────────────────────
-- 公開庫在 GitHub Pages（全世界可讀）,所以會員影片摘要不能放上去。
-- 這個站只綁 127.0.0.1（2026-12-12 Tailscale 已移除）,給本機閱讀用。
-- ⚠ 同樣不能用 launchd（TCC 讀不到 ~/Downloads）,所以也掛在這裡。
local SERVE      = "/Users/jimmy/Downloads/jimmy-agent/jimmy_scripts/yt_serve.py"
local SERVE_PORT = 8767
local serveTask  = nil

local function serveAlive()
  -- 用 healthz 判斷「真的在服務」,不是只看 task 還在
  --（process 活著但卡住的狀況,只看 isRunning 會是假綠燈）
  local _, ok = hs.execute(string.format(
    "/usr/bin/curl -s -m 2 -o /dev/null http://127.0.0.1:%d/healthz", SERVE_PORT))
  return ok
end

function M.ensureServe()
  if serveAlive() then return end
  if serveTask and serveTask:isRunning() then serveTask:terminate() end
  local cmd = string.format(
    "export PATH=\"$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH\" && "
    .. "/usr/bin/python3 -u -W ignore %q --port %d 2>&1", SERVE, SERVE_PORT)
  serveTask = hs.task.new("/bin/zsh", function(rc, out, err)
    log("閱讀站結束 rc=" .. tostring(rc) .. "\n" .. (out or "") .. (err or ""))
    serveTask = nil
  end, {"-lc", cmd})
  serveTask:start()
  log("閱讀站已啟動（port " .. SERVE_PORT .. "）")
end

M.timer = hs.timer.doEvery(INTERVAL, function()
  M.ensureServe()
  M.runNow(false)
end)
-- ⚠ timer 要存在模組的欄位上,不能用區域變數 —— 會被 GC 掉而靜默停擺
--   （claude_hotkey 那支踩過同一個坑）。

M.hotkey = hs.hotkey.bind({"ctrl", "alt", "cmd"}, "y", function() M.runNow(true) end)

M.ensureServe()   -- 載入時就把閱讀站帶起來,不必等第一個週期
log("hs_yt_queue 已載入（每 " .. INTERVAL .. " 秒取件一次,⌃⌥⌘Y 立即取件,閱讀站 port 8767）")
return M
