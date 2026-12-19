// Playwright E2E 設定（2026-12-19）
// 涵蓋三個本機網頁：跌幅分布查詢、象棋麻將多人連線、摘要私有閱讀站。
// 全部只用本機伺服器＋假資料，不連正式網址、不讀會員摘要、不寫任何雲端資料。
const path = require('path');
const { defineConfig, devices } = require('@playwright/test');

const ROOT = path.resolve(__dirname, '..', '..');           // jimmy-agent/
const FIX = path.join(__dirname, 'tests', 'e2e', 'fixtures');
// ⚠ 解譯器寫絕對路徑（CLAUDE.md：加寬 PATH 會換掉解譯器）
const PY = '/usr/bin/python3';
const NODE = process.execPath;                              // 跑 Playwright 的那支 node

// 埠號刻意避開日常使用的 8765／8766／8767／3000，測試與平常開著的服務不會互撞
const PORT = { drop: 8131, chess: 3131, yt: 8137 };

module.exports = defineConfig({
  testDir: './tests/e2e',
  timeout: 30_000,
  fullyParallel: false,
  workers: 1,
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'drop', testMatch: /drop_stats\.spec\.js/,
      use: { ...devices['Desktop Chrome'], baseURL: `http://127.0.0.1:${PORT.drop}` } },
    { name: 'chess', testMatch: /chess_mahjong\.spec\.js/,
      use: { ...devices['Desktop Chrome'], baseURL: `http://127.0.0.1:${PORT.chess}` } },
    { name: 'yt', testMatch: /yt_serve\.spec\.js/,
      use: { ...devices['Desktop Chrome'], baseURL: `http://127.0.0.1:${PORT.yt}` } },
  ],
  webServer: [
    { // 跌幅查詢：靜態提供 docs/，資料（data/*.json）由測試以假資料攔截
      command: `${PY} -m http.server ${PORT.drop} --bind 127.0.0.1 --directory "${path.join(ROOT, 'docs')}"`,
      url: `http://127.0.0.1:${PORT.drop}/drop_stats_web.html`,
      reuseExistingServer: false, timeout: 20_000,
    },
    { // 象棋麻將：真的啟動 Node 伺服器（房間只存在記憶體，測完即丟）
      command: `"${NODE}" "${path.join(ROOT, 'jimmy_scripts', 'chess_mahjong_server', 'server.js')}"`,
      url: `http://127.0.0.1:${PORT.chess}/`,
      env: { PORT: String(PORT.chess) },
      reuseExistingServer: false, timeout: 20_000,
    },
    { // 摘要閱讀站：指向假資料夾，測試時不讀真的會員摘要
      command: `${PY} "${path.join(ROOT, 'jimmy_scripts', 'yt_serve.py')}" --port ${PORT.yt}`,
      url: `http://127.0.0.1:${PORT.yt}/healthz`,
      env: { YT_SERVE_PUB: path.join(FIX, 'yt_pub'), YT_SERVE_PRIV: path.join(FIX, 'yt_priv') },
      reuseExistingServer: false, timeout: 20_000,
    },
  ],
});
