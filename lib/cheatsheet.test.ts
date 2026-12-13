import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { BATCH_PASSAGES, batchesFor, documentsInScope, foldersOf, pooled } from './cheatsheet.ts';

const docs = [
  { id: 'a', filename: 'Stats/Week 1/intro.pdf', chunks: 13 },
  { id: 'b', filename: 'Stats/reg.pptx', chunks: 1 },
  { id: 'c', filename: 'Statistics.pdf', chunks: 6 },
];

test('foldersOf lists every level', () => {
  assert.deepEqual(foldersOf(docs), ['Stats', 'Stats/Week 1']);
});

test('a folder scope takes what is inside it, not look-alike names', () => {
  const ids = documentsInScope(docs, { kind: 'folder', folder: 'Stats' }).map((d) => d.id);
  assert.deepEqual(ids, ['a', 'b']);
  assert.equal(documentsInScope(docs, { kind: 'all' }).length, 3);
  assert.deepEqual(documentsInScope(docs, { kind: 'documents', ids: ['c'] }), [docs[2]]);
});

test('batchesFor covers every passage once', () => {
  assert.deepEqual(
    batchesFor(docs).map((b) => [b.document_id, b.start]),
    [['a', 0], ['a', 6], ['a', 12], ['b', 0], ['c', 0]],
  );
});

test('the batch size matches the backend', () => {
  const python = readFileSync('serverless/backend/concepts.py', 'utf8');
  assert.ok(python.includes(`\nBATCH_PASSAGES = ${BATCH_PASSAGES}\n`));
});

test('pooled keeps order and respects the limit', async () => {
  let running = 0;
  let most = 0;
  const out = await pooled([3, 1, 2, 4], 2, async (n) => {
    most = Math.max(most, ++running);
    await new Promise((resolve) => setTimeout(resolve, n));
    running--;
    return n * 10;
  });
  assert.deepEqual(out, [30, 10, 20, 40]);
  assert.equal(most, 2);
});
