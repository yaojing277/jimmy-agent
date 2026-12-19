// 摘要私有閱讀站（yt_serve.py）
// 伺服器以環境變數指向 fixtures/yt_pub、fixtures/yt_priv（假資料），測試時不讀真的會員摘要。
const { test, expect } = require('@playwright/test');

test.beforeEach(async ({ page }) => {
  await page.route(/^https?:\/\/(?!127\.0\.0\.1)/, r => r.abort());   // 縮圖等外部請求一律擋
});

test('合併索引：公開＋會員，會員標 🔒，依日期新到舊', async ({ page }) => {
  await page.goto('/');
  await expect(page.locator('.sub')).toContainText('共 2 部，其中會員影片 1 部');
  const items = page.locator('a.item');
  await expect(items).toHaveCount(2);
  // 12/02 的會員片在 12/01 的公開片前面
  await expect(items.nth(0)).toContainText('測試會員摘要');
  await expect(items.nth(0).locator('.lock')).toHaveText('🔒會員');
  await expect(items.nth(1)).toContainText('測試公開摘要');
  await expect(items.nth(1).locator('.lock')).toHaveCount(0);
  await expect(items.nth(1)).toContainText('這是一句話摘要');
});

test('點公開摘要與會員摘要都能打開', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('link', { name: /測試公開摘要/ }).click();
  await expect(page).toHaveURL(/\/pub\/pub_demo\.html$/);
  await expect(page.getByRole('heading', { name: '測試公開摘要' })).toBeVisible();

  await page.goto('/');
  await page.getByRole('link', { name: /測試會員摘要/ }).click();
  await expect(page).toHaveURL(/\/priv\/20261202_demo\.html$/);
  await expect(page.getByRole('heading', { name: '測試會員摘要' })).toBeVisible();

  await page.goto('/');
  await page.getByRole('link', { name: /公開庫（依頻道與集數排序）/ }).click();
  await expect(page.getByRole('heading', { name: '公開摘要庫' })).toBeVisible();
});

test('只開放 /pub/ 與 /priv/，其他路徑一律 404', async ({ request }) => {
  expect((await request.get('/healthz')).status()).toBe(200);
  for (const p of ['/yt_serve.py', '/.git/config', '/pub/%2e%2e/%2e%2e/yt_serve.py']) {
    expect((await request.get(p)).status(), p).toBe(404);
  }
});
