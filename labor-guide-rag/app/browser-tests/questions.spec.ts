import { test, expect } from '@playwright/test';

test('balanced question library, useful domain rail and white supplied logo', async ({ page }) => {
  await page.goto('/');
  const rail = page.getByRole('navigation', { name: '주 메뉴' });
  await expect(rail.getByRole('button')).toHaveCount(3);
  const logo = rail.getByAltText('공인노무사 로고');
  await expect(logo).toBeVisible();
  await expect.poll(() => logo.evaluate((img) => (img as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  await expect(logo).toHaveCSS('filter', 'brightness(0) invert(1)');
  for (const id of ['A', 'B', 'C']) {
    await expect(page.locator(`.starter-group[data-domain="${id}"] li`)).toHaveCount(3);
    await expect(page.locator(`.question-library .question-category[data-domain="${id}"] li`)).toHaveCount(8);
  }
  await page.getByRole('button', { name: '출산·육아 추천 질문 열기' }).click();
  await expect(page.locator('.question-library .question-category')).toHaveCount(1);
  await page.locator('.question-library').getByRole('button', { name: /배우자 출산휴가/ }).click();
  await expect(page.getByLabel('인사·노무 질문', { exact: true })).toHaveValue(/배우자 출산전후휴가/);
  await expect(page.getByLabel('인사·노무 질문', { exact: true })).toBeFocused();
  await expect(page.getByRole('button', { name: '검색 취소', exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: '기업지원 추천 질문 열기' }).click();
  await expect(page.locator('.question-library')).toContainText('2026년 공식 안내책자 기준');
  await page.locator('.question-library').getByRole('button', { name: /대체인력지원금/ }).click();
  await expect(page.getByLabel('인사·노무 질문', { exact: true })).toHaveValue(/2026년 안내 기준/);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: '추천 질문 모음 열기' }).click();
  await expect(page.locator('.sidebar')).toBeVisible();
  await page.locator('.question-library').getByRole('button', { name: /근속연수별 연차/ }).click();
  await expect(page.locator('.sidebar')).not.toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
