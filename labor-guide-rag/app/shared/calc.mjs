/**
 * Deterministic labour-law calculators (Korean Labor Standards Act etc.).
 * Rules come from collected statute text (LSA-060, LSA-056, RETIREMENT-008, LSA-011 + Decree appendix 1).
 * The parser is deliberately conservative: when a needed number is missing it returns null
 * instead of guessing. Results are minimum statutory amounts under the stated assumptions.
 */
const won = (n) => `${Math.round(n).toLocaleString('ko-KR')}원`;
const num = (s) => Number(String(s).replace(/,/g, ''));

/** LSA-060 ①②④: years ≥ 1 with ≥80% attendance → 15 + floor((years-1)/2), cap 25. */
export function annualLeaveLongService(years) {
  if (!Number.isInteger(years) || years < 1 || years > 60) throw new Error('근속연수는 1~60 정수여야 합니다.');
  const extra = Math.floor((years - 1) / 2);
  const total = Math.min(15 + extra, 25);
  return { total, extra, capped: 15 + extra > 25 };
}

/** LSA-060 ②: under one year, 1 day per fully attended month (max 11 in the first year). */
export function annualLeaveFirstYear(months) {
  if (!Number.isInteger(months) || months < 0 || months > 11) throw new Error('1년 미만 개근 개월 수는 0~11이어야 합니다.');
  return { total: months };
}

/** Overlap (hours) of [start, start+hours) with 22:00–06:00. */
export function nightHours(startHour, hours) {
  let night = 0;
  for (let t = 0; t < hours * 60; t++) {
    const h = ((startHour * 60 + t) / 60) % 24;
    if (h >= 22 || h < 6) night++;
  }
  return night / 60;
}

/** LSA-056: overtime 50%, night 50%, holiday 50% (≤8h) / 100% (>8h) of ordinary hourly wage. */
export function premiumPay({ hourly, hours, overtime = false, nightHrs = 0, holiday = false, size = null }) {
  if (!(hourly > 0) || !(hours > 0) || hours > 24) throw new Error('시급과 시간은 양수여야 합니다(하루 24시간 이하).');
  if (nightHrs < 0 || nightHrs > hours) throw new Error('야간 시간이 근로시간 범위를 벗어났습니다.');
  const base = hourly * hours;
  const lines = [{ label: '기본 시간급', amount: base, formula: `${won(hourly)} × ${hours}시간` }];
  const premiumsApply = size === null || size >= 5;
  if (premiumsApply) {
    if (overtime) lines.push({ label: '연장근로 가산(50%)', amount: hourly * hours * 0.5, formula: `${won(hourly)} × ${hours}시간 × 0.5` });
    if (holiday) {
      const upTo8 = Math.min(hours, 8), over8 = Math.max(hours - 8, 0);
      lines.push({ label: '휴일근로 가산(8시간 이내 50%)', amount: hourly * upTo8 * 0.5, formula: `${won(hourly)} × ${upTo8}시간 × 0.5` });
      if (over8) lines.push({ label: '휴일근로 가산(8시간 초과 100%)', amount: hourly * over8, formula: `${won(hourly)} × ${over8}시간 × 1.0` });
    }
    if (nightHrs > 0) lines.push({ label: '야간근로 가산(50%)', amount: hourly * nightHrs * 0.5, formula: `${won(hourly)} × ${nightHrs}시간 × 0.5` });
  }
  const premiums = lines.slice(1).reduce((s, l) => s + l.amount, 0);
  return { base, premiums, total: base + premiums, lines, premiumsApply };
}

/** RETIREMENT-008: at least 30 days of average wage per year of continuous service. */
export function severanceMinimum({ avgDailyWage, years }) {
  if (!(avgDailyWage > 0)) throw new Error('1일 평균임금은 양수여야 합니다.');
  if (!(years >= 1)) throw new Error('계속근로기간 1년 미만은 법정 퇴직금 지급 대상이 아닙니다.');
  return { total: avgDailyWage * 30 * years };
}

