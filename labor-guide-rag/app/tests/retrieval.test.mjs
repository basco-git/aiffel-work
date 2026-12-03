import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { assertChunks, assertVector, cosine, normalize, contractDigest, documentInput, assertEmbeddingConfig } from '../shared/contracts.mjs';
import { bm25Scores, hybridSearch, tokenize } from '../shared/retrieval.mjs';

const docs = Array.from({ length: 15 }, (_, i) => ({
  id: `DOC-${i}`, section: '테스트', url: 'https://www.law.go.kr/',
  text: (i === 14 ? '희귀표기X 근로조건 ' : '일반적인 임금과 근로계약 ') + '공식 법령의 설명과 적용 조건을 확인합니다. '.repeat(8),
  vector: normalize([15 - i, i + 1], 2),
}));

test('one-letter terms and stopwords excluded; body partial match supported', () => {
  assert.deepEqual(tokenize('가 1 그리고 the 연차휴가'), ['연차휴가']);
  assert.ok(bm25Scores(docs, '희귀표기')[14] > 0);
  assert.equal(bm25Scores(docs, 'DOC-14').every((s) => s === 0), true);
});
test('vector top 10 plus unique positive BM25 candidates, normalized separately', () => {
  const r = hybridSearch(docs, [1, 0], '희귀표기X', { dimensions: 2 });
  assert.equal(r.results.filter((x) => x.method === 'vector').length, 10);
  assert.equal(r.results.filter((x) => x.method === 'bm25').length, 1);
  assert.equal(r.results.at(-1).chunk.id, 'DOC-14');
  assert.equal(r.results.at(-1).score, 1);
  assert.equal(new Set(r.results.map((x) => x.chunk.id)).size, r.results.length);
});
test('no vector backfill when there are no positive BM25 candidates', () => {
  const r = hybridSearch(docs, [1, 0], '달나라없는표기', { dimensions: 2 });
  assert.equal(r.results.length, 10);
});
test('weak evidence is a warning; candidates remain', () => {
  const r = hybridSearch(docs, [-1, 0], '임금', { dimensions: 2 });
  assert.equal(r.weakEvidence, true);
  assert.ok(r.results.length >= 10);
});
test('invalid dimensions, nonfinite values and zero vectors are rejected', () => {
  assert.throws(() => assertVector([1, NaN], 2));
  assert.throws(() => assertVector([1, 0], 768));
  assert.throws(() => normalize([0, 0], 2));
  assert.throws(() => cosine([1, 0], [1]));
  assert.throws(() => hybridSearch(docs, [1, 0], '임금', { dimensions: 2, vectorK: 0 }));
});
test('metadata is preserved; URL protocols and duplicate IDs validated', () => {
  assert.equal(hybridSearch(docs, [1, 0], '임금', { dimensions: 2 }).results[0].chunk.url, docs[0].url);
  assert.throws(() => assertChunks([{ ...docs[0], url: 'javascript:alert(1)' }], { dimensions: 2 }, true));
  assert.throws(() => assertChunks([docs[0], docs[0]], { dimensions: 2 }, true));
});
test('embedding contract changes with weights or input formatting, not verification flags', async () => {
  const config = JSON.parse(await readFile(new URL('../public/embedding-config.json', import.meta.url), 'utf8'));
  assert.equal(await contractDigest(config), await contractDigest({ ...config, runtimeVerified: true }));
  assert.notEqual(await contractDigest(config), await contractDigest({ ...config, dtype: config.dtype === 'q8' ? 'q4' : 'q8' }));
  assert.equal(documentInput(docs[0], config), `title: 테스트 | text: ${docs[0].text}`);
  assert.equal(documentInput({ section: '{text}라는 제목', text: '실제 원문' }, config), 'title: {text}라는 제목 | text: 실제 원문');
  assertEmbeddingConfig(config);
  assert.throws(() => assertEmbeddingConfig({ ...config, output: 'last_hidden_state' }));
  assert.throws(() => assertEmbeddingConfig({ ...config, textOnly: false }));
});
