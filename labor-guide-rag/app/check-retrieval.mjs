import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { performance } from 'node:perf_hooks';
import { fileURLToPath } from 'node:url';
import { join, resolve } from 'node:path';
import { createEmbedder } from './shared/embedding.mjs';
import { assertVector, contractDigest, corpusDigest, cosine } from './shared/contracts.mjs';
import { hybridSearch } from './shared/retrieval.mjs';

const root = fileURLToPath(new URL('.', import.meta.url));
const load = async (name) => JSON.parse(await readFile(join(root, 'public', name), 'utf8'));
const args = process.argv.slice(2);
let hybrid = false;
let compare = false;
let vectorFile = join(root, 'public/question-vector.json');
const queryArgs = [];
for (let i = 0; i < args.length; i++) {
  if (args[i] === '--hybrid') hybrid = true;
  else if (args[i] === '--compare') compare = true;
  else if (args[i] === '--vector-file') {
    if (!args[i + 1]) throw new Error('--vector-file 경로가 필요합니다.');
    vectorFile = resolve(args[++i]);
  } else if (args[i].startsWith('--')) throw new Error(`알 수 없는 옵션: ${args[i]}`);
  else queryArgs.push(args[i]);
}
const queries = queryArgs.length ? queryArgs : [
  '연차휴가는 몇 년 근속하면 가산되나요?',
  '상여금을 줄이는 취업규칙 변경은 근로자 동의가 필요한가요?',
  '내일 서울 날씨를 알려주세요',
];
if (compare && queryArgs.length !== 1) throw new Error('--compare에는 앱에 입력한 동일 문구 1개만 전달하세요.');
const config = await load('embedding-config.json');
const chunks = await load('moducon-docs.json');
const metadata = await load('vectorstore-meta.json');
if (metadata.configDigest !== await contractDigest(config) || metadata.corpusDigest !== await corpusDigest(chunks)) {
  throw new Error('설정 또는 코퍼스가 변경되었습니다. 문서 임베딩을 다시 생성하세요.');
}
const engine = await createEmbedder(config, { device: config.nodeDevice, cacheDir: join(root, '.cache/models') });
const runs = [];
try {
  for (const query of queries) {
    const start = performance.now();
    const { vector, tokenCount } = await engine.embed(config.queryPrefix + query);
    if (compare) {
      const stored = JSON.parse(await readFile(vectorFile, 'utf8'));
      const browser = Array.isArray(stored) ? stored : stored.vector;
      if (!Array.isArray(stored) && stored.query !== query) throw new Error('브라우저에서 보낸 질문과 비교 문구가 다릅니다.');
      assertVector(browser, config.dimensions);
      const similarity = cosine(vector, browser);
      console.log(`Node/browser cosine=${similarity}`);
      await mkdir(join(root, 'reports'), { recursive: true });
      await writeFile(join(root, 'reports/vector-comparison.json'), JSON.stringify({
        generatedAt: new Date().toISOString(), query, nodeDevice: config.nodeDevice,
        browserVectorFile: vectorFile.startsWith(root) ? vectorFile.slice(root.length) : 'external file',
        similarity, pass: similarity >= 0.99, configDigest: metadata.configDigest,
      }, null, 2) + '\n');
      if (similarity < 0.99) process.exitCode = 1;
    }
    const result = hybridSearch(chunks, vector, query, {
      dimensions: config.dimensions, threshold: config.weakEvidenceThreshold,
    });
    const rows = (hybrid ? result.results : result.vectorRanking.slice(0, 11))
      .map((r, i) => ({ rank: i + 1, id: r.chunk.id, method: r.method ?? 'vector',
        cosine: Number(r.cosineScore.toFixed(6)), bm25Raw: Number(r.bm25RawScore.toFixed(6)),
        displayScore: 'score' in r ? Number(r.score.toFixed(6)) : undefined }));
    console.log(`\n질문: ${query}; weak=${result.weakEvidence}; tokens=${tokenCount}`);
    console.table(rows);
    runs.push({ query, weakEvidence: result.weakEvidence, topSimilarity: result.topSimilarity,
      durationMs: Math.round(performance.now() - start), results: rows });
  }
  if (!compare) {
    await mkdir(join(root, 'reports'), { recursive: true });
    await writeFile(join(root, 'reports/retrieval-run.json'), JSON.stringify({
      generatedAt: new Date().toISOString(), configDigest: metadata.configDigest, hybrid, runs,
    }, null, 2) + '\n');
  }
} finally {
  await engine.dispose();
}
