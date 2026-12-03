import { test, expect } from '@playwright/test';

/**
 * Connection presets (facilitator Qwen / Gemini own key / custom), against MOCKED endpoints.
 * Checks: preset fills address+model and clears the key, Gemini gets no ngrok header,
 * "models/<id>" names match, and the key never reaches localStorage.
 */
const GEMINI = 'https://generativelanguage.googleapis.com/v1beta/openai';
const FAKE_KEY = 'fake-key-for-test';

test('connection presets: Qwen default, Gemini with own key, custom', async ({ page }) => {
  const geminiHeaders: Record<string, string>[] = [];
  await page.route(`${GEMINI}/models`, (route) => {
    geminiHeaders.push(route.request().headers());
    return route.fulfill({ contentType: 'application/json', headers: { 'access-control-allow-origin': '*' },
      body: JSON.stringify({ data: [{ id: 'models/gemini-3.5-flash-lite' }, { id: 'models/gemini-3.5-flash' }] }) });
  });
  await page.goto('/');
  await page.getByRole('button', { name: /연결 설정/ }).click();
  const address = page.getByLabel('API 주소 (/v1까지)');
  const model = page.getByLabel('모델명');
  const key = page.getByLabel(/^API 키/);

  await expect(page.getByLabel('퍼실리테이터 서버 (Qwen 4B)')).toBeChecked();
  await expect(address).toHaveValue('https://gaming-finlike-directive.ngrok-free.dev/v1');
  await expect(model).toHaveValue('cyankiwi/Qwen3.5-4B-AWQ-4bit');

  await page.getByLabel('Gemini (본인 API 키)').check();
  await expect(address).toHaveValue(GEMINI);
  await expect(model).toHaveValue('gemini-3.5-flash-lite');
  await expect(key).toHaveValue('');
  await expect(key).toHaveAttribute('placeholder', /AI Studio/);
  await expect(page.getByRole('link', { name: 'Google AI Studio' })).toHaveAttribute('href', 'https://aistudio.google.com/apikey');

  await key.fill(FAKE_KEY);
  await page.getByRole('button', { name: '연결 확인' }).click();
  await expect(page.locator('.conn-status.ok')).toContainText('gemini-3.5-flash-lite');
  expect(geminiHeaders[0]['authorization']).toBe(`Bearer ${FAKE_KEY}`);
  expect(geminiHeaders[0]['ngrok-skip-browser-warning']).toBeUndefined();
  const stored = await page.evaluate(() => JSON.stringify(localStorage));
  expect(stored).not.toContain(FAKE_KEY);

  // switching back clears the key; reload keeps the chosen preset but not the key
  await page.getByLabel('Gemini (본인 API 키)').check();
  await page.reload();
  await expect(page.locator('.conn-chip')).toContainText('Gemini (키 필요)');
  await page.getByRole('button', { name: /연결 설정/ }).click();
  await expect(page.getByLabel('Gemini (본인 API 키)')).toBeChecked();
  await expect(page.getByLabel(/^API 키/)).toHaveValue('');

  await page.getByLabel('직접 입력 (OpenAI 호환 서버)').check();
  await expect(address).toHaveValue('');
  await address.fill('https://my-server.example/v1');
  await expect(page.getByLabel('직접 입력 (OpenAI 호환 서버)')).toBeChecked();
  await page.getByLabel('퍼실리테이터 서버 (Qwen 4B)').check();
  await expect(model).toHaveValue('cyankiwi/Qwen3.5-4B-AWQ-4bit');
});

test('compact workspace: reading size persists, settings stay in modal, mobile drawer closes', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByLabel('API 주소 (/v1까지)')).toHaveCount(0);
  const font = page.getByLabel('글자 크기');
  await expect(font).toHaveValue('13');
  await font.selectOption('12');
  await expect(page.locator('.app-shell')).toHaveCSS('--reading-size', '12px');
  await page.reload();
  await expect(font).toHaveValue('12');
  await expect(page.locator('.search-form textarea')).toHaveCSS('font-size', '12px');
  await page.getByRole('button', { name: '이용 안내', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('노무 길잡이 이용 안내');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator('.sidebar')).not.toBeVisible();
  await page.getByRole('button', { name: '추천 질문 모음 열기' }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.getByRole('button', { name: '추천 질문 닫기' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.locator('.sidebar')).not.toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const box = await page.getByRole('button', { name: '질문하기' }).boundingBox();
  expect(box!.y + box!.height).toBeLessThanOrEqual(844);
});

test('saved personal Colab is not silently relabeled as facilitator', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('labor-rag-connection-v1', JSON.stringify({
    baseUrl: 'https://battery-refusal-riches.ngrok-free.dev/v1', model: 'cyankiwi/Qwen3.5-4B-AWQ-4bit',
  })));
  await page.goto('/');
  await expect(page.locator('.conn-chip')).toContainText('개인 Colab');
  await page.getByRole('button', { name: /연결 설정/ }).click();
  await expect(page.getByLabel('직접 입력 (OpenAI 호환 서버)')).toBeChecked();
  await page.getByLabel('퍼실리테이터 서버 (Qwen 4B)').check();
  await expect(page.getByLabel('API 주소 (/v1까지)')).toHaveValue('https://gaming-finlike-directive.ngrok-free.dev/v1');
});
