import { test, expect } from '@playwright/test';

const GROUPS: [string, string, number][] = [
  ['contract', '근로계약', 5], ['wage', '임금', 5], ['leave', '휴가·근로시간', 5],
  ['harassment', '직장 내 괴롭힘', 5], ['maternity', '모성보호', 7], ['support', '정부지원', 8],
];

test('six topic question library, useful topic rail and white supplied logo', async ({ page }) => {
  await page.goto('/');
  const rail = page.getByRole('navigation', { name: '주 메뉴' });
  await expect(rail.getByRole('button')).toHaveCount(6);
  const logo = rail.getByAltText('공인노무사 로고');
  await expect(logo).toBeVisible();
  await expect.poll(() => logo.evaluate((img) => (img as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  await expect(logo).toHaveCSS('filter', 'brightness(0) invert(1)');
  for (const [id, , count] of GROUPS) {
    // same number of starters from every topic on the first screen; the full list has them all
    await expect(page.locator(`.starter-group[data-domain="${id}"] li`)).toHaveCount(2);
    await expect(page.locator(`.question-library .question-category[data-domain="${id}"] li`)).toHaveCount(count);
  }
  await expect(page.getByRole('button', { name: /추천 질문 모음 열기/ })).toContainText('35');

  // every topic is reachable from the rail
  for (const [, name] of GROUPS) {
    await rail.getByRole('button', { name: `${name} 추천 질문 열기` }).click();
    await expect(page.locator('.question-library .question-category')).toHaveCount(1);
  }
  await rail.getByRole('button', { name: '직장 내 괴롭힘 추천 질문 열기' }).click();
  await page.locator('.question-library').getByRole('button', { name: /괴롭힘의 기준/ }).click();
  await expect(page.getByLabel('인사·노무 질문', { exact: true })).toHaveValue(/직장 내 괴롭힘/);
  await expect(page.getByLabel('인사·노무 질문', { exact: true })).toBeFocused();
  await expect(page.getByRole('button', { name: '검색 취소', exact: true })).toHaveCount(0);

  await rail.getByRole('button', { name: '정부지원 추천 질문 열기' }).click();
  await expect(page.locator('.question-library')).toContainText('2026년 공식 안내책자 기준');
  await page.locator('.question-library').getByRole('button', { name: /대체인력지원금/ }).click();
  await expect(page.getByLabel('인사·노무 질문', { exact: true })).toHaveValue(/2026년 안내 기준/);

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: '추천 질문 모음 열기' }).click();
  await expect(page.locator('.sidebar')).toBeVisible();
  await page.locator('.question-library').getByRole('button', { name: /근속연수별 연차/ }).click();
  await expect(page.locator('.sidebar')).not.toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  // the rail's six items must all fit on a phone-height screen
  const last = await rail.getByRole('button').last().boundingBox();
  expect(last!.y + last!.height).toBeLessThanOrEqual(844);
});
