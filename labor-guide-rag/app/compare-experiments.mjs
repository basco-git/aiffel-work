/**
 * Side-by-side table of experiment reports (reports/experiments/*.json).
 *   node compare-experiments.mjs [label-substring ...]
 * Objective checks only: expected value present in the answer (calculation items),
 * refusal on refuse-items, invented citation IDs, answer length / repetition, latency.
 * Manual rubric scores are recorded separately in README.
 */
import { readdir, readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';

const root = fileURLToPath(new URL('.', import.meta.url));
const set = JSON.parse(await readFile(join(root, 'eval/answer-eval.json'), 'utf8'));
const byId = Object.fromEntries(set.questions.map((q) => [q.id, q]));
const filters = process.argv.slice(2);
const files = (await readdir(join(root, 'reports/experiments'))).filter((f) => f.endsWith('.json'))
  .filter((f) => !filters.length || filters.some((s) => f.includes(s))).sort();
if (!files.length) throw new Error('비교할 실험 결과가 없습니다.');

/** Same phrase repeated many times = generation loop. */
const looping = (text) => /(.{6,40}?)\1{8,}/s.test(text.replace(/\s+/g, ' '));
/** Conclusion area: text before the second markdown heading, else the first 500 chars. */
export function summaryPart(text) {
  const heads = [...text.matchAll(/^\s*#{1,6}\s/gm)].map((m) => m.index);
  if (heads.length >= 2) return text.slice(0, heads[1]);
  return text.slice(0, 500);
}
const hanRatio = (t) => (t.match(/[一-鿿぀-ヿ]/g) ?? []).length / Math.max(1, t.length);

const runs = [];
for (const f of files) {
  const r = JSON.parse(await readFile(join(root, 'reports/experiments', f), 'utf8'));
  const per = r.rows.map((row) => {
    const q = byId[row.id] ?? {};
    const answer = row.answer ?? '';
    const valueOk = q.expected_regex ? new RegExp(q.expected_regex).test(summaryPart(answer)) : null;
    const refuseOk = q.expect === 'refuse' ? Boolean(row.refusalByText) : null;
    return { id: row.id, valueOk, refuseOk, invented: row.unknownIds?.length ?? 0, loop: looping(answer),
      foreign: hanRatio(answer) > 0.01, chars: answer.length, ms: row.answerMs ?? null, judge: row.judge?.score ?? null,
      error: row.answerError ?? null };
  });
  const n = (f2) => per.filter(f2).length;
  runs.push({ label: r.label, file: f, settings: r.settings, per,
    totals: {
      calcCorrect: `${n((p) => p.valueOk === true)}/${n((p) => p.valueOk !== null)}`,
      refusalCorrect: `${n((p) => p.refuseOk === true)}/${n((p) => p.refuseOk !== null)}`,
      unnecessaryRefusal: r.auto.unnecessaryRefusal,
      invented: n((p) => p.invented > 0), loops: n((p) => p.loop), foreignScript: n((p) => p.foreign),
      errors: n((p) => p.error),
      medianSec: (() => { const ms = per.map((p) => p.ms).filter(Number.isFinite).sort((a, b) => a - b); return ms.length ? Math.round(ms[Math.floor(ms.length / 2)] / 1000) : null; })(),
      maxSec: Math.round(Math.max(...per.map((p) => p.ms ?? 0)) / 1000),
      meanJudge: r.auto.meanJudgeScore,
    } });
}

const lines = ['| 지표 | ' + runs.map((r) => r.label).join(' | ') + ' |', '|---|' + runs.map(() => '---').join('|') + '|'];
const row = (name, f) => lines.push(`| ${name} | ${runs.map(f).join(' | ')} |`);
row('설정', (r) => `k=${r.settings.k}, temp=${r.settings.temperature ?? '기본'}, max=${r.settings.maxTokens ?? '없음'}, 계산기=${r.settings.calculator ? '켬' : '끔'}`);
row('계산 기대값 일치', (r) => r.totals.calcCorrect);
row('거절해야 할 질문 거절(문구 기준)', (r) => r.totals.refusalCorrect);
row('불필요한 거절', (r) => r.totals.unnecessaryRefusal);
row('없는 ID를 지어낸 답변', (r) => r.totals.invented);
row('반복 폭주 답변', (r) => r.totals.loops);
row('한자·가나 섞인 답변', (r) => r.totals.foreignScript);
row('생성 오류', (r) => r.totals.errors);
row('답변 시간 중앙값/최대(초)', (r) => `${r.totals.medianSec}/${r.totals.maxSec}`);
row('자동 판정 평균(참고)', (r) => r.totals.meanJudge);
const table = lines.join('\n');
const detail = ['| 문항 | ' + runs.map((r) => r.label).join(' | ') + ' |', '|---|' + runs.map(() => '---').join('|') + '|',
  ...set.questions.map((q) => `| ${q.id} | ${runs.map((r) => {
    const p = r.per.find((x) => x.id === q.id); if (!p) return '-';
    const flags = [p.valueOk === true ? '값✓' : p.valueOk === false ? '값✗' : '', p.refuseOk === true ? '거절✓' : p.refuseOk === false ? '거절✗' : '',
      p.loop ? '반복' : '', p.foreign ? '외국문자' : '', p.invented ? `가짜ID${p.invented}` : ''].filter(Boolean).join(' ');
    return `${flags || '·'} (판정 ${p.judge ?? '-'})`;
  }).join(' | ')} |`)].join('\n');
await writeFile(join(root, 'reports/experiment-comparison.md'),
  `# 실험 비교 (자동 지표)\n\n생성: ${new Date().toISOString()}\n\n${table}\n\n## 문항별\n\n${detail}\n\n` +
  '값✓/✗: 계산 문항의 기대값이 답변 요약 부분에 있는지(정규식, 보조 지표). 거절✓/✗: 답변이 "제공된 자료에서 답을 찾을 수 없습니다"로 시작하는지. ' +
  '반복: 같은 구절 9회 이상 연속. 외국문자: 한자·가나가 1% 넘음. 자동 판정은 오답에도 고득점을 준 사례가 있어 참고만 한다.\n');
console.log(table); console.log(); console.log(detail);
