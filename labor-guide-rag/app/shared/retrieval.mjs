import { assertChunks, assertVector, cosine } from './contracts.mjs';

const STOPWORDS = new Set(['그리고', '또는', '대한', '대하여', '관련', '경우', '있나요', '있을까요',
  '인가요', '무엇', '어떤', '어떻게', '알려줘', '알려주세요', '합니다', 'the', 'is', 'are', 'and', 'or']);

export function tokenize(text) {
  return (text.toLocaleLowerCase('ko-KR').match(/[\p{L}\p{N}]+/gu) ?? [])
    .filter((term) => term.length > 1 && !STOPWORDS.has(term));
}

/** BM25: body only, partial-token matches, one-character tokens excluded. */
export function bm25Scores(chunks, query, k1 = 1.5, b = 0.75) {
  const docs = chunks.map((chunk) => tokenize(chunk.text));
  const terms = [...new Set(tokenize(query))];
  const average = docs.reduce((sum, tokens) => sum + tokens.length, 0) / Math.max(1, docs.length) || 1;
  return docs.map((tokens) => terms.reduce((score, term) => {
    const tf = tokens.filter((token) => token.includes(term)).length;
    if (!tf) return score;
    const df = docs.filter((doc) => doc.some((token) => token.includes(term))).length;
    const idf = Math.log(1 + (docs.length - df + 0.5) / (df + 0.5));
    return score + idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * tokens.length / average));
  }, 0));
}

export function hybridSearch(chunks, questionVector, query, options = {}) {
  const dimensions = options.dimensions ?? 768;
  const vectorK = options.vectorK ?? 10;
  const bm25K = options.bm25K ?? 5;
  const threshold = options.threshold ?? 0.55;
  if (!Number.isInteger(vectorK) || vectorK < 1 || !Number.isInteger(bm25K) || bm25K < 0) {
    throw new Error('검색 후보 개수 설정이 잘못되었습니다.');
  }
  assertChunks(chunks, { dimensions }, true);
  assertVector(questionVector, dimensions);
  const bm25 = bm25Scores(chunks, query);
  const ranked = chunks.map((chunk, i) => ({
    chunk, cosineScore: cosine(questionVector, chunk.vector), bm25RawScore: bm25[i],
  })).sort((a, b) => b.cosineScore - a.cosineScore || a.chunk.id.localeCompare(b.chunk.id));
  const vectors = ranked.slice(0, vectorK).map((item) => ({ ...item, method: 'vector', score: item.cosineScore }));
  const selected = new Set(vectors.map((r) => r.chunk.id));
  const extra = ranked.filter((r) => !selected.has(r.chunk.id) && r.bm25RawScore > 0)
    .sort((a, b) => b.bm25RawScore - a.bm25RawScore || a.chunk.id.localeCompare(b.chunk.id))
    .slice(0, bm25K);
  const max = Math.max(0, ...extra.map((r) => r.bm25RawScore));
  const results = [...vectors, ...extra.map((item) => ({
    ...item, method: 'bm25', score: item.bm25RawScore / max,
  }))];
  const topSimilarity = ranked[0]?.cosineScore ?? -1;
  return { results, vectorRanking: ranked, topSimilarity, weakEvidence: topSimilarity < threshold,
    threshold, vectorK, bm25K };
}
