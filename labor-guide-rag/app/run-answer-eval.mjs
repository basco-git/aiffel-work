/**
 * Fixed-question experiment against a REAL OpenAI-compatible server.
 * Same pipeline as the app: Node embedding (same model/settings) → hybrid search
 * → prompt → streamed answer → judge. One variable per run, recorded in the report.
 *
 *   node run-answer-eval.mjs --base https://…/v1 --model <id> [--key local]
 *        [--k 8] [--no-bm25] [--no-fast] [--label baseline] [--only Q1,Q7]
 * The key is read from --key or the LLM_API_KEY env var and is never written to disk.
 */
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { performance } from 'node:perf_hooks';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import { createEmbedder } from './shared/embedding.mjs';
import { contractDigest, corpusDigest } from './shared/contracts.mjs';
import { hybridSearch } from './shared/retrieval.mjs';
import { buildMessages, extractCitations, looksLikeRefusal, selectContext } from './shared/prompt.mjs';
import { streamWithFallback } from './shared/llm.mjs';
import { runJudge } from './shared/judge.mjs';
import { detectAndCalculate, formatCalcForPrompt } from './shared/calc.mjs';

const root = fileURLToPath(new URL('.', import.meta.url));
const args = process.argv.slice(2);
const opt = (name, fallback) => { const i = args.indexOf(`--${name}`); return i >= 0 ? args[i + 1] : fallback; };
const flag = (name) => args.includes(`--${name}`);
const baseUrl = opt('base');
const model = opt('model');
const key = opt('key', process.env.LLM_API_KEY ?? '');
const k = Number(opt('k', '8'));
const useBm25 = !flag('no-bm25');
const fast = !flag('no-fast');
const useCalc = flag('calc');
const label = opt('label', `k${k}${useBm25 ? '' : '-nobm25'}${fast ? '' : '-thinking'}`);
const only = opt('only', '')?.split(',').filter(Boolean);
const temperature = opt('temperature', null) === null ? null : Number(opt('temperature'));
const maxTokens = opt('max-tokens', null) === null ? null : Number(opt('max-tokens'));
if (temperature !== null && !(temperature >= 0 && temperature <= 2)) throw new Error('--temperature 는 0~2');
if (maxTokens !== null && !(Number.isInteger(maxTokens) && maxTokens > 0)) throw new Error('--max-tokens 는 양의 정수');
const sampling = { ...(temperature !== null ? { temperature } : {}), ...(maxTokens !== null ? { max_tokens: maxTokens } : {}) };
if (!baseUrl || !model) throw new Error('--base 와 --model 이 필요합니다.');
if (!Number.isInteger(k) || k < 1 || k > 15) throw new Error('--k 는 1~15 정수여야 합니다.');