/** Recognise a calculation question and compute; null when not confidently applicable. */
export function detectAndCalculate(question) {
  const q = question.replace(/\s+/g, ' ');
  const sizeM = q.match(/상시\s*(\d+)\s*(?:명|인)/);
  const size = sizeM ? Number(sizeM[1]) : null;
  const sizeAssumption = size === null
    ? '사업장 규모가 질문에 없어 상시 5명 이상으로 가정했습니다(4명 이하면 결과가 달라질 수 있음).'
    : `상시 ${size}명 사업장${size >= 5 ? '(5명 이상)' : '(4명 이하: 근로기준법 일부만 적용)'}.`;

  // Severance: average daily wage + years of service + 퇴직
  const avgM = q.match(/평균\s*임금[이은가는]?\s*([\d,]+)\s*원/);
  const yrsM = q.match(/(?:정확히\s*)?(\d+)\s*년(?:\s*동안)?\s*(?:근무|재직|근속)/);
  if (avgM && yrsM && /퇴직/.test(q)) {
    const avg = num(avgM[1]); const years = Number(yrsM[1]);
    const r = severanceMinimum({ avgDailyWage: avg, years });
    return { type: 'severance', title: '법정 퇴직금 최저액', evidence: ['RETIREMENT-008', 'RETIREMENT-004'],
      steps: [`1일 평균임금 ${won(avg)} × 30일 × 계속근로 ${years}년 = ${won(r.total)}`],
      result: `${won(r.total)} 이상`,
      assumptions: ['법은 계속근로기간 1년에 30일분 "이상"의 평균임금을 요구하므로 이 값은 최저액입니다.',
        '4주 평균 1주 소정근로시간 15시간 이상, 계속근로 1년 이상이라고 가정했습니다.',
        '평균임금 산정(퇴직 전 3개월 임금 총액 ÷ 총일수 등)은 이미 끝난 값으로 보았습니다.'] };
  }

  // Annual leave, first year: N months fully attended, under one year
  const monthsM = q.match(/(\d+)\s*개월/);
  if (monthsM && /개근/.test(q) && /(1\s*년\s*미만|신입)/.test(q) && /연차/.test(q)) {
    const months = Number(monthsM[1]);
    if (months <= 11) {
      const r = annualLeaveFirstYear(months);
      return { type: 'leave_first_year', title: '1년 미만 근로자의 연차유급휴가', evidence: ['LSA-060'],
        steps: [`1개월 개근마다 1일 × ${months}개월 = ${r.total}일`], result: `${r.total}일`,
        assumptions: [sizeAssumption, '4주 평균 1주 소정근로시간 15시간 이상이라고 가정했습니다(미만이면 연차 미적용).',
          '최초 1년 동안 이렇게 발생하는 휴가는 최대 11일입니다.'] };
    }
  }

  // Annual leave, long service with ≥80% attendance
  const svcM = q.match(/근속\s*(?:만\s*)?(\d+)\s*년/);
  if (svcM && /연차/.test(q) && /80\s*%|80퍼센트/.test(q)) {
    const years = Number(svcM[1]);
    const r = annualLeaveLongService(years);
    return { type: 'leave_long_service', title: '근속연수별 연차유급휴가', evidence: ['LSA-060'],
      steps: [`기본 15일 + 가산 floor((${years} − 1) ÷ 2) = ${r.extra}일 → ${15 + r.extra}일`,
        r.capped ? `총 휴가 일수 25일 한도 적용 → ${r.total}일` : `25일 한도 이내 → ${r.total}일`],
      result: `${r.total}일`,
      assumptions: [sizeAssumption, '직전 1년 출근율 80% 이상, 근속연수를 만 연수로 보았습니다.',
        '가산은 3년 이상 계속근로부터 "최초 1년을 초과하는 계속 근로 연수 매 2년에 1일"입니다.'] };
  }

  // Overtime / night / holiday premium pay
  const hourlyM = q.match(/(?:통상\s*)?시급[이은가]?\s*([\d,]+)\s*원/);
  const hoursM = q.match(/(\d+(?:\.\d+)?)\s*시간/);
  const overtime = /연장/.test(q);
  const holiday = /휴일\s*근로|휴일에/.test(q);
  if (hourlyM && hoursM && (overtime || holiday || /야간/.test(q))) {
    const hourly = num(hourlyM[1]); const hours = Number(hoursM[1]);
    const startM = q.match(/(오전|오후|밤|새벽)?\s*(\d{1,2})\s*시\s*(?:부터|에서)/);
    let nightHrs = 0; const assumptions = [sizeAssumption];
    if (startM) {
      let h = Number(startM[2]);
      if ((startM[1] === '오후' || startM[1] === '밤') && h < 12) h += 12;
      nightHrs = nightHours(h, hours);
      assumptions.push(`${String(h).padStart(2, '0')}:00부터 ${hours}시간 중 오후 10시~오전 6시에 해당하는 ${nightHrs}시간을 야간근로로 보았습니다.`);
    } else if (/야간/.test(q)) {
      nightHrs = hours;
      assumptions.push(`시작 시각이 없어 질문대로 ${hours}시간 전부를 야간근로로 보았습니다.`);
    }
    if (overtime) assumptions.push(`질문대로 ${hours}시간 전부를 법정근로시간을 넘는 연장근로로 보았습니다.`);
    assumptions.push('통상시급은 질문의 값을 그대로 사용했습니다. 가산율은 법정 최저(이상)이며 취업규칙 등으로 더 높을 수 있습니다.');
    const r = premiumPay({ hourly, hours, overtime, nightHrs, holiday, size });
    if (!r.premiumsApply) assumptions.push('상시 4명 이하 사업장에는 제56조 가산임금 규정이 적용되지 않아 가산분을 0으로 계산했습니다.');
    return { type: 'premium_pay', title: '연장·야간·휴일 근로 지급액', evidence: ['LSA-056', 'LSA-011', 'LSA-DECREE-007-APPX1'],
      steps: [...r.lines.map((l) => `${l.label}: ${l.formula} = ${won(l.amount)}`),
        `합계(기본분 포함) = ${won(r.total)} · 가산분만 = ${won(r.premiums)}`],
      result: `${won(r.total)} (가산분만 ${won(r.premiums)})`, assumptions };
  }
  return null;
}

/**
 * Prompt block for the calculator result. Only evidence IDs that are actually in the prompt context
 * are listed; otherwise the model cites IDs whose text it never saw (seen in exp4: LSA-011).
 * @param {any} calc @param {string[] | null} contextIds
 */
export function formatCalcForPrompt(calc, contextIds = null) {
  const ids = contextIds ? calc.evidence.filter((id) => contextIds.includes(id)) : calc.evidence;
  return [`[앱 계산 결과 | ${calc.title} | 코드로 계산한 값]`, `결과: ${calc.result}`,
    ...calc.steps.map((s) => `- ${s}`), '전제:', ...calc.assumptions.map((a) => `- ${a}`),
    ...(ids.length ? [`근거 조문 ID: ${ids.join(', ')}`] : [])].join('\n');
}
