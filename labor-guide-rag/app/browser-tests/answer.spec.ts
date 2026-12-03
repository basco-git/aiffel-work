import { test, expect, type Route } from '@playwright/test';
import { mkdir, writeFile } from 'node:fs/promises';

/**
 * Answer → citations → judge → human feedback, against a MOCK OpenAI-compatible API.
 * This verifies the app's wiring and error handling, not the real model's answer quality.
 */
const API = 'https://mock-llm.test/v1';
const MODEL = 'mock/qwen';
const DUMMY_KEY = 'dummy-test-value'; // fake value: verifies the key is never persisted
const question = '연차휴가는 몇 년 근속하면 가산되나요?';
const ANSWER = ['3년 이상 근속하면 최초 1년을 넘는 근속 2년마다 1일이 가산되고, 총 25일이 한도입니다 [LSA-060]. ',
  '근거에 없는 내용 [LSA-999]. 개별 사건은 전문가 검토가 필요합니다.'];
const JUDGE_OK = { grounded: true, noHalluc: true, cited: true, refusal: false, score: 85, comment: '조문으로 답했습니다.' };

type Mode = 'ok' | 'auth' | 'hang' | 'judge-bad';

test('answer flow with mock API: stream, citations, judge, feedback, errors, stop', async ({ page }) => {
  let mode: Mode = 'ok';
  const answerBodies: any[] = [];
  const judgeBodies: any[] = [];
  const pending: Route[] = [];
  await page.route(`${API}/models`, (route) => route.fulfill({
    contentType: 'application/json', headers: { 'access-control-allow-origin': '*' },
    body: JSON.stringify({ data: [{ id: MODEL }] }) }));
  await page.route(`${API}/chat/completions`, async (route) => {
    if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers: { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*' } });
    const body = route.request().postDataJSON();
    const cors = { 'access-control-allow-origin': '*' };
    if (body.stream) {
      answerBodies.push({ body, auth: route.request().headers()['authorization'] });
      if (mode === 'auth') return route.fulfill({ status: 401, headers: cors, body: 'unauthorized' });
      if (mode === 'hang') { pending.push(route); return; }
      const frames = ANSWER.map((c) => `data: ${JSON.stringify({ choices: [{ delta: { content: c } }] })}\n\n`).join('')
        + `data: ${JSON.stringify({ choices: [{ delta: {}, finish_reason: 'stop' }] })}\n\ndata: [DONE]\n\n`;
      return route.fulfill({ status: 200, headers: { ...cors, 'content-type': 'text/event-stream' }, body: frames });
    }
    judgeBodies.push(body);
    const content = mode === 'judge-bad' ? '{"grounded":"yes"}' : JSON.stringify(JUDGE_OK);
    return route.fulfill({ status: 200, headers: { ...cors, 'content-type': 'application/json' },
      body: JSON.stringify({ choices: [{ finish_reason: 'stop', message: { content } }] }) });
  });

  await page.goto('/');
  await expect(page.getByText('검색 준비 완료', { exact: true })).toBeVisible();
  // API settings live in a dialog opened from the top bar, not in the main flow
  await expect(page.getByLabel('API 주소 (/v1까지)')).toHaveCount(0);
  await page.getByRole('button', { name: /연결 설정/ }).click();
  await page.getByLabel('API 주소 (/v1까지)').fill(API);
  await page.getByLabel(/^API 키/).fill(DUMMY_KEY);
  await page.getByLabel('모델명').fill(MODEL);
  await page.getByRole('button', { name: '연결 확인' }).click();
  await expect(page.locator('.conn-status.ok')).toContainText(MODEL);
  await page.getByRole('button', { name: '닫기', exact: true }).click();
  await expect(page.locator('.conn-chip')).toContainText(MODEL);

  // 1) normal answer — the only real WebGPU embedding run in this test
  await page.getByLabel('인사·노무 질문', { exact: true }).fill(question);
  await page.getByRole('button', { name: '질문하기' }).click();
  await expect(page.locator('.answer-body')).toContainText('25일이 한도', { timeout: 840_000 });
  await expect(page.locator('.answer-body .cite', { hasText: 'LSA-060' })).toBeVisible();
  await expect(page.locator('.answer-body .bad-cite')).toContainText('LSA-999');
  await expect(page.getByText('프롬프트에 없던 ID 1개: LSA-999')).toBeVisible();
  await expect(page.locator('.judge-score strong')).toHaveText('85');
  await expect(page.locator('[data-role="search-error"]')).toHaveCount(0);

  // Recommended questions remain reachable after a response; browsing does not regenerate it.
  await page.getByRole('button', { name: '추천 질문 모음 열기' }).click();
  await expect(page.locator('.question-library .question-category li')).toHaveCount(35);
  await page.getByRole('dialog').getByRole('button', { name: /^정부지원/ }).click();
  await expect(page.locator('.question-library .question-category[data-domain="support"] li')).toHaveCount(8);
  await page.getByRole('button', { name: '추천 질문 닫기' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.locator('.answer-body')).toContainText('25일이 한도');
  expect(answerBodies).toHaveLength(1);

  // request contract: header + ID | section | URL in prompt, judge options
  const sent = answerBodies[0];
  expect(sent.auth).toBe(`Bearer ${DUMMY_KEY}`);
  expect(sent.body.model).toBe(MODEL);
  expect(sent.body.chat_template_kwargs).toEqual({ enable_thinking: false });
  expect(sent.body).toMatchObject({ temperature: 0, max_tokens: 1500 });
  const userMsg = sent.body.messages[1].content as string;
  expect(userMsg).toMatch(/\[LSA-060 \| [^|\n]+ \| https:\/\/www\.law\.go\.kr\/[^\]\n]+\]/);
  expect((userMsg.match(/^\[[A-Z0-9-]+ \| /gm) ?? []).length).toBe(8);
  expect(judgeBodies[0]).toMatchObject({ stream: false, temperature: 0, response_format: { type: 'json_object' } });

  // citation chip opens the source dialog
  await page.locator('.answer-body .cite', { hasText: 'LSA-060' }).click();
  await expect(page.getByRole('dialog')).toContainText('LSA-060');
  await page.getByRole('button', { name: '닫기', exact: true }).click();

  // side list marks cited / used sources
  await expect(page.locator('.source-card.is-cited code', { hasText: 'LSA-060' })).toBeVisible();
  await expect(page.locator('.source-card.is-used')).toHaveCount(7);

  // 2) human feedback: consent required, saved locally, shown next to the judge, exported, deleted
  await page.getByText('이 답변 평가하기').click();
  await page.getByLabel('👍 도움 됨').check();
  await page.getByLabel('자연스러움', { exact: true }).check();
  await page.getByLabel('원문과 일치 확인').check();
  await page.getByRole('button', { name: '피드백 저장' }).click();
  await expect(page.locator('.feedback-box [role="status"]')).toContainText('동의');
  await page.getByLabel(/localStorage\)에만 저장하는 데 동의/).check();
  await page.getByRole('button', { name: '피드백 저장' }).click();
  await expect(page.locator('.feedback-box [role="status"]')).toContainText('저장했습니다');
  await expect(page.getByRole('button', { name: /저장된 피드백/ })).toContainText('1');
  await page.getByRole('button', { name: /저장된 피드백/ }).click();
  await expect(page.locator('.feedback-table tbody tr')).toHaveCount(1);
  await expect(page.locator('.feedback-table tbody tr')).toContainText('85점');
  const stored = await page.evaluate(() => JSON.stringify({ ...localStorage }));
  expect(stored).not.toContain(DUMMY_KEY);
  expect(stored).toContain(MODEL);
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'JSON 내보내기' }).click();
  const file = await (await download).path();
  expect(file).toBeTruthy();
  await page.getByRole('button', { name: '닫기', exact: true }).click();

  // 3) judge failure keeps the answer
  mode = 'judge-bad';
  await page.getByRole('button', { name: '다시 생성' }).click();
  await expect(page.getByText(/판정 실패\(judgeError\)/)).toBeVisible();
  await expect(page.locator('.answer-body')).toContainText('25일이 한도');

  // 4) 401 shows auth banner with retry; retry after the server recovers succeeds
  mode = 'auth';
  await page.getByRole('button', { name: '다시 생성' }).click();
  const banner = page.locator('.answer-card .error-banner');
  await expect(banner).toContainText('인증 오류 401');
  mode = 'ok';
  await banner.getByRole('button', { name: '다시 시도' }).click();
  await expect(page.locator('.answer-body')).toContainText('25일이 한도');
  await expect(page.locator('.judge-score strong')).toHaveText('85');

  // 5) stop while waiting: UI recovers, no judge for a stopped answer
  mode = 'hang';
  await page.getByRole('button', { name: '다시 생성' }).click();
  await page.getByRole('button', { name: '답변 중지' }).click();
  await expect(page.getByText('답변을 중지했습니다.')).toBeVisible();
  await expect(page.getByText('중지된 답변은 자동 판정하지 않습니다.')).toBeVisible();
  await expect(page.getByRole('button', { name: '다시 생성' })).toBeEnabled();

  // delete feedback
  await page.getByRole('button', { name: /저장된 피드백/ }).click();
  await page.locator('.feedback-table').getByRole('button', { name: /피드백 삭제/ }).click();
  await expect(page.locator('.feedback-table')).toHaveCount(0);
  await page.getByRole('button', { name: '닫기', exact: true }).click();

  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: test.info().outputPath('answer-mobile.png'), fullPage: true });
  await mkdir('reports', { recursive: true });
  await writeFile('reports/answer-mock-run.json', JSON.stringify({
    generatedAt: new Date().toISOString(), api: 'MOCK (not the real model)',
    answerRequests: answerBodies.length, judgeRequests: judgeBodies.length,
    promptPassages: (userMsg.match(/^\[[A-Z0-9-]+ \| /gm) ?? []).length,
    checked: ['stream+citations', 'invented ID flagged', 'judge badge', 'feedback consent/save/export/delete',
      'judge failure keeps answer', '401 banner+retry', 'stop keeps UI', 'key not persisted', 'mobile no overflow'],
  }, null, 2) + '\n');
  pending.forEach((r) => r.abort().catch(() => {}));
});
