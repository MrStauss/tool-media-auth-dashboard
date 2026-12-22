import { Shield } from 'lucide-react';
import { useEffect, useState } from 'react';
import { AnalysisResults } from '../components/AnalysisResults';
import { Dropzone } from '../components/Dropzone';
import { ApiError, uploadMedia, waitForScan, type AnalysisResponse } from '../services/api';

type ViewState = 'idle' | 'analyzing' | 'done' | 'error';

export default function App() {
  const [view, setView] = useState<ViewState>('idle');
  const [error, setError] = useState<string | null>(null);
  const [statusText, setStatusText] = useState('Analyzing image…');
  const [result, setResult] = useState<AnalysisResponse | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [currentFile, setCurrentFile] = useState<File | null>(null);
  const [rescanning, setRescanning] = useState(false);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  function reset() {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setPreviewUrl(null);
    setCurrentFile(null);
    setResult(null);
    setError(null);
    setRescanning(false);
    setView('idle');
    setStatusText('Analyzing image…');
  }

  async function handleFile(file: File, bypassCache = false) {
    if (!bypassCache && previewUrl) URL.revokeObjectURL(previewUrl);
    const nextPreview = bypassCache && previewUrl ? previewUrl : URL.createObjectURL(file);
    setPreviewUrl(nextPreview);
    setCurrentFile(file);
    if (!bypassCache) setResult(null);
    setError(null);
    setRescanning(bypassCache);
    setView('analyzing');
    setStatusText(bypassCache ? 'Re-scanning without cache…' : 'Uploading and analyzing…');

    try {
      const uploaded = await uploadMedia(file, { bypassCache });
      const finished = await waitForScan(uploaded, (update) => {
        if (update.status === 'processing') {
          setStatusText('Analysis is still running…');
        }
      });
      if (finished.status === 'failed') {
        throw new ApiError(
          finished.details?.error || 'Analysis failed before a verdict could be produced.',
        );
      }
      setResult(finished);
      setView('done');
    } catch (caught) {
      const message =
        caught instanceof ApiError
          ? caught.message
          : 'Something went wrong while checking this image.';
      setError(message);
      setView('error');
    } finally {
      setRescanning(false);
    }
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center gap-3 px-4 py-4 sm:px-6">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-slate-900 text-white">
            <Shield className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-lg font-semibold sm:text-xl">MediaAuth</h1>
            <p className="text-sm text-slate-600">Personal AI and media authenticity checker</p>
          </div>
        </div>
      </header>

      <main className="mx-auto flex max-w-5xl flex-col gap-6 px-4 py-6 sm:px-6 sm:py-8">
        <section className="space-y-2">
          <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">
            Check an image on this machine
          </h2>
          <p className="max-w-3xl text-sm leading-relaxed text-slate-600 sm:text-base">
            Results use four honest labels: Verified Origin, AI-Generated (Disclosed),
            Suspicious / Likely AI, and Unverified / Inconclusive. Unknown images are never
            labeled authentic.
          </p>
        </section>

        {view !== 'done' ? (
          <Dropzone
            disabled={view === 'analyzing'}
            onFile={handleFile}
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
            {previewUrl ? (
              <img
                src={previewUrl}
                alt="Selected image preview"
                className="mt-4 max-h-64 w-full rounded-xl object-contain bg-slate-100"
              />
            ) : null}
          </div>
        ) : null}

        {view === 'error' && error ? (
          <div className="rounded-2xl border border-red-200 bg-red-50 p-5">
            <p className="font-medium text-red-800">Could not check this image</p>
            <p className="mt-2 text-sm text-red-700">{error}</p>
            <button
              type="button"
              onClick={reset}
              className="mt-4 inline-flex min-h-11 items-center rounded-xl bg-slate-900 px-4 py-2 text-sm font-medium text-white"
            >
              Try another image
            </button>
          </div>
        ) : null}

        {view === 'done' && result && previewUrl ? (
          <AnalysisResults
            result={result}
            previewUrl={previewUrl}
            onReset={reset}
            onRescanFresh={currentFile ? () => handleFile(currentFile, true) : undefined}
            rescanning={rescanning}
          />
        ) : null}

        <footer className="pb-8 text-xs leading-relaxed text-slate-500 sm:text-sm">
          Detection is probabilistic and can be wrong. Do not treat a label as the sole basis for
          decisions about a person or a news image. Copyright 2026. All rights reserved.
        </footer>
      </main>
    </div>
  );
}
