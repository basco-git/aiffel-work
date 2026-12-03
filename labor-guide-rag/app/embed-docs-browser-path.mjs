import { readFile, writeFile, rename, mkdir } from 'node:fs/promises';
import { performance } from 'node:perf_hooks';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import { createEmbedder } from './shared/embedding.mjs';
import { assertChunks, contractDigest, corpusDigest, documentInput } from './shared/contracts.mjs';

const root = fileURLToPath(new URL('.', import.meta.url));
const config = JSON.parse(await readFile(join(root, 'public/embedding-config.json'), 'utf8'));
const chunks = JSON.parse(await readFile(join(root, 'public/chunks.json'), 'utf8'));
assertChunks(chunks, config);
const started = performance.now();
let lastFile = '';
const embedder = await createEmbedder(config, {
  device: config.nodeDevice,
  cacheDir: join(root, '.cache/models'),
  progress: (info) => {
    if (info.file && lastFile !== info.file) {
      lastFile = info.file;
      console.log(`[model] ${info.status}: ${info.file}`);
    }
  },
});
try {
  const output = [];
  for (const [index, chunk] of chunks.entries()) {
    const tick = performance.now();
    const { vector, tokenCount } = await embedder.embed(documentInput(chunk, config));
    output.push({ ...chunk, vector });
    console.log(`[${index + 1}/${chunks.length}] ${chunk.id}, tokens=${tokenCount}, ms=${Math.round(performance.now() - tick)}`);
  }
  assertChunks(output, config, true);
  const metadata = {
    schemaVersion: 1, generatedAt: new Date().toISOString(),
    configDigest: await contractDigest(config), corpusDigest: await corpusDigest(chunks),
    chunks: output.length, dimensions: config.dimensions, modelId: config.modelId,
    revision: config.revision, dtype: config.dtype, device: config.nodeDevice,
    durationMs: Math.round(performance.now() - started),
  };
  // Write only after all chunks succeed; incomplete files are never published.
  for (const [name, value] of [['moducon-docs.json', output], ['vectorstore-meta.json', metadata]]) {
    const path = join(root, 'public', name);
    await writeFile(`${path}.tmp`, JSON.stringify(value, null, 2) + '\n');
    await rename(`${path}.tmp`, path);
  }
  await mkdir(join(root, 'reports'), { recursive: true });
  await writeFile(join(root, 'reports/embedding-run.json'), JSON.stringify(metadata, null, 2) + '\n');
  console.log(JSON.stringify(metadata, null, 2));
} finally {
  await embedder.dispose();
}