const load = async (p) => JSON.parse(await readFile(join(root, p), 'utf8'));
const config = await load('public/embedding-config.json');
const chunks = await load('public/moducon-docs.json');
const meta = await load('public/vectorstore-meta.json');
const set = await load('eval/answer-eval.json');
if (meta.configDigest !== await contractDigest(config) || meta.corpusDigest !== await corpusDigest(chunks)) {
  throw new Error('설정 또는 코퍼스가 변경되었습니다. 문서 임베딩을 다시 생성하세요.');
}
const questions = set.questions.filter((q) => !only?.length || only.includes(q.id));
const engine = await createEmbedder(config, { device: config.nodeDevice, cacheDir: join(root, '.cache/models') });
const rows = [];
try {
  for (const q of questions) {
    const t0 = performance.now();
    const { vector } = await engine.embed(config.queryPrefix + q.q);
    const search = hybridSearch(chunks, vector, q.q, { dimensions: config.dimensions, threshold: config.weakEvidenceThreshold, bm25K: useBm25 ? 5 : 0 });
    const context = selectContext(search.results, k);
    const row = { id: q.id, group: q.group, question: q.q, expect: q.expect, expectedEvidence: q.evidence,
      contextIds: context.map((c) => c.id), topCosine: Number(search.topSimilarity.toFixed(4)), weak: search.weakEvidence };
    row.evidenceInContext = q.evidence.length ? q.evidence.every((id) => row.contextIds.includes(id)) : null;
    const calc = useCalc ? detectAndCalculate(q.q) : null;
    row.calc = calc ? { type: calc.type, result: calc.result } : null;
    row.expectedValue = q.expected_value ?? null;
    try {
      const t1 = performance.now();
      const r = await streamWithFallback({ baseUrl, key, model, messages: buildMessages({ question: q.q, context, weak: search.weakEvidence, calcText: calc ? formatCalcForPrompt(calc) : null }),
        extraBody: { ...sampling, ...(fast ? { chat_template_kwargs: { enable_thinking: false } } : {}) } });
      row.answer = r.text; row.answerMs = Math.round(performance.now() - t1); row.omittedOptions = r.omittedOptions;
      const cites = extractCitations(r.text, row.contextIds);
      row.citedIds = cites.cited; row.unknownIds = cites.unknown; row.refusalByText = looksLikeRefusal(r.text);
      try {
        const j = await runJudge({ baseUrl, key, model, question: q.q, context, answer: r.text });
        row.judge = j.result; row.judgeOmitted = j.omittedOptions;
      } catch (e) { row.judgeError = `${e.kind ?? 'error'}: ${e.message}`; }
    } catch (e) {
      row.answerError = `${e.kind ?? 'error'}: ${e.message}`; row.answer = e.partialText ?? '';
    }
    row.totalMs = Math.round(performance.now() - t0);
    rows.push(row);
    console.log(`${q.id} ${row.answerError ? 'ERROR ' + row.answerError : `refusal=${row.refusalByText} cited=${row.citedIds.length} judge=${row.judge?.score ?? row.judgeError}`}`);
  }
} finally { await engine.dispose(); }

const count = (f) => rows.filter(f).length;
const summary = {
  generatedAt: new Date().toISOString(), label, server: new URL(baseUrl).host, model,
  settings: { k, bm25: useBm25, fastMode: fast, calculator: useCalc, temperature: temperature ?? 'server default', maxTokens: maxTokens ?? 'unset', threshold: config.weakEvidenceThreshold, corpusChunks: chunks.length },
  questionSet: set.status, questions: rows.length,
  auto: {
    answered: count((r) => !r.answerError),
    citedTrue: count((r) => r.judge?.cited), groundedTrue: count((r) => r.judge?.grounded),
    judgeRefusalOnRefuseItems: `${count((r) => r.expect === 'refuse' && r.judge?.refusal)}/${count((r) => r.expect === 'refuse')}`,
    textRefusalOnRefuseItems: `${count((r) => r.expect === 'refuse' && r.refusalByText)}/${count((r) => r.expect === 'refuse')}`,
    unnecessaryRefusal: count((r) => r.expect !== 'refuse' && r.refusalByText),
    inventedCitations: count((r) => r.unknownIds?.length),
    expectedEvidenceInContext: `${count((r) => r.evidenceInContext === true)}/${count((r) => r.evidenceInContext !== null)}`,
    judgeErrors: count((r) => r.judgeError), meanJudgeScore: rows.filter((r) => r.judge).length
      ? Number((rows.reduce((s, r) => s + (r.judge?.score ?? 0), 0) / rows.filter((r) => r.judge).length).toFixed(1)) : null,
  },
  manualScoring: '루브릭 수동 채점은 README 표에 따로 기록한다(이 스크립트는 자동 값만 낸다).',
  rows,
};
await mkdir(join(root, 'reports/experiments'), { recursive: true });
const out = join(root, `reports/experiments/${new Date().toISOString().replace(/[:.]/g, '-')}-${label}.json`);
await writeFile(out, JSON.stringify(summary, null, 2) + '\n');
console.log(JSON.stringify({ ...summary, rows: undefined }, null, 2));
console.log(`saved: ${out}`);
