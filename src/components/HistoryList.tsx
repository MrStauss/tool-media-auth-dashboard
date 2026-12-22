import { Trash2 } from 'lucide-react';
import { presentVerdict } from '../lib/verdict';
import type { ScanHistoryItem } from '../services/api';

interface HistoryListProps {
  items: ScanHistoryItem[];
  loading?: boolean;
  onOpen: (id: string) => void;
  onDelete: (id: string) => void;
  onClear: () => void;
}

const BADGE: Record<string, string> = {
  verified: 'bg-emerald-600 text-white',
  disclosed: 'bg-violet-700 text-white',
  suspicious: 'bg-red-600 text-white',
  unverified: 'bg-slate-600 text-white',
};

export function HistoryList({ items, loading, onOpen, onDelete, onClear }: HistoryListProps) {
  return (
    <section className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold text-slate-900">History</h2>
          <p className="text-sm text-slate-600">Past reviews stay on this machine. Raw media is not stored.</p>
        </div>
        {items.length > 0 ? (
          <button
            type="button"
            onClick={onClear}
            className="inline-flex min-h-11 items-center rounded-xl border border-slate-300 px-3 py-2 text-sm font-medium text-slate-800"
          >
            Clear
          </button>
        ) : null}
      </div>

      {loading ? <p className="text-sm text-slate-600">Loading history…</p> : null}

      {!loading && items.length === 0 ? (
        <div className="rounded-2xl border border-slate-200 bg-white p-5 text-sm text-slate-600">
          No saved reviews yet. Check a photo, video, or link to start a history.
        </div>
      ) : null}

      <div className="space-y-3">
        {items.map((item) => {
          const presentation = presentVerdict(item.verdict);
          return (
            <article key={item.id} className="rounded-2xl border border-slate-200 bg-white p-4">
              <button type="button" onClick={() => onOpen(item.id)} className="w-full text-left">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="truncate font-medium text-slate-900">{item.source_label || item.filename}</p>
                    <p className="mt-1 text-xs text-slate-500">
                      {new Date(item.created_at).toLocaleString()} · {item.media_type} · {item.source_type}
                    </p>
                  </div>
                  <span className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-semibold ${BADGE[presentation.tone]}`}>
                    {presentation.headline}
                  </span>
                </div>
                <p className="mt-3 text-sm text-slate-700">
                  Detector:{' '}
                  {typeof item.ai_probability === 'number' ? item.ai_probability.toFixed(2) : 'No score'}
                  {item.confidence_band ? ` · ${item.confidence_band}` : ''}
                  {item.cache_hit ? ' · cached' : ''}
                </p>
                {item.evidence?.[0] ? (
                  <p className="mt-2 line-clamp-2 text-sm text-slate-600">{item.evidence[0]}</p>
                ) : null}
                <p className="mt-2 text-xs text-slate-500">Tap to open the full review. Re-scan by uploading the original file again.</p>
              </button>
              <button
                type="button"
                onClick={() => onDelete(item.id)}
                className="mt-3 inline-flex min-h-11 items-center gap-2 rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-800"
              >
                <Trash2 className="h-4 w-4" />
                Delete
              </button>
            </article>
          );
        })}
      </div>
    </section>
  );
}
