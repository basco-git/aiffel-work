/// <reference lib="webworker" />
import { createEmbedder } from '../shared/embedding.mjs';
import { assertChunks, contractDigest, corpusDigest } from '../shared/contracts.mjs';
import { hybridSearch } from '../shared/retrieval.mjs';

const scope = self as unknown as DedicatedWorkerGlobalScope;
let settings: any;
let chunks: any[] = [];
let engine: Awaited<ReturnType<typeof createEmbedder>> | undefined;
let device = 'webgpu';
let busy = false;
let cacheState = '캐시 미확인';

function send(type: string, value: unknown) { scope.postMessage({ type, value }); }
async function json(url: string) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`자료 요청 HTTP ${r.status}: ${new URL(url).pathname}`);
  if (!r.headers.get('content-type')?.includes('json')) throw new Error('JSON 대신 HTML 등 다른 형식이 반환됐습니다. 배포 경로를 확인하세요.');
  return r.json();
}

async function inspectCache() {
  if (typeof caches === 'undefined') return '브라우저 Cache API 사용 불가 — 다시 방문하면 재다운로드할 수 있음';
  try {
    const names = await caches.keys();
    const urls: string[] = [];
    for (const name of names) {
      const cache = await caches.open(name);
      urls.push(...(await cache.keys()).map((req) => req.url));
    }
    const prefix = `${settings.modelId}/resolve/${settings.revision}/`;
    const needed = ['config.json', 'tokenizer.json', 'tokenizer_config.json', 'onnx/model_quantized.onnx', 'onnx/model_quantized.onnx_data'];
    const present = needed.filter((file) => urls.some((url) => url.includes(prefix + file)));
    return `모델 캐시 ${present.length}/${needed.length}개 확인${present.length === needed.length ? ' — 저장본 재사용 가능(로드 후 확인)' : ' — 부족한 파일은 다운로드'}`;
  } catch {
    return '브라우저 캐시 접근 제한 — 다운로드 파일로 검색하며 재방문 시 재다운로드할 수 있음';
  }
}

scope.onmessage = async (event) => {
  const { type, baseUrl, query, requestedDevice } = event.data;
  if (busy) return;
  busy = true;
  try {
    if (type === 'init') {
      send('stage', '자료·벡터스토어 무결성 확인 중');
      const [config, docs, metadata, sourceChunks] = await Promise.all([
        json(new URL('embedding-config.json', baseUrl).href),
        json(new URL('moducon-docs.json', baseUrl).href),
        json(new URL('vectorstore-meta.json', baseUrl).href),
        json(new URL('chunks.json', baseUrl).href),
      ]);
      assertChunks(docs, config, true);
      if (metadata.configDigest !== await contractDigest(config)
        || metadata.corpusDigest !== await corpusDigest(docs)
        || metadata.corpusDigest !== await corpusDigest(sourceChunks)
        || metadata.chunks !== docs.length) {
        throw new Error('모델 설정·원문·벡터스토어가 일치하지 않습니다. 문서 임베딩을 다시 생성하세요.');
      }
      settings = config;
      chunks = docs;
      send('ready', { count: docs.length, modelId: config.modelId, revision: config.revision,
        dtype: config.dtype, generatedAt: metadata.generatedAt, corpusDigest: metadata.corpusDigest });
    } else if (type === 'search') {
      if (!settings) throw new Error('자료 준비가 완료되지 않았습니다.');
      if (typeof query !== 'string' || !query.trim()) throw new Error('질문을 입력하세요.');
      const gpu = (self.navigator as any).gpu;
      if (!gpu || !(await gpu.requestAdapter())) {
        throw new Error('이 브라우저에서는 WebGPU를 사용할 수 없습니다. 이 모델의 양자화 가중치(GatherBlockQuantized)는 WASM을 지원하지 않아 WebGPU가 필요합니다. 최신 Chrome·Edge에서 열어 주세요.');
      }
      const targetDevice = 'webgpu';
      if (engine && device !== targetDevice) { await engine.dispose(); engine = undefined; }
      const started = performance.now();
      if (!engine) {
        device = targetDevice;
        cacheState = await inspectCache();
        send('cache', cacheState);
        send('stage', `텍스트 임베딩 모델 준비 중 (${device})`);
        engine = await createEmbedder(settings, {
          device,
          progress: (info: any) => send('progress', {
            status: info.status, file: info.file ?? '',
            loaded: info.loaded, total: info.total, progress: info.progress,
          }),
        });
        cacheState = await inspectCache();
        send('cache', cacheState);
      }
      send('stage', '질문을 768차원 벡터로 변환 중');
      const { vector, tokenCount } = await engine.embed(settings.queryPrefix + query.trim());
      send('stage', '코사인 + BM25 하이브리드 검색 중');
      const result = hybridSearch(chunks, vector, query.trim(), {
        dimensions: settings.dimensions, threshold: settings.weakEvidenceThreshold,
      });
      send('result', { query: query.trim(), vector, tokenCount,
        durationMs: Math.round(performance.now() - started), device, cache: cacheState,
        topSimilarity: result.topSimilarity, threshold: result.threshold, weakEvidence: result.weakEvidence,
        results: result.results.map(({ chunk, ...row }: any) => {
          const { vector: _vector, original_text: _original, ...displayChunk } = chunk;
          return { ...row, chunk: displayChunk };
        }),
      });
    }
  } catch (error) {
    send('error', error instanceof Error ? error.message : String(error));
  } finally {
    busy = false;
  }
};
