// 跌幅分布查詢（docs/drop_stats_web.html）
// 資料一律用 fixtures/drop_data 的假月檔（5 個交易日），不打 GitHub Pages 的正式資料。
//
// 預期值是手算的，不是跑程式得到的（判斷鐵律 1：驗證只能用沒有參與推導的數字）：
//   9901 逐日漲跌幅 +1.0 / -0.5 / -1.5 / -3.0 / -8.0
//   → 總交易日 5、下跌 4；預設區間 1,2,4 各落 1 天（各 25.0%）
//   → 含息報酬 1.01×0.995×0.985×0.97×0.92 − 1 = −11.66%
//   0050 每天 +1.0 → 1.01^5 − 1 = +5.10% → 9901「落後」0050
const path = require('path');
const fs = require('fs');
const { test, expect } = require('@playwright/test');

const DATA = path.join(__dirname, 'fixtures', 'drop_data');

test.beforeEach(async ({ page }) => {
  // 只放行本機；任何外部請求直接擋掉，確保不會碰到正式網站
  await page.route(/^https?:\/\/(?!127\.0\.0\.1)/, r => r.abort());
  await page.route('**/data/*.json*', async route => {
    const name = new URL(route.request().url()).pathname.split('/').pop();
    const file = path.join(DATA, name);
    if (!fs.existsSync(file)) return route.fulfill({ status: 404, body: '' });
    return route.fulfill({ contentType: 'application/json', body: fs.readFileSync(file) });
  });
  await page.goto('/drop_stats_web.html');
  await expect(page.locator('#out')).toContainText('資料到 2026-01-09');
});

test('輸入代號 → 計算 → 顯示跌幅分布與對照', async ({ page }) => {
  await page.locator('#code').fill('9901');
  await page.getByRole('button', { name: '計算' }).click();

  const card = page.locator('.card');
  await expect(card).toBeVisible();
  await expect(card.locator('h1')).toContainText('9901');
  await expect(card.locator('h1')).toContainText('測試甲');
  await expect(card.locator('.period')).toContainText('總交易日 5 天（下跌 4 天）');
  await expect(card.locator('.kpis')).toContainText('-11.66%');
  await expect(card.locator('.kpis')).toContainText('88.32');
  await expect(card.locator('.kpis')).toContainText('（0050 為 5.10%）');
  await expect(card.locator('.banner')).toHaveText('2026 期間績效落後 0050');
  await expect(card.locator('.ud .up')).toContainText('+1.00%');
  await expect(card.locator('.ud .dn')).toContainText('-8.00%');

  // 四個區間各 1 天、各占 25.0%
  const rows = card.locator('table tr').filter({ has: page.locator('td') });
  await expect(rows).toHaveCount(4);
  for (let i = 0; i < 4; i++) {
    await expect(rows.nth(i).locator('.num')).toHaveText('1 天');
    await expect(rows.nth(i).locator('.pct')).toHaveText('25.0%');
  }
  await expect(rows.nth(3).locator('.note')).toContainText('01/09');

  // 網址會記住查詢條件，可直接分享
  await expect(page).toHaveURL(/\?code=9901$/);
});

test('輸入名稱也能查到同一檔', async ({ page }) => {
  await page.locator('#code').fill('測試甲');
  await page.getByRole('button', { name: '計算' }).click();
  await expect(page.locator('#code')).toHaveValue('9901');
  await expect(page.locator('.card .period')).toContainText('總交易日 5 天');
});

test('查無代號時顯示錯誤，不顯示圖卡', async ({ page }) => {
  await page.locator('#code').fill('XXXX');
  await page.getByRole('button', { name: '計算' }).click();
  await expect(page.locator('#out .msg.err')).toContainText('查無 XXXX 的資料');
  await expect(page.locator('.card')).toHaveCount(0);
});
