import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile, access } from 'node:fs/promises';
import { assertChunks, contractDigest, corpusDigest } from '../shared/contracts.mjs';

const path = (name) => new URL(`../public/${name}`, import.meta.url);
const load = async (name) => JSON.parse(await readFile(path(name), 'utf8'));
let generated = true;
try { await access(path('moducon-docs.json')); } catch { generated = false; }

test('generated vectorstore matches source chunks, embedding settings and metadata', { skip: !generated }, async () => {
  const [config, chunks, docs, metadata] = await Promise.all([
    load('embedding-config.json'), load('chunks.json'), load('moducon-docs.json'), load('vectorstore-meta.json'),
  ]);
  assertChunks(docs, config, true);
  assert.equal(docs.length, chunks.length);
  assert.deepEqual(docs.map((c) => c.id), chunks.map((c) => c.id));
  assert.equal(metadata.configDigest, await contractDigest(config));
  assert.equal(metadata.corpusDigest, await corpusDigest(chunks));
  assert.equal(metadata.corpusDigest, await corpusDigest(docs));
  assert.equal(metadata.revision, config.revision);
});
