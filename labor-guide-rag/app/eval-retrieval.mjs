import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { performance } from 'node:perf_hooks';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import { createEmbedder } from './shared/embedding.mjs';
import { contractDigest, corpusDigest } from './shared/contracts.mjs';
import { hybridSearch } from './shared/retrieval.mjs';

const root = fileURLToPath(new URL('.', import.meta.url));
const load = async (path) => JSON.parse(await readFile(join(root, path), 'utf8'));
const config = await load('public/embedding-config.json');
const chunks = await load('public/moducon-docs.json');
const meta = await load('public/vectorstore-meta.json');
const args = process.argv.slice(2);
const opt = (name, fallback) => { const i = args.indexOf(`--${name}`); return i >= 0 ? args[i + 1] : fallback; };
const evalPath = opt('set', 'eval/retrieval-eval.json');
const evalSet = await load(evalPath);
if (meta.configDigest !== await contractDigest(config) || meta.corpusDigest !== await corpusDigest(chunks)) {
  throw new Error('설정 또는 코퍼스가 변경되었습니다. 문서 임베딩을 다시 생성하세요.');
}
const ids = new Set(chunks.map((c) => c.id));
for (const q of evalSet.questions) {
  for (const id of [q.primary, ...q.any].filter(Boolean)) {
    if (!ids.has(id)) throw new Error(`${q.id}: 정답 청크가 코퍼스에 없습니다: ${id}`);
  }
}

const engine = await createEmbedder(config, { device: config.nodeDevice, cacheDir: join(root, '.cache/models') });
const rows = [];
try {
  for (const q of evalSet.questions) {
    const tick = performance.now();
    const { vector } = await engine.embed(config.queryPrefix + q.q);
    const result = hybridSearch(chunks, vector, q.q, { dimensions: config.dimensions, threshold: config.weakEvidenceThreshold });
    const vectorOnly = result.vectorRanking.slice(0, 10).map((r) => r.chunk.id);
    const hybridIds = result.results.map((r) => r.chunk.id);
    const rank = (list, id) => (id && list.includes(id) ? list.indexOf(id) + 1 : null);
    const bestRank = (list) => {
      const r = q.any.map((id) => rank(list, id)).filter(Boolean);
      return r.length ? Math.min(...r) : null;
    };
    rows.push({
      id: q.id, group: q.group, question: q.q, expected: q.any, primary: q.primary,
      topCosine: Number(result.topSimilarity.toFixed(4)), weak: result.weakEvidence,
      vectorOnlyBestRank: bestRank(vectorOnly), hybridBestRank: bestRank(hybridIds),
      primaryRankVector: rank(vectorOnly, q.primary), primaryRankHybrid: rank(hybridIds, q.primary),
      vectorTop5: vectorOnly.slice(0, 5), hybridCount: hybridIds.length,
      bm25Added: result.results.filter((r) => r.method === 'bm25').map((r) => r.chunk.id),
      ms: Math.round(performance.now() - tick),
    });
    console.log(`${q.id} weak=${result.weakEvidence} top=${result.topSimilarity.toFixed(3)} vec=${rank(vectorOnly, q.primary)} hyb=${rank(hybridIds, q.primary)}`);
  }
} finally {
  await engine.dispose();
}

const scored = rows.filter((r) => r.expected.length);
const hit = (field, k) => scored.filter((r) => r[field] && r[field] <= k).length;
const mrr = (field) => scored.reduce((s, r) => s + (r.primary && r[field] ? 1 / r[field] : 0), 0) / scored.filter((r) => r.primary).length;
const oos = rows.filter((r) => r.group === '자료 밖');
const inDomain = scored;
const summary = {
  generatedAt: new Date().toISOString(), corpusChunks: chunks.length, configDigest: meta.configDigest, evaluationSet: evalPath,
  labeling: evalSet.labeling, scoredQuestions: scored.length,
  vectorOnly: { hitAt1: hit('primaryRankVector', 1), hitAt3: hit('primaryRankVector', 3), hitAt5: hit('vectorOnlyBestRank', 5), hitAt10: hit('vectorOnlyBestRank', 10), mrrPrimary: Number(mrr('primaryRankVector').toFixed(3)) },
  hybrid: { hitAtAny: scored.filter((r) => r.hybridBestRank).length, mrrPrimary: Number(mrr('primaryRankHybrid').toFixed(3)) },
  weakEvidence: {
    threshold: config.weakEvidenceThreshold,
    outOfScopeFlagged: `${oos.filter((r) => r.weak).length}/${oos.length}`,
    inDomainFlagged: `${inDomain.filter((r) => r.weak).length}/${inDomain.length}`,
    outOfScopeTopCosine: oos.map((r) => r.topCosine),
    inDomainTopCosineMin: Math.min(...inDomain.map((r) => r.topCosine)),
    note: '문항 수가 적어 임계값을 보정했다고 말할 수 없다. 관찰값 기록용.',
  },
  rows,
};
await mkdir(join(root, 'reports'), { recursive: true });
await writeFile(join(root, opt('report', 'reports/retrieval-eval.json')), JSON.stringify(summary, null, 2) + '\n');
console.log(JSON.stringify({ ...summary, rows: undefined }, null, 2));
