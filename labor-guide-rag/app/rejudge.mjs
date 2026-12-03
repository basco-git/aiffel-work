/**
 * Re-judge the SAME answers of an existing experiment with another judge model.
 * Isolates the judge as the only variable (answers and contexts unchanged).
 *   node rejudge.mjs <report-label-substring> --base https://…/v1 --model <judge> --key-env GEMINI_API_KEY [--label …] [--pause-ms 4000]
 * The key is read from the named env var and never written to disk.
 */
import { readdir, readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import { runJudge } from './shared/judge.mjs';

const root = fileURLToPath(new URL('.', import.meta.url));
const args = process.argv.slice(2);
const opt = (name, fallback) => { const i = args.indexOf(`--${name}`); return i >= 0 ? args[i + 1] : fallback; };
const source = args[0];
const baseUrl = opt('base'); const model = opt('model');
const key = opt('key-env') ? process.env[opt('key-env')] ?? '' : '';
const pauseMs = Number(opt('pause-ms', '0'));
if (!source || source.startsWith('--') || !baseUrl || !model) throw new Error('사용법: node rejudge.mjs <원본 라벨> --base … --model … --key-env …');

const dir = join(root, 'reports/experiments');
const file = (await readdir(dir)).filter((f) => f.endsWith(`-${source}.json`)).sort().at(-1);
if (!file) throw new Error(`원본 실험을 찾지 못했습니다: ${source}`);
const report = JSON.parse(await readFile(join(dir, file), 'utf8'));
const chunks = JSON.parse(await readFile(join(root, 'public/moducon-docs.json'), 'utf8'));
const byId = Object.fromEntries(chunks.map((c) => [c.id, c]));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const rows = [];
for (const row of report.rows) {
  const context = row.contextIds.map((id) => byId[id]).map(({ id, section, url, text }) => ({ id, section, url, text }));
  const out = { ...row, judge: null, judgeError: null, sourceJudge: row.judge ?? null };
  if (row.answerError) { out.judgeError = 'answer error: not judged'; rows.push(out); continue; }
  for (let i = 0; ; i++) {
    try {
      const j = await runJudge({ baseUrl, key, model, question: row.question, context, answer: row.answer });
      out.judge = j.result; out.judgeOmitted = j.omittedOptions; break;
    } catch (e) {
      if (['rate_limit', 'server'].includes(e.kind) && i < 4) { console.log(`  ${row.id}: ${e.kind}, ${15 * (i + 1)}s 후 재시도`); await sleep(15000 * (i + 1)); continue; }
      out.judgeError = `${e.kind ?? 'error'}: ${e.message}`; break;
    }
  }
  rows.push(out);
  console.log(`${row.id} judge=${out.judge?.score ?? out.judgeError} (원래 ${row.judge?.score ?? '-'})`);
  if (pauseMs) await sleep(pauseMs);
}
const judged = rows.filter((r) => r.judge);
const label = opt('label', `${report.label}-rejudge-${model.replace(/[^\w.-]/g, '_')}`);
const summary = { ...report, generatedAt: new Date().toISOString(), label, rejudgedFrom: file,
  judge: { server: new URL(baseUrl).host, model },
  auto: { ...report.auto, citedTrue: judged.filter((r) => r.judge.cited).length, groundedTrue: judged.filter((r) => r.judge.grounded).length,
    judgeErrors: rows.filter((r) => r.judgeError).length,
    meanJudgeScore: judged.length ? Number((judged.reduce((s, r) => s + r.judge.score, 0) / judged.length).toFixed(1)) : null },
  rows };
const path = join(dir, `${new Date().toISOString().replace(/[:.]/g, '-')}-${label}.json`);
await writeFile(path, JSON.stringify(summary, null, 2) + '\n');
console.log(`saved: ${path}`);
