import { History, ScanSearch, Shield } from 'lucide-react';
import { useEffect, useState } from 'react';
import { AnalysisResults } from '../components/AnalysisResults';
import { Dropzone } from '../components/Dropzone';
import { HistoryList } from '../components/HistoryList';
import {
  ApiError,
  analyzeUrl,
  clearScans,
  deleteScan,
  getScan,
  listScans,
  uploadMedia,
  waitForScan,
  type AnalysisResponse,
  type ScanHistoryItem,
  type WebpageCheckResponse,
} from '../services/api';

type ViewState = 'idle' | 'analyzing' | 'done' | 'error' | 'webpage';
type TabId = 'check' | 'history';

function isWebpage(result: AnalysisResponse | WebpageCheckResponse): result is WebpageCheckResponse {
  return result.status === 'webpage';
}

export default function App() {
  const [tab, setTab] = useState<TabId>('check');
  const [view, setView] = useState<ViewState>('idle');
  const [error, setError] = useState<string | null>(null);
  const [webpageMessage, setWebpageMessage] = useState<string | null>(null);
  const [statusText, setStatusText] = useState('Analyzing media…');
  const [result, setResult] = useState<AnalysisResponse | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewKind, setPreviewKind] = useState<'image' | 'video' | null>(null);
  const [currentFile, setCurrentFile] = useState<File | null>(null);
  const [currentUrl, setCurrentUrl] = useState<string | null>(null);
  const [urlValue, setUrlValue] = useState('');
  const [rescanning, setRescanning] = useState(false);
  const [history, setHistory] = useState<ScanHistoryItem[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyHint, setHistoryHint] = useState(false);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  async function refreshHistory() {
    setHistoryLoading(true);
    try {
      setHistory(await listScans());
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Could not load history.');
    } finally {
      setHistoryLoading(false);
    }
  }

  useEffect(() => {
    if (tab === 'history') {
      void refreshHistory();
    }
  }, [tab]);

  function resetCheck() {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setPreviewUrl(null);
    setPreviewKind(null);
    setCurrentFile(null);
    setCurrentUrl(null);
    setResult(null);
    setError(null);
    setWebpageMessage(null);
    setRescanning(false);
    setHistoryHint(false);
    setView('idle');
    setStatusText('Analyzing media…');
  }

  async function finishResult(uploaded: AnalysisResponse) {
    const finished = await waitForScan(uploaded, (update) => {
      if (update.status === 'processing') {
        setStatusText('Analysis is still running…');
      }
    });
    if (finished.status === 'failed') {
      throw new ApiError(finished.details?.error || 'Analysis failed before a verdict could be produced.');
    }
    setResult(finished);
    setView('done');
  }

  async function handleFile(file: File, sourceType: 'upload' | 'paste' = 'upload', bypassCache = false) {
    if (!bypassCache && previewUrl) URL.revokeObjectURL(previewUrl);
    const nextPreview = bypassCache && previewUrl ? previewUrl : URL.createObjectURL(file);
    setPreviewUrl(nextPreview);
    setPreviewKind(file.type.startsWith('video/') || /\.(mp4|mov|webm|m4v)$/i.test(file.name) ? 'video' : 'image');
    setCurrentFile(file);
    setCurrentUrl(null);
    if (!bypassCache) setResult(null);
    setError(null);
    setWebpageMessage(null);
    setHistoryHint(false);
    setRescanning(bypassCache);
    setView('analyzing');
    setStatusText(bypassCache ? 'Re-scanning without cache…' : 'Uploading and analyzing…');
    setTab('check');

    try {
      const uploaded = await uploadMedia(file, { bypassCache, sourceType });
      await finishResult(uploaded);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Something went wrong while checking this media.');
      setView('error');
    } finally {
      setRescanning(false);
    }
  }

  async function handleUrl(url: string, bypassCache = false) {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setPreviewUrl(null);
    setPreviewKind(null);
    setCurrentFile(null);
    setCurrentUrl(url);
    setUrlValue(url);
    setResult(null);
    setError(null);
    setWebpageMessage(null);
    setHistoryHint(false);
    setRescanning(bypassCache);
    setView('analyzing');
    setStatusText('Checking link…');
    setTab('check');

    try {
      const uploaded = await analyzeUrl(url, { bypassCache });
      if (isWebpage(uploaded)) {
        setWebpageMessage(uploaded.message);
        setView('webpage');
        return;
      }
      await finishResult(uploaded);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Something went wrong while checking this link.');
      setView('error');
    } finally {
      setRescanning(false);
    }
  }

  async function openHistoryItem(id: string) {
    try {
      const scan = await getScan(id);
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      setPreviewUrl(null);
      setPreviewKind(scan.media_type === 'video' ? 'video' : 'image');
      setCurrentFile(null);
      setCurrentUrl(scan.source_url || null);
      setResult(scan);
      setHistoryHint(true);
      setView('done');
      setTab('check');
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Could not open that review.');
      setView('error');
      setTab('check');
    }
  }

  const tabs = (
    <nav className="hidden sm:flex items-center gap-2">
      <TabButton active={tab === 'check'} onClick={() => setTab('check')} label="Check" />
      <TabButton active={tab === 'history'} onClick={() => setTab('history')} label="History" />
    </nav>
  );

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 pb-24 sm:pb-0">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-3 px-4 py-3 sm:px-6 sm:py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-slate-900 text-white">
              <Shield className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-lg font-semibold sm:text-xl">MediaAuth</h1>
              <p className="text-sm text-slate-600">Personal media verification</p>
            </div>
          </div>
          {tabs}
        </div>
      </header>

      <main className="mx-auto flex max-w-5xl flex-col gap-5 px-4 py-5 sm:gap-6 sm:px-6 sm:py-8">
        {tab === 'history' ? (
          <HistoryList
            items={history}
            loading={historyLoading}
            onOpen={(id) => void openHistoryItem(id)}
            onDelete={(id) => {
              void deleteScan(id).then(refreshHistory);
            }}
            onClear={() => {
              void clearScans().then(refreshHistory);
            }}
          />
        ) : (
          <>
            <section className="space-y-2">
              <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">Check media</h2>
              <p className="max-w-3xl text-sm leading-relaxed text-slate-600 sm:text-base">
                Results use four honest labels: Verified Origin, AI-Generated (Disclosed),
                Suspicious / Likely AI, and Unverified / Inconclusive. Unknown media is never
                labeled authentic.
              </p>
            </section>

            {view !== 'done' ? (
              <Dropzone
                disabled={view === 'analyzing'}
                urlValue={urlValue}
                onUrlChange={setUrlValue}
                onFile={(file, sourceType) => void handleFile(file, sourceType)}
                onUrl={(url) => void handleUrl(url)}
                onReject={(message) => {
                  setError(message);
                  setView('error');
                }}
              />
            ) : null}

            {view === 'analyzing' ? (
              <div className="rounded-2xl border border-slate-200 bg-white p-5">
                <div className="flex items-center gap-3">
                  <div className="h-5 w-5 animate-spin rounded-full border-2 border-slate-300 border-t-slate-900" />
                  <p className="text-sm sm:text-base">{statusText}</p>
                </div>
                {previewUrl && previewKind === 'video' ? (
                  <video src={previewUrl} controls className="mt-4 max-h-64 w-full rounded-xl bg-slate-100" />
                ) : previewUrl ? (
                  <img
                    src={previewUrl}
                    alt="Selected media preview"
                    className="mt-4 max-h-64 w-full rounded-xl object-contain bg-slate-100"
                  />
                ) : null}
              </div>
            ) : null}

            {view === 'error' && error ? (
              <div className="rounded-2xl border border-red-200 bg-red-50 p-5">
                <p className="font-medium text-red-800">Could not check this media</p>
                <p className="mt-2 text-sm text-red-700">{error}</p>
                <button
                  type="button"
                  onClick={resetCheck}
                  className="mt-4 inline-flex min-h-11 items-center rounded-xl bg-slate-900 px-4 py-2 text-sm font-medium text-white"
                >
                  Try another file
                </button>
              </div>
            ) : null}

            {view === 'webpage' && webpageMessage ? (
              <div className="rounded-2xl border border-amber-200 bg-amber-50 p-5">
                <p className="font-medium text-amber-900">This link is a webpage</p>
                <p className="mt-2 text-sm text-amber-800">{webpageMessage}</p>
                <button
                  type="button"
                  onClick={resetCheck}
                  className="mt-4 inline-flex min-h-11 items-center rounded-xl bg-slate-900 px-4 py-2 text-sm font-medium text-white"
                >
                  Check another file or link
                </button>
              </div>
            ) : null}

            {view === 'done' && result ? (
              <AnalysisResults
                result={result}
                previewUrl={previewUrl}
                previewKind={previewKind}
                onReset={resetCheck}
                historyHint={historyHint}
                onRescanFresh={
                  currentFile
                    ? () => void handleFile(currentFile, 'upload', true)
                    : currentUrl
                      ? () => void handleUrl(currentUrl, true)
                      : undefined
                }
                rescanning={rescanning}
              />
            ) : null}
          </>
        )}

        <footer className="pb-4 text-xs leading-relaxed text-slate-500 sm:text-sm">
          Detection is probabilistic and can be wrong. Do not treat a label as the sole basis for
          decisions about a person or a news image. Copyright 2026. All rights reserved.
        </footer>
      </main>

      <nav className="fixed inset-x-0 bottom-0 z-20 border-t border-slate-200 bg-white/95 px-4 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-2 sm:hidden">
        <div className="mx-auto grid max-w-5xl grid-cols-2 gap-2">
          <button
            type="button"
            onClick={() => setTab('check')}
            className={`inline-flex min-h-12 items-center justify-center gap-2 rounded-xl text-sm font-medium ${
              tab === 'check' ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-800'
            }`}
          >
            <ScanSearch className="h-4 w-4" />
            Check
          </button>
          <button
            type="button"
            onClick={() => setTab('history')}
            className={`inline-flex min-h-12 items-center justify-center gap-2 rounded-xl text-sm font-medium ${
              tab === 'history' ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-800'
            }`}
          >
            <History className="h-4 w-4" />
            History
          </button>
        </div>
      </nav>
    </div>
  );
}

function TabButton({ active, onClick, label }: { active: boolean; onClick: () => void; label: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`inline-flex min-h-11 items-center rounded-xl px-4 py-2 text-sm font-medium ${
        active ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-800'
      }`}
    >
      {label}
    </button>
  );
}
