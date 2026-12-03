import { test, expect } from '@playwright/test';

const GROUPS: [string, string, number][] = [
  ['contract', '근로계약', 5], ['wage', '임금', 5], ['leave', '휴가·근로시간', 5],
  ['harassment', '직장 내 괴롭힘', 5], ['maternity', '모성보호', 7], ['support', '정부지원', 8],
];

test('question popup: topic rail, pick fills input, closes by X / Esc / outside click', async ({ page }) => {
  await page.goto('/');
  const rail = page.getByRole('navigation', { name: '주 메뉴' });
  await expect(rail.getByRole('button')).toHaveCount(6);
  const logo = rail.getByAltText('공인노무사 로고');
  await expect(logo).toBeVisible();
  await expect(logo).toHaveCSS('filter', 'brightness(0) invert(1)');
  for (const [id] of GROUPS) await expect(page.locator(`.starter-group[data-domain="${id}"] li`)).toHaveCount(2);
  await expect(page.getByRole('button', { name: /추천 질문 모음 열기/ })).toContainText('35');
  await expect(page.locator('.sidebar .question-library')).toHaveCount(0);

  const input = page.getByLabel('인사·노무 질문', { exact: true });
  for (const [, name] of GROUPS) {
    await rail.getByRole('button', { name: `${name} 추천 질문 열기` }).click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await expect(page.locator('.question-library .question-category')).toHaveCount(1);
    await page.getByRole('button', { name: '추천 질문 닫기' }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);
  }

  await rail.getByRole('button', { name: '직장 내 괴롭힘 추천 질문 열기' }).click();
  await page.locator('.question-library').getByRole('button', { name: /괴롭힘의 기준/ }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(input).toHaveValue(/직장 내 괴롭힘/);
  await expect(input).toBeFocused();

  await rail.getByRole('button', { name: '정부지원 추천 질문 열기' }).click();
  await expect(page.locator('.question-library')).toContainText('2026년 공식 안내책자 기준');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);

  await rail.getByRole('button', { name: '임금 추천 질문 열기' }).click();
  await page.mouse.click(8, 8);
  await expect(page.getByRole('dialog')).toHaveCount(0);

  await page.getByRole('button', { name: /추천 질문 모음 열기/ }).click();
  await page.getByRole('dialog').getByRole('button', { name: /^전체/ }).click();
  await expect(page.locator('.question-library .question-category li')).toHaveCount(35);
  await page.keyboard.press('Escape');

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: '추천 질문 모음 열기' }).click();
  await page.locator('.question-library').getByRole('button', { name: /근속연수별 연차/ }).first().click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const last = await rail.getByRole('button').last().boundingBox();
  expect(last!.y + last!.height).toBeLessThanOrEqual(844);
});
