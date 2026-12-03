/** Runtime contracts shared by Node scripts and the browser. */
export function assertEmbeddingConfig(config) {
  if (!config || config.modelId !== 'onnx-community/embeddinggemma-2-ONNX'
    || !/^[0-9a-f]{40}$/.test(config.revision) || config.dimensions !== 768
    || !['q4', 'q8'].includes(config.dtype) || config.textOnly !== true
    || config.output !== 'sentence_embedding' || config.normalization !== 'l2'
    || config.batchSize !== 1 || !Number.isInteger(config.maxInputTokens)
    || config.maxInputTokens < 1 || config.maxInputTokens > 8192
    || config.overflowPolicy !== 'reject_and_rechunk'
    || typeof config.queryPrefix !== 'string' || !config.queryPrefix
    || typeof config.documentTemplate !== 'string'
    || !config.documentTemplate.includes('{section}') || !config.documentTemplate.includes('{text}')) {
    throw new Error('임베딩 공통 설정이 유효하지 않습니다. 모델·리비전·차원·입력 규칙을 확인하세요.');
  }
}

export function assertVector(vector, dimensions = 768, unit = true) {
  if (!Array.isArray(vector) || vector.length !== dimensions || !vector.every(Number.isFinite)) {
    throw new Error(`벡터는 유한한 숫자 ${dimensions}개여야 합니다.`);
  }
  const norm = Math.hypot(...vector);
  if (norm < 1e-12 || (unit && Math.abs(norm - 1) > 1e-3)) {
    throw new Error(`벡터 길이가 유효하지 않습니다: ${norm}`);
  }
  return norm;
}

export function normalize(vector, dimensions = 768) {
  const norm = assertVector(vector, dimensions, false);
  const result = vector.map((x) => x / norm);
  assertVector(result, dimensions);
  return result;
}

export function cosine(a, b) {
  assertVector(a, a.length, false);
  assertVector(b, a.length, false);
  const dot = a.reduce((sum, x, i) => sum + x * b[i], 0);
  return Math.max(-1, Math.min(1, dot / (Math.hypot(...a) * Math.hypot(...b))));
}

export function assertChunks(chunks, config, withVectors = false) {
  if (!Array.isArray(chunks) || !chunks.length) throw new Error('청크 배열이 비어 있습니다.');
  const ids = new Set();
  for (const c of chunks) {
    for (const field of ['id', 'text', 'url', 'section']) {
      if (typeof c[field] !== 'string' || !c[field].trim()) throw new Error(`청크 ${field} 누락`);
    }
    if (ids.has(c.id)) throw new Error(`중복 청크 ID: ${c.id}`);
    ids.add(c.id);
    if (c.text.length < 120) throw new Error(`${c.id}: 청크 본문이 120자 미만입니다.`);
    if (!['https:', 'http:'].includes(new URL(c.url).protocol)) throw new Error(`${c.id}: 출처 URL 오류`);
    if (withVectors) assertVector(c.vector, config.dimensions);
  }
}

export function embeddingContract(config) {
  const keys = ['modelId', 'revision', 'dimensions', 'dtype', 'textOnly', 'output',
    'normalization', 'queryPrefix', 'documentTemplate', 'maxInputTokens', 'overflowPolicy', 'transformersJsVersion'];
  return Object.fromEntries(keys.map((key) => [key, config[key]]));
}

export async function digest(value) {
  const bytes = new TextEncoder().encode(JSON.stringify(value));
  const hash = await globalThis.crypto.subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(hash), (x) => x.toString(16).padStart(2, '0')).join('');
}

export async function contractDigest(config) {
  return digest(embeddingContract(config));
}

export async function corpusDigest(chunks) {
  return digest(chunks.map(({ id, text, section, url }) => ({ id, text, section, url })));
}

export function documentInput(chunk, config) {
  return config.documentTemplate.replace(/\{section\}|\{text\}/g, (field) =>
    field === '{section}' ? chunk.section : chunk.text);
}
