'use client';

import { Download, FileText, Loader2, Pin, Trash2, Undo2, X } from 'lucide-react';
import { useState } from 'react';
import { batchesFor, documentsInScope, foldersOf, pooled, type Scope } from '@/lib/cheatsheet';
import type { ChatSettings, CheatSheet, Concept, Document } from '../types';

interface Props {
  isOpen: boolean;
  onClose: () => void;
  documents: Document[];
  settings: ChatSettings;
}

interface Options {
  page_limit: 1 | 2;
  paper: 'letter' | 'a4';
  landscape: boolean;
}

// Batches read at once. More would trip the CBS endpoint's rate limiting.
const CONCURRENCY = 3;

async function post<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`/api/backend/cheatsheet/${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || data.error || 'Something went wrong. Try again.');
  }
  return res.json();
}

const field =
  'w-full px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-columbia-500';

export default function CheatSheetPanel({ isOpen, onClose, documents, settings }: Props) {
  const [kind, setKind] = useState<Scope['kind']>('all');
  const [folder, setFolder] = useState('');
  const [picked, setPicked] = useState<string[]>([]);
  const [options, setOptions] = useState<Options>({ page_limit: 1, paper: 'letter', landscape: false });
  const [focus, setFocus] = useState('');
  const [progress, setProgress] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [concepts, setConcepts] = useState<Concept[]>([]);
  const [removed, setRemoved] = useState<Set<string>>(new Set());
  const [sheet, setSheet] = useState<CheatSheet | null>(null);
  // Edits made since the preview was laid out.
  const [stale, setStale] = useState(false);

  // Hidden rather than unmounted when closed, so a sheet being made (and paid for) survives.
  if (!isOpen) return null;

  const folders = foldersOf(documents);
  const scope: Scope =
    kind === 'folder'
      ? { kind, folder: folder || folders[0] || '' }
      : kind === 'documents'
        ? { kind, ids: picked }
        : { kind };
  const chosen = documentsInScope(documents, scope);
  const passages = chosen.reduce((sum, d) => sum + d.chunks, 0);
  const busy = progress !== null;

  const layOut = async (list: Concept[]) => {
    setProgress('Fitting the layout…');
    setSheet(await post<CheatSheet>('render', { concepts: list, ...options }));
    setStale(false);
  };

  const run = async (work: () => Promise<void>) => {
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong. Try again.');
    } finally {
      setProgress(null);
    }
  };

  const generate = () =>
    run(async () => {
      setNotice(null);
      setSheet(null);
      setConcepts([]);
      setRemoved(new Set());

      const batches = batchesFor(chosen);
      let done = 0;
      let skipped = 0;
      setProgress(`Finding concepts… 0 of ${batches.length} parts read`);
      const found = await pooled(batches, CONCURRENCY, async (batch) => {
        const body = { ...batch, focus, chat_model: settings.chat_model };
        const read = () => post<{ concepts: Concept[] }>('extract', body);
        let result: Concept[] = [];
        try {
          result = (await read().catch(read)).concepts; // one retry
        } catch {
          skipped++;
        }
        setProgress(`Finding concepts… ${++done} of ${batches.length} parts read`);
        return result;
      });
      if (skipped === batches.length) throw new Error("Couldn't read the documents. Try again.");
      const all = found.flat().slice(0, 3000);
      if (all.length === 0) throw new Error('No concepts found in these documents.');
      if (skipped > 0) {
        setNotice(`${skipped} of ${batches.length} parts couldn't be read, so the sheet may miss things.`);
      }

      setProgress('Writing: merging and grouping the concepts…');
      const organized = await post<{ concepts: Concept[] }>('organize', {
        concepts: all,
        chat_model: settings.chat_model,
      });
      setConcepts(organized.concepts);
      await layOut(organized.concepts);
    });

  const regenerate = () => run(() => layOut(concepts.filter((c) => !removed.has(c.id))));

  const togglePin = (id: string) => {
    setConcepts((list) => list.map((c) => (c.id === id ? { ...c, pinned: !c.pinned } : c)));
    setStale(true);
  };

  const toggleRemoved = (id: string) => {
    setRemoved((ids) => {
      const next = new Set(ids);
      if (!next.delete(id)) next.add(id);
      return next;
    });
    setStale(true);
  };

  const setOption = (change: Partial<Options>) => {
    setOptions((o) => ({ ...o, ...change }));
    setStale(true);
  };

  const cut = new Set(sheet?.cut);
  const topics = [...new Set(concepts.map((c) => c.topic))];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-black/50" onClick={onClose} />
      <div
        role="dialog"
        aria-label="Cheat sheet"
        className="relative bg-white rounded-2xl shadow-xl w-full max-w-6xl h-[92vh] flex flex-col overflow-hidden"
      >
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200">
          <div className="flex items-center gap-2">
            <FileText className="w-5 h-5 text-columbia-600" />
            <h2 className="text-lg font-semibold text-slate-800">Cheat sheet</h2>
          </div>
          <button onClick={onClose} className="p-2 hover:bg-slate-100 rounded-lg" title="Close">
            <X className="w-5 h-5 text-slate-500" />
          </button>
        </div>

        <div className="flex-1 min-h-0 flex flex-col md:flex-row overflow-y-auto md:overflow-hidden">
          <div className="md:w-96 md:overflow-y-auto border-r border-slate-200 p-5 space-y-4 flex-shrink-0">
            <label className="block text-sm font-medium text-slate-700">
              Cover
              <select className={`${field} mt-1`} value={kind} disabled={busy} onChange={(e) => setKind(e.target.value as Scope['kind'])}>
                <option value="all">All documents</option>
                <option value="folder" disabled={folders.length === 0}>One folder</option>
                <option value="documents">Selected documents</option>
              </select>
            </label>
            {kind === 'folder' && (
              <select aria-label="Folder" className={field} value={scope.kind === 'folder' ? scope.folder : ''} disabled={busy} onChange={(e) => setFolder(e.target.value)}>
                {folders.map((f) => (
                  <option key={f}>{f}</option>
                ))}
              </select>
            )}
            {kind === 'documents' && (
              <div className="max-h-40 overflow-y-auto border border-slate-200 rounded-lg p-2 space-y-1">
                {documents.map((d) => (
                  <label key={d.id} className="flex items-start gap-2 text-sm text-slate-700">
                    <input
                      type="checkbox"
                      className="mt-1"
                      disabled={busy}
                      checked={picked.includes(d.id)}
                      onChange={() => setPicked((ids) => (ids.includes(d.id) ? ids.filter((i) => i !== d.id) : [...ids, d.id]))}
                    />
                    <span className="break-all">{d.filename}</span>
                  </label>
                ))}
              </div>
            )}

            <div className="grid grid-cols-3 gap-2">
              <label className="text-sm font-medium text-slate-700">
                Pages
                <select className={`${field} mt-1`} value={options.page_limit} disabled={busy} onChange={(e) => setOption({ page_limit: e.target.value === '2' ? 2 : 1 })}>
                  <option value="1">1</option>
                  <option value="2">2</option>
                </select>
              </label>
              <label className="text-sm font-medium text-slate-700">
                Paper
                <select className={`${field} mt-1`} value={options.paper} disabled={busy} onChange={(e) => setOption({ paper: e.target.value === 'a4' ? 'a4' : 'letter' })}>
                  <option value="letter">Letter</option>
                  <option value="a4">A4</option>
                </select>
              </label>
              <label className="text-sm font-medium text-slate-700">
                Layout
                <select className={`${field} mt-1`} value={options.landscape ? 'l' : 'p'} disabled={busy} onChange={(e) => setOption({ landscape: e.target.value === 'l' })}>
                  <option value="p">Portrait</option>
                  <option value="l">Landscape</option>
                </select>
              </label>
            </div>

            <label className="block text-sm font-medium text-slate-700">
              Focus (optional)
              <textarea
                className={`${field} mt-1`}
                rows={2}
                maxLength={500}
                value={focus}
                disabled={busy}
                placeholder="midterm: weeks 1–6, emphasize regression"
                onChange={(e) => setFocus(e.target.value)}
              />
            </label>

            <button
              onClick={generate}
              disabled={busy || chosen.length === 0}
              className="w-full px-4 py-2.5 bg-columbia-600 text-white rounded-lg hover:bg-columbia-700 disabled:opacity-50 text-sm font-medium"
            >
              Generate
            </button>
            <p className="text-xs text-slate-500">
              Reads all {passages} passages of {chosen.length} document{chosen.length === 1 ? '' : 's'} with
              your AI key. Changing the documents or the focus needs a new Generate.
            </p>

            {progress && (
              <p role="status" className="flex items-center gap-2 text-sm text-slate-600">
                <Loader2 className="w-4 h-4 animate-spin" />
                {progress}
              </p>
            )}
            {error && <p role="alert" className="text-sm text-red-700 bg-red-50 border border-red-200 rounded p-2">{error}</p>}
            {notice && <p className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded p-2">{notice}</p>}

            {concepts.length > 0 && (
              <div className="space-y-3">
                <h3 className="text-sm font-semibold text-slate-800">Concepts</h3>
                {topics.map((topic) => (
                  <div key={topic}>
                    <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{topic}</p>
                    <ul>
                      {concepts.filter((c) => c.topic === topic).map((c) => {
                        const gone = removed.has(c.id);
                        return (
                          <li key={c.id} className="flex items-start gap-1 py-1">
                            <div className="flex-1 min-w-0">
                              <p className={`text-sm ${gone ? 'line-through text-slate-400' : 'text-slate-700'}`}>
                                {c.name}
                                {!gone && cut.has(c.name) && !c.pinned && (
                                  <span className="ml-2 text-xs text-amber-700">cut to fit</span>
                                )}
                              </p>
                              <p className="text-xs text-slate-400 break-all">
                                {c.filename}
                                {c.location && `, ${c.location}`}
                              </p>
                            </div>
                            <button
                              onClick={() => togglePin(c.id)}
                              disabled={busy || gone}
                              aria-pressed={c.pinned ?? false}
                              title={c.pinned ? 'Unpin' : 'Pin: never cut this'}
                              className={`p-1 rounded hover:bg-slate-100 disabled:opacity-30 ${c.pinned ? 'text-columbia-600 bg-columbia-100' : 'text-slate-400'}`}
                            >
                              <Pin className="w-4 h-4" />
                            </button>
                            <button
                              onClick={() => toggleRemoved(c.id)}
                              disabled={busy}
                              title={gone ? 'Put back' : 'Remove'}
                              className="p-1 rounded text-slate-400 hover:bg-slate-100"
                            >
                              {gone ? <Undo2 className="w-4 h-4" /> : <Trash2 className="w-4 h-4" />}
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="flex-1 md:overflow-y-auto bg-slate-100 p-5">
            {concepts.length > 0 && (
              <div className="flex flex-wrap items-center gap-3 mb-3">
                <button onClick={regenerate} disabled={busy || !stale} className="px-3 py-2 text-sm border border-slate-300 bg-white rounded-lg hover:bg-slate-50 disabled:opacity-50">
                  Regenerate
                </button>
                {sheet && !stale && !busy && (
                  <a
                    href={`data:application/pdf;base64,${sheet.pdf}`}
                    download="cheat-sheet.pdf"
                    className="flex items-center gap-2 px-3 py-2 text-sm bg-columbia-600 text-white rounded-lg hover:bg-columbia-700"
                  >
                    <Download className="w-4 h-4" />
                    Download PDF
                  </a>
                )}
                {stale && !busy && <span className="text-sm text-amber-700">Press Regenerate to apply your changes.</span>}
              </div>
            )}
            {sheet ? (
              <>
                <p className="text-sm text-slate-600 mb-2">
                  {sheet.pages} page{sheet.pages === 1 ? '' : 's'} · {sheet.font}pt · {sheet.columns} columns · {sheet.margin}in margins
                </p>
                {!sheet.fits && (
                  <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded p-2 mb-2">
                    Your pinned concepts don&apos;t fit, so some text is missing from the end. Unpin some or allow 2 pages.
                  </p>
                )}
                {sheet.cut.length > 0 && (
                  <p className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded p-2 mb-2">
                    Cut to fit ({sheet.cut.length}): {sheet.cut.join(', ')}
                  </p>
                )}
                {sheet.shortened.length > 0 && (
                  <p className="text-xs text-slate-500 mb-2">Examples shortened: {sheet.shortened.join(', ')}</p>
                )}
                {sheet.images.map((image, i) => (
                  // A data: URL drawn by our own backend; next/image would add nothing.
                  // eslint-disable-next-line @next/next/no-img-element
                  <img key={i} src={`data:image/png;base64,${image}`} alt={`Cheat sheet page ${i + 1}`} className="w-full max-w-3xl mx-auto mb-4 bg-white shadow" />
                ))}
                <p className="text-xs text-slate-500">Check formulas and numbers against your documents before relying on them.</p>
              </>
            ) : (
              <p className="text-sm text-slate-500 text-center mt-16">Your preview will appear here.</p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
