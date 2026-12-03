import { test, expect } from '@playwright/test';
import { mkdir, writeFile } from 'node:fs/promises';

const query = '연차휴가는 몇 년 근속하면 가산되나요?';

// Retrieval tests must not reach a real answer API; generation is covered in answer.spec.ts.
test.beforeEach(async ({ page }) => {
  await page.route(/\/v1\/(models|chat\/completions)$/, (route) => route.abort());
});

test('real WebGPU search, sources, vector export, cached reload and mobile layout', async ({ page }) => {
  const errors: string[] = [];
  const modelRequests: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('request', (req) => {
    if (req.url().includes('huggingface.co/onnx-community/embeddinggemma-2-ONNX/')) {
      modelRequests.push(req.url());
    }
  });
  await page.goto('/');
  await expect(page.getByText('검색 준비 완료', { exact: true })).toBeVisible();
  await page.getByLabel('인사·노무 질문', { exact: true }).fill(query);
  const tick = Date.now();
  await page.getByRole('button', { name: '질문하기' }).click();
  await expect(page.getByRole('button', { name: '검색 취소' })).toBeVisible();
  await page.locator('.results, [data-role="search-error"]').first().waitFor({ state: 'visible', timeout: 840_000 });
  await expect(page.locator('[data-role="search-error"]')).toHaveCount(0);
  await expect(page.getByRole('heading', { name: /찾은 근거 후보/ })).toBeVisible();
  const firstRunMs = Date.now() - tick;
  const count = await page.locator('.source-card').count();
  expect(count).toBeGreaterThanOrEqual(10);
  expect(count).toBeLessThanOrEqual(15);
  await expect(page.locator('[data-role="search-error"]')).toHaveCount(0);
  const vector = await page.evaluate(() => (window as any).questionVector);
  expect(vector).toHaveLength(768);
  expect(vector.every(Number.isFinite)).toBe(true);
  expect(Math.abs(Math.hypot(...vector) - 1)).toBeLessThan(1e-3);
  const ids = await page.locator('.source-card code').allTextContents();
  expect(ids.slice(0, 5)).toContain('LSA-060');
  const link = page.locator('.source-card a').first();
  await expect(link).toHaveAttribute('href', /https:\/\/www.law.go.kr\/LSW\/lsInfoR.do/);
  // the side list opens the source in a dialog, with previous/next navigation
  await page.locator('.source-card .source-title').first().click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await expect(page.locator('.full-source')).not.toBeEmpty();
  await expect(page.getByRole('dialog')).toContainText(`1/${count}`);
  await page.getByRole('button', { name: '다음 근거' }).click();
  await expect(page.getByRole('dialog')).toContainText(`2/${count}`);
  await page.getByRole('button', { name: '닫기', exact: true }).click();
  await expect(page.getByRole('dialog')).not.toBeVisible();
  await mkdir('reports', { recursive: true });
  await writeFile('reports/browser-question-vector.json', JSON.stringify({ query, vector }, null, 2) + '\n');
  const desktopScreenshot = test.info().outputPath('retrieval-desktop.png');
  await page.screenshot({ path: desktopScreenshot, fullPage: true });

  const initialRequests = modelRequests.length;
  await page.reload();
  await expect(page.getByText('검색 준비 완료', { exact: true })).toBeVisible();
  await page.getByLabel('인사·노무 질문', { exact: true }).fill(query);
  const cachedTick = Date.now();
  await page.getByRole('button', { name: '질문하기' }).click();
  await page.locator('.results, [data-role="search-error"]').first().waitFor({ state: 'visible', timeout: 300_000 });
  await expect(page.locator('[data-role="search-error"]')).toHaveCount(0);
  await expect(page.getByRole('heading', { name: /찾은 근거 후보/ })).toBeVisible();
  const cachedRunMs = Date.now() - cachedTick;
  const cachedVector = await page.evaluate(() => (window as any).questionVector);
  const similarity = vector.reduce((sum: number, x: number, i: number) => sum + x * cachedVector[i], 0);
  expect(similarity).toBeGreaterThanOrEqual(0.99);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: test.info().outputPath('retrieval-mobile.png'), fullPage: true });
  expect(errors).toEqual([]);
  await writeFile('reports/browser-run.json', JSON.stringify({
    generatedAt: new Date().toISOString(), device: 'webgpu', query, firstRunMs, cachedRunMs,
    dimensions: vector.length, vectorNorm: Math.hypot(...vector), cachedSimilarity: similarity,
    topIds: ids, modelNetworkRequestsFirstRun: initialRequests,
    modelNetworkRequestsReload: modelRequests.length - initialRequests,
    pageErrors: errors, mobileOverflow: false,
    cacheStatus: await page.locator('.progress-card').innerText(),
  }, null, 2) + '\n');
});

test('invalid vectorstore shows recoverable error, not successful retrieval', async ({ page }) => {
  await page.route('**/vectorstore-meta.json', (route) => route.fulfill({
    contentType: 'application/json', body: JSON.stringify({ configDigest: 'invalid', corpusDigest: 'invalid' }),
  }));
  await page.goto('/');
  await expect(page.getByRole('alert')).toContainText('일치하지 않습니다');
  await expect(page.getByRole('button', { name: '다시 시도', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '질문하기' })).toBeDisabled();
});

test('cancel terminates model loading and keeps the UI responsive', async ({ page }) => {
  // Deliberate stalled download, separate from the real inference test above.
  await page.route('https://huggingface.co/**', async (route) => {
    await new Promise<void>((resolve) => page.once('close', () => resolve()));
    await route.abort().catch(() => {});
  });
  await page.goto('/');
  await expect(page.getByText('검색 준비 완료', { exact: true })).toBeVisible();
  await page.getByLabel('인사·노무 질문', { exact: true }).fill(query);
  const input = page.getByLabel('인사·노무 질문', { exact: true });
  await input.press('End');
  await input.press('Shift+Enter');
  await expect(input).toHaveValue(query + '\n');
  await input.dispatchEvent('keydown', { key: 'Enter', code: 'Enter', isComposing: true });
  await expect(page.getByRole('button', { name: '검색 취소', exact: true })).toHaveCount(0);
  await input.dispatchEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 229 });
  await expect(page.getByRole('button', { name: '검색 취소', exact: true })).toHaveCount(0);
  await input.fill(query);
  await input.press('Enter');
  await page.getByRole('button', { name: '검색 취소', exact: true }).click();
  await expect(page.getByRole('button', { name: '질문하기' })).toBeEnabled();
  await expect(page.getByLabel('인사·노무 질문', { exact: true })).toHaveValue(query);
});
