import test from 'node:test';
import assert from 'node:assert/strict';
import { annualLeaveLongService, annualLeaveFirstYear, nightHours, premiumPay, severanceMinimum, detectAndCalculate, formatCalcForPrompt } from '../shared/calc.mjs';

test('long-service leave follows LSA-060 ④ with the 25-day cap', () => {
  assert.deepEqual([1, 2, 3, 4, 5, 7, 9, 15, 19, 21, 25, 40].map((y) => annualLeaveLongService(y).total),
    [15, 15, 16, 16, 17, 18, 19, 22, 24, 25, 25, 25]); // matches the MOEL guide table (p.105)
  assert.throws(() => annualLeaveLongService(0));
});

test('first-year leave: 1 day per fully attended month', () => {
  assert.equal(annualLeaveFirstYear(3).total, 3);
  assert.throws(() => annualLeaveFirstYear(12));
});

test('night overlap with 22:00–06:00', () => {
  assert.equal(nightHours(22, 4), 4);
  assert.equal(nightHours(20, 4), 2);
  assert.equal(nightHours(5, 3), 1);
  assert.equal(nightHours(9, 3), 0);
});

test('premium pay: overtime+night stack; small workplaces get no premium', () => {
  const r = premiumPay({ hourly: 12000, hours: 4, overtime: true, nightHrs: 4, size: 20 });
  assert.equal(r.total, 96000); assert.equal(r.premiums, 48000);
  assert.equal(premiumPay({ hourly: 18000, hours: 3, overtime: true, size: 20 }).total, 81000);
  const small = premiumPay({ hourly: 10000, hours: 2, overtime: true, size: 4 });
  assert.equal(small.total, 20000); assert.equal(small.premiumsApply, false);
  assert.equal(premiumPay({ hourly: 10000, hours: 10, holiday: true }).premiums, 10000 * 8 * 0.5 + 10000 * 2);
});

test('severance minimum = average daily wage × 30 × years; under 1 year rejected', () => {
  assert.equal(severanceMinimum({ avgDailyWage: 150000, years: 1 }).total, 4500000);
  assert.throws(() => severanceMinimum({ avgDailyWage: 150000, years: 0.5 }));
});

test('detects the five user calculation questions with expected results', () => {
  const cases = [
    ['매년 80% 이상 출근한 근로자가 근속 만 21년을 채웠습니다. 이때 새로 발생하는 연차유급휴가는 며칠일까요?', 'leave_long_service', '25일'],
    ['통상시급 12,000원인 근로자가 오후 10시부터 4시간 연장근로를 했습니다(상시 20명 사업장). 이 시간은 연장근로이면서 야간근로입니다. 지급할 금액은?', 'premium_pay', '96,000원 (가산분만 48,000원)'],
    ['통상시급 18,000원인 근로자가 이번 주 연장근로를 3시간 했습니다(상시 20명 사업장). 이 3시간에 대해 지급할 금액(가산분 포함)은?', 'premium_pay', '81,000원 (가산분만 27,000원)'],
    ['입사 후 3개월 동안 매달 개근한 신입사원(입사 1년미만)에게 지금까지 발생한 연차는 총 몇일일까요?', 'leave_first_year', '3일'],
    ['1일 평균임금이 150,000원인 근로자가 정확히 1년 근무하고 퇴직했습니다. 법정 퇴직금은 얼마일까요?', 'severance', '4,500,000원 이상'],
  ];
  for (const [q, type, result] of cases) {
    const c = detectAndCalculate(q);
    assert.ok(c, q); assert.equal(c.type, type, q); assert.equal(c.result, result, q);
    assert.ok(c.assumptions.length && c.evidence.length);
    assert.match(formatCalcForPrompt(c), /\[앱 계산 결과 \|/);
  }
});

test('non-calculation and incomplete questions are not calculated', () => {
  for (const q of ['연차휴가 관리방법 중 입사일 기준과 회계년도 기준의 차이와 부여방법', '당사자가 합의하면 1주에 최대 몇 시간까지 연장근로를 할 수 있을까요?',
    '연장근로 수당은 어떻게 계산하나요?', '내일 서울 날씨 알려줘', '퇴직금은 얼마인가요?']) {
    assert.equal(detectAndCalculate(q), null, q);
  }
});

test('prompt block lists only evidence IDs that are in the prompt context', () => {
  const c = detectAndCalculate('통상시급 18,000원인 근로자가 이번 주 연장근로를 3시간 했습니다(상시 20명 사업장). 지급할 금액은?');
  assert.deepEqual(c.evidence, ['LSA-056', 'LSA-011', 'LSA-DECREE-007-APPX1']);
  assert.match(formatCalcForPrompt(c, ['LSA-053', 'LSA-056']), /근거 조문 ID: LSA-056$/m);
  assert.doesNotMatch(formatCalcForPrompt(c, ['LSA-053']), /근거 조문 ID/);
  assert.match(formatCalcForPrompt(c), /LSA-011/); // no context given → unchanged
});

test('missing size is stated as an assumption, not silently ignored', () => {
  const c = detectAndCalculate('시급 10,000원인 직원이 2시간 연장근로를 했습니다. 얼마를 줘야 하나요?');
  assert.equal(c.result, '30,000원 (가산분만 10,000원)');
  assert.ok(c.assumptions.some((a) => a.includes('5명 이상으로 가정')));
});
