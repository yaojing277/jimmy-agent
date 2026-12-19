// 象棋麻將多人連線（chess_mahjong_server）
// 兩個獨立瀏覽器（兩個玩家）連同一台本機伺服器：建房 → 加入 → 開局 → 摸牌 → 打牌 → 下家跳過 → 下家摸牌
// 發牌是隨機的，摸牌或打牌時可能直接胡牌（機率很低）；遇到就請房主「再來一局」重來，最多 5 次。
const { test, expect } = require('@playwright/test');

async function openPlayer(browser, name) {
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  await page.goto('/');
  await page.locator('#player-name').fill(name);
  return { ctx, page };
}

/** 回傳目前「摸牌」鈕可按的那一方（輪到誰摸牌） */
async function whoseDraw(players) {
  for (let t = 0; t < 50; t++) {
    for (const p of players) {
      if (await p.page.locator('#draw-btn').isEnabled()) return p;
    }
    await players[0].page.waitForTimeout(100);
  }
  throw new Error('沒有任何一方可以摸牌');
}

const won = p => p.page.locator('#win-overlay.show').isVisible();

test('兩人建房、加入、開局並完成一輪摸打', async ({ browser }) => {
  const a = await openPlayer(browser, '甲');
  const b = await openPlayer(browser, '乙');
  try {
    // 建房
    await a.page.getByRole('button', { name: '建立新房間' }).click();
    const code = a.page.locator('#display-room-code');
    await expect(code).toHaveText(/^[A-Z2-9]{4}$/);
    const roomId = await code.textContent();
    await expect(a.page.locator('#start-btn')).toBeDisabled();   // 只有一人不能開始

    // 加入
    await b.page.locator('#room-code-input').fill(roomId);
    await b.page.getByRole('button', { name: '加入房間' }).click();
    await expect(b.page.locator('#display-room-code')).toHaveText(roomId);
    await expect(a.page.locator('#player-list-waiting li')).toHaveCount(2);
    await expect(a.page.locator('#start-btn')).toBeEnabled();

    // 開局：各發 4 張，牌堆 32 − 8 = 24
    await a.page.getByRole('button', { name: '開始遊戲' }).click();
    for (const p of [a, b]) {
      await expect(p.page.locator('#game-screen')).toBeVisible();
      await expect(p.page.locator('#deck-count')).toHaveText('牌堆剩餘：24 張');
      await expect(p.page.locator('.me-panel .piece')).toHaveCount(4);
      // 看不到對手的牌
      await expect(p.page.locator('.player-panel:not(.me-panel) .piece.hidden')).toHaveCount(4);
    }

    let done = false;
    for (let attempt = 1; attempt <= 5 && !done; attempt++) {
      const players = [a, b];
      const cur = await whoseDraw(players);
      const next = cur === a ? b : a;
      await expect(next.page.locator('#draw-btn')).toBeDisabled();

      // 摸牌 → 手牌 5 張
      await cur.page.getByRole('button', { name: '摸牌' }).click();
      await expect(cur.page.locator('.me-panel .piece')).toHaveCount(5);
      if (await won(cur) || await won(next)) {
        await a.page.getByRole('button', { name: '再來一局' }).click();
        continue;
      }
      await expect(cur.page.locator('#status-msg')).toHaveText('點擊手牌打出一張');

      // 打出一張 → 手牌 4 張、下家可以吃或跳過
      await cur.page.locator('.me-panel .piece.selectable').first().click();
      await expect(cur.page.locator('.me-panel .piece')).toHaveCount(4);
      // 等到「下家可以吃牌」或「有人胡牌（放砲）」其中之一
      await expect(next.page.locator('#eat-controls').or(next.page.locator('#win-overlay.show')))
        .toBeVisible();
      if (await won(cur) || await won(next)) {
        await a.page.getByRole('button', { name: '再來一局' }).click();
        continue;
      }
      await expect(next.page.locator('#eat-controls')).toBeVisible();
      await expect(next.page.locator('#discard-rows .piece')).toHaveCount(1);

      // 下家跳過 → 輪到下家摸牌
      await next.page.getByRole('button', { name: '跳過' }).click();
      await expect(next.page.locator('#draw-btn')).toBeEnabled();
      await expect(cur.page.locator('#draw-btn')).toBeDisabled();
      await expect(next.page.locator('#turn-info')).toHaveText('輪到你 – 摸牌');
      done = true;
    }
    expect(done, '連續 5 局都在第一輪就胡牌，無法走完流程').toBe(true);
  } finally {
    await a.ctx.close();
    await b.ctx.close();
  }
});

test('房間代碼錯誤時顯示錯誤訊息', async ({ browser }) => {
  const p = await openPlayer(browser, '丙');
  try {
    await p.page.locator('#room-code-input').fill('ZZZZ');
    await p.page.getByRole('button', { name: '加入房間' }).click();
    await expect(p.page.locator('#lobby-error')).toHaveText('找不到房間，請確認代碼');
    await expect(p.page.locator('#lobby-screen')).toBeVisible();
  } finally {
    await p.ctx.close();
  }
});
