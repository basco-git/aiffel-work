import { AutoConfig, AutoModel, AutoTokenizer, env } from '@huggingface/transformers';
import { assertEmbeddingConfig, normalize } from './contracts.mjs';

/**
 * One inference path: identical tokenizer/weights/output for Node and browsers.
 * @param {any} settings
 * @param {{device?: string, progress?: (info: any) => void, cacheDir?: string}} options
 */
export async function createEmbedder(settings, { device, progress = () => {}, cacheDir = undefined } = {}) {
  assertEmbeddingConfig(settings);
  if (env.version !== settings.transformersJsVersion) {
    throw new Error(`Transformers.js 버전 ${env.version}: 공통 설정 ${settings.transformersJsVersion}과 다릅니다.`);
  }
  env.allowLocalModels = false;
  // Keep inference off the UI thread; bound WASM CPU use on the user's PC.
  if (env.backends.onnx.wasm) env.backends.onnx.wasm.numThreads = 1;
  const common = { revision: settings.revision, progress_callback: progress,
    ...(cacheDir ? { cache_dir: cacheDir } : {}) };
  const config = await AutoConfig.from_pretrained(settings.modelId, common);
  config.vision_config = null;
  config.audio_config = null;
  const tokenizer = await AutoTokenizer.from_pretrained(settings.modelId, common);
  const model = await AutoModel.from_pretrained(settings.modelId, {
    ...common, config, device, dtype: settings.dtype,
    session_options: { intraOpNumThreads: 2, interOpNumThreads: 1 },
  });

  async function embed(input) {
    const encoded = await tokenizer(input, { padding: true, truncation: false });
    const tokenCount = encoded.input_ids.dims.at(-1);
    if (tokenCount > settings.maxInputTokens) {
      for (const tensor of Object.values(encoded)) tensor?.dispose?.();
      throw new Error(`입력 ${tokenCount}토큰: 한도 ${settings.maxInputTokens}를 초과했습니다. 자동 절단하지 않습니다. 입력을 나누세요.`);
    }
    let output = {};
    try {
      output = await model(encoded);
      const tensor = output[settings.output];
      if (!tensor || tensor.dims.at(-1) !== settings.dimensions || tensor.data.length !== settings.dimensions) {
        throw new Error('모델의 최종 sentence_embedding 출력 차원이 설정과 다릅니다.');
      }
      return { vector: normalize(Array.from(tensor.data), settings.dimensions), tokenCount };
    } finally {
      for (const tensor of Object.values(output)) {
        if (tensor && typeof tensor.dispose === 'function') tensor.dispose();
      }
      for (const tensor of Object.values(encoded)) {
        if (tensor && typeof tensor.dispose === 'function') tensor.dispose();
      }
    }
  }
  return { embed, dispose: () => model.dispose() };
}
