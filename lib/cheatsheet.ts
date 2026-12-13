/**
 * The cheat sheet panel's logic: which documents are in scope and which batches to read.
 * Free of React and Next.js imports so `node --test` runs it directly.
 */

/** Passages read per request: BATCH_PASSAGES in serverless/backend/concepts.py (a test checks). */
export const BATCH_PASSAGES = 6;

export type Scope =
  | { kind: 'all' }
  | { kind: 'folder'; folder: string }
  | { kind: 'documents'; ids: readonly string[] };

export interface ScopedDocument {
  id: string;
  filename: string;
  chunks: number;
}

/** Every folder that holds a document, at any depth, in alphabetical order. */
export function foldersOf(documents: readonly ScopedDocument[]): string[] {
  const folders = new Set<string>();
  for (const { filename } of documents) {
    const parts = filename.split('/').slice(0, -1);
    parts.forEach((_, i) => folders.add(parts.slice(0, i + 1).join('/')));
  }
  return [...folders].sort((a, b) => a.localeCompare(b));
}

export function documentsInScope<T extends ScopedDocument>(
  documents: readonly T[],
  scope: Scope,
): T[] {
  if (scope.kind === 'all') return [...documents];
  if (scope.kind === 'folder') {
    return documents.filter((d) => d.filename.startsWith(`${scope.folder}/`));
  }
  return documents.filter((d) => scope.ids.includes(d.id));
}

export interface Batch {
  document_id: string;
  filename: string;
  start: number;
  total_chunks: number;
}

export function batchesFor(documents: readonly ScopedDocument[]): Batch[] {
  return documents.flatMap((d) =>
    Array.from({ length: Math.ceil(d.chunks / BATCH_PASSAGES) }, (_, i) => ({
      document_id: d.id,
      filename: d.filename,
      start: i * BATCH_PASSAGES,
      total_chunks: d.chunks,
    })),
  );
}

/** Run `work` over `items`, at most `limit` at once; results keep the items' order. */
export async function pooled<T, R>(
  items: readonly T[],
  limit: number,
  work: (item: T) => Promise<R>,
): Promise<R[]> {
  const results = new Array<R>(items.length);
  let next = 0;
  const worker = async () => {
    while (next < items.length) {
      const i = next++;
      results[i] = await work(items[i]);
    }
  };
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, worker));
  return results;
}
