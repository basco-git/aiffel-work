export interface Chunk {
  id: string;
  text: string;
  url: string;
  section: string;
  source_title: string;
  version_effective_date: string;
  review_status: string;
  retrieved_at?: string;
  policy_year?: number;
  source_type?: string;
  related_ids?: string[];
  warnings?: string[];
  vector?: number[];
}
export interface SearchRow {
  chunk: Chunk;
  method: 'vector' | 'bm25';
  score: number;
  cosineScore: number;
  bm25RawScore: number;
}
export interface SearchResult {
  query: string;
  results: SearchRow[];
  topSimilarity: number;
  weakEvidence: boolean;
  threshold: number;
  durationMs: number;
  tokenCount: number;
  vector: number[];
  device: string;
  cache: string;
}
export interface CorpusInfo {
  count: number;
  modelId: string;
  revision: string;
  dtype: string;
  generatedAt: string;
  corpusDigest: string;
}
