import {
  AlertTriangle,
  Check,
  ChevronDown,
  Copy,
  Download,
  HelpCircle,
  Image as ImageIcon,
  Layers,
  RotateCcw,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { useMemo, useState, type ReactNode } from 'react';
import { buildEvidenceReport, buildPlainTextSummary, presentVerdict } from '../lib/verdict';
import type { AnalysisResponse, EvidenceTrack } from '../services/api';
import {
  agreementLabel,
  cacheBadgeLabel,
  detectorEnableHint,
  evidenceBullets,
  evidenceTracks,
  externalVerifyLinks,
  frequencyDetails,
  modelResults,
} from '../services/api';

interface AnalysisResultsProps {
  result: AnalysisResponse;
  previewUrl?: string | null;
  previewKind?: 'image' | 'video' | null;
  onReset: () => void;
  onRescanFresh?: () => void;
  rescanning?: boolean;
  historyHint?: boolean;
}

const TONE_STYLES = {
  verified: {
    wrap: 'border-emerald-300 bg-emerald-50',
    badge: 'bg-emerald-600 text-white',
    icon: ShieldCheck,
  },
  disclosed: {
    wrap: 'border-amber-300 bg-amber-50',
    badge: 'bg-violet-700 text-white',
    icon: Sparkles,
  },
  suspicious: {
    wrap: 'border-red-300 bg-red-50',
    badge: 'bg-red-600 text-white',
    icon: AlertTriangle,
  },
  unverified: {
    wrap: 'border-slate-300 bg-slate-100',
    badge: 'bg-slate-600 text-white',
    icon: HelpCircle,
  },
} as const;

function yesNo(value: boolean | null | undefined): string {
  if (value === true) return 'Yes';
  if (value === false) return 'No';
  return 'Unknown';
}

function display(value: string | number | null | undefined, fallback = 'Not reported'): string {
  if (value === null || value === undefined || value === '') return fallback;
  return String(value);
}

const TRACK_LABELS: Record<string, string> = {
  provenance: 'Provenance',
  digital_forensics: 'Digital Forensics',
  physical_consistency: 'Physical Consistency',
  audio: 'Audio',
};

function trackTone(status: string | null | undefined): string {
  if (!status || status === 'not_configured' || status === 'missing' || status === 'unavailable') {
    return 'border-slate-200 bg-slate-50 text-slate-700';
  }
  if (status === 'verified_origin') return 'border-emerald-200 bg-emerald-50 text-emerald-900';
  if (status === 'disclosed_ai' || status === 'ml_signal' || status === 'persistent_ml_signal') {
    return 'border-amber-200 bg-amber-50 text-amber-950';
  }
  if (status === 'single_frame_spike' || status === 'model_disagreement' || status === 'inconclusive') {
    return 'border-slate-300 bg-white text-slate-800';
  }
  return 'border-slate-200 bg-white text-slate-800';
}

function formatTrackStatus(status: string): string {
  return status
    .replaceAll('_', ' ')
    .replace(/\bai\b/gi, 'AI')
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

function formatAgreement(value: string | null): string | null {
  if (!value) return null;
  const labels: Record<string, string> = {
    agree_ai: 'Models agree: AI',
    agree_human: 'Models agree: human',
    disagree: 'Models disagree',
    single_model: 'Single model',
    unavailable: 'Models unavailable',
  };
  return labels[value] || value;
}

export function AnalysisResults({
  result,
  previewUrl,
  previewKind,
  onReset,
  onRescanFresh,
  rescanning = false,
  historyHint = false,
}: AnalysisResultsProps) {
  const presentation = presentVerdict(result.verdict);
  const tone = TONE_STYLES[presentation.tone];
  const Icon = tone.icon;
  const bullets = evidenceBullets(result);
  const heatmap = result.details?.heatmap_base64 || null;
  const [showHeatmap, setShowHeatmap] = useState(false);
  const [copied, setCopied] = useState(false);
  const [detailsOpen, setDetailsOpen] = useState(false);

  const summary = useMemo(() => buildPlainTextSummary(result), [result]);
  const c2pa = result.details?.c2pa;
  const metadata = result.details?.metadata;
  const forensic = result.details?.forensic;
  const disclosure = result.details?.ai_disclosure;
  const detector = result.details?.detector;
  const cache = result.cache || result.details?.cache;
  const cacheLabel = cacheBadgeLabel(cache);
  const aiProbability =
    typeof detector?.ai_probability === 'number'
      ? detector.ai_probability
      : typeof detector?.fake_probability === 'number'
        ? detector.fake_probability
        : typeof forensic?.ai_probability === 'number'
          ? forensic.ai_probability
          : null;
  const models = modelResults(result);
  const video = result.video || result.details?.video;
  const tracks = evidenceTracks(result);
  const frequency = frequencyDetails(result);
  const agreement = formatAgreement(agreementLabel(result));
  const frameScores =
    video?.per_frame_scores ||
    video?.frames?.map((frame) => ({
      index: frame.index,
      timestamp_sec: frame.timestamp_sec,
      ai_probability: frame.ai_probability,
    })) ||
    [];
  const sourceUrl = result.source_url || result.details?.source_url;
  const externalLinks = externalVerifyLinks(sourceUrl);
  const highlightExternal =
    result.verdict === 'Unverified / Inconclusive' || result.verdict === 'Suspicious / Likely AI';
  const isVideo = (previewKind || result.media_type) === 'video';

  async function copySummary() {
    try {
      await navigator.clipboard.writeText(summary);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  function downloadReport() {
    const blob = new Blob([JSON.stringify(buildEvidenceReport(result), null, 2)], {
      type: 'application/json',
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `mediaauth-${result.id}.json`;
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="space-y-5">
      <div className={`rounded-2xl border p-5 sm:p-6 ${tone.wrap}`}>
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex items-start gap-3">
            <div className={`mt-0.5 rounded-xl p-2 ${tone.badge}`}>
              <Icon className="h-6 w-6" />
            </div>
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Warning label
              </p>
              <h2 className="text-2xl font-semibold text-slate-900">{presentation.headline}</h2>
              <p className="mt-2 text-sm sm:text-base text-slate-700">{presentation.summary}</p>
              {presentation.disclaimer ? (
                <p className="mt-3 inline-flex rounded-full bg-red-600 px-3 py-1 text-xs font-semibold text-white">
                  {presentation.disclaimer}
                </p>
              ) : null}
            </div>
          </div>
          <div className="min-w-0 text-sm text-slate-600 sm:max-w-[14rem] sm:shrink-0 sm:text-right">
            <p className="font-medium text-slate-800 break-words">{result.filename}</p>
            <p className="break-words">Scan {result.id}</p>
            <p>Confidence: {result.confidence}</p>
            <p>Trust score: {result.calibrated && typeof result.trust_score === 'number' ? result.trust_score : 'Uncalibrated'}</p>
            {cacheLabel ? (
              <p className="mt-2 inline-flex rounded-full bg-slate-800 px-3 py-1 text-xs font-semibold text-white">
                {cacheLabel}
              </p>
            ) : null}
          </div>
        </div>
      </div>

      {tracks ? (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {(['provenance', 'digital_forensics', 'physical_consistency', 'audio'] as const).map((key) => {
            const track: EvidenceTrack | null | undefined = tracks[key];
            const status = track?.status || 'not_configured';
            return (
              <article key={key} className={`rounded-2xl border p-3 sm:p-4 ${trackTone(status)}`}>
                <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                  {TRACK_LABELS[key]}
                </p>
                <p className="mt-1 text-sm font-semibold">{formatTrackStatus(status)}</p>
                <p className="mt-2 text-xs leading-relaxed sm:text-sm">{track?.summary || track?.note || 'No details reported.'}</p>
              </article>
            );
          })}
        </div>
      ) : null}

      <div className="grid gap-5 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 sm:p-5">
          <div className="mb-3 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <h3 className="font-semibold text-slate-900">
              {showHeatmap ? 'ELA heatmap' : isVideo ? 'Uploaded video' : 'Uploaded image'}
            </h3>
            <button
              type="button"
              onClick={() => setShowHeatmap((value) => !value)}
              disabled={!heatmap}
              className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-slate-300 px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {showHeatmap ? <ImageIcon className="h-4 w-4" /> : <Layers className="h-4 w-4" />}
              {showHeatmap ? 'Show original' : isVideo ? 'Show frame heatmap' : 'Show ELA heatmap'}
            </button>
          </div>
          <div className="overflow-hidden rounded-xl bg-slate-950">
            {showHeatmap && heatmap ? (
              <img
                src={heatmap}
                alt="Error Level Analysis heatmap"
                className="mx-auto max-h-[28rem] w-full object-contain"
              />
            ) : previewUrl && isVideo ? (
              <video src={previewUrl} controls className="mx-auto max-h-[28rem] w-full" />
            ) : previewUrl ? (
              <img
                src={previewUrl}
                alt="Uploaded image preview"
                className="mx-auto max-h-[28rem] w-full object-contain"
              />
            ) : heatmap ? (
              <img
                src={heatmap}
                alt="Stored ELA heatmap"
                className="mx-auto max-h-[28rem] w-full object-contain"
              />
            ) : (
              <p className="p-6 text-sm text-slate-300">
                Original media is not stored. This review shows the saved verdict and evidence only.
              </p>
            )}
          </div>
          <p className="mt-3 text-xs sm:text-sm leading-relaxed text-slate-600">
            ELA is compression/re-save context, not proof of AI. Bright regions can appear after ordinary
            re-saving, screenshots, or social-media recompression, and a quiet heatmap does not prove
            media is authentic.
          </p>
          {!heatmap ? (
            <p className="mt-2 text-xs text-slate-500">No ELA heatmap was returned for this scan.</p>
          ) : null}
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-4 sm:p-5">
          <h3 className="font-semibold text-slate-900">Why we labeled it this way</h3>
          <ul className="mt-3 space-y-3">
            {bullets.map((item) => (
              <li key={item} className="flex gap-2 text-sm leading-relaxed text-slate-700">
                <Check className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>

      <div className="flex flex-col gap-3 sm:flex-row">
        <button
          type="button"
          onClick={copySummary}
          className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm font-medium text-slate-800 hover:bg-slate-50"
        >
          <Copy className="h-4 w-4" />
          {copied ? 'Copied summary' : 'Copy summary'}
        </button>
        <button
          type="button"
          onClick={downloadReport}
          className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm font-medium text-slate-800 hover:bg-slate-50"
        >
          <Download className="h-4 w-4" />
          Download JSON report
        </button>
        {cacheLabel && onRescanFresh ? (
          <button
            type="button"
            onClick={onRescanFresh}
            disabled={rescanning}
            className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RotateCcw className="h-4 w-4" />
            {rescanning ? 'Re-scanning…' : 'Re-scan fresh'}
          </button>
        ) : null}
        <button
          type="button"
          onClick={onReset}
          className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl bg-slate-900 px-4 py-3 text-sm font-medium text-white hover:bg-slate-800"
        >
          <RotateCcw className="h-4 w-4" />
          Check another file
        </button>
      </div>

      {historyHint ? (
        <p className="text-sm text-slate-600">
          Re-scan by uploading or pasting the original file again. History does not keep the raw media.
        </p>
      ) : null}

      {models.length > 0 ? (
        <div className="rounded-2xl border border-slate-200 bg-white p-4 sm:p-5">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <h3 className="font-semibold text-slate-900">Detector models</h3>
            {agreement ? (
              <span
                className={`inline-flex w-fit rounded-full px-3 py-1 text-xs font-semibold ${
                  agreementLabel(result) === 'disagree'
                    ? 'bg-amber-100 text-amber-950'
                    : 'bg-slate-100 text-slate-800'
                }`}
              >
                {agreement}
              </span>
            ) : null}
          </div>
          <p className="mt-1 text-sm text-slate-600">
            Each model is shown separately so agreement and disagreement stay visible.
          </p>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            {models.map((model) => (
              <div key={`${model.provider}-${model.model_name}`} className="rounded-xl border border-slate-200 p-3">
                <p className="text-sm font-medium text-slate-900">
                  {model.model_name || (model.available ? 'Configured model' : 'No detector configured')}
                </p>
                <p className="text-xs text-slate-500">{model.provider || 'unknown provider'}</p>
                <p className="mt-2 text-sm text-slate-700">
                  {model.available && typeof model.ai_probability === 'number'
                    ? `AI probability ${model.ai_probability.toFixed(2)} · ${model.confidence_band || 'unbanded'}`
                    : model.error || 'Unavailable'}
                </p>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {video ? (
        <div className="rounded-2xl border border-slate-200 bg-white p-4 sm:p-5">
          <h3 className="font-semibold text-slate-900">Video frame summary</h3>
          <p className="mt-2 text-sm text-slate-700">
            Sampled {video.frames_sampled ?? 0} frame(s). Median AI probability{' '}
            {typeof video.median_ai_probability === 'number' ? video.median_ai_probability.toFixed(2) : 'n/a'};
            max{' '}
            {typeof (video.max_ai_probability ?? video.highest_ai_probability) === 'number'
              ? Number(video.max_ai_probability ?? video.highest_ai_probability).toFixed(2)
              : 'n/a'}
            . {video.high_score_frames?.count ?? 0} of {video.frames_sampled ?? 0} frames flagged.
          </p>
          {video.single_frame_spike ? (
            <p className="mt-2 text-sm text-amber-800">
              A single sampled frame spiked while the others stayed low. Inspect that frame; this is not
              treated as persistent AI evidence.
            </p>
          ) : null}
          {frameScores.length > 0 ? (
            <div className="mt-4 flex h-16 items-end gap-1" aria-label="Per-frame AI probability bars">
              {frameScores.map((frame, index) => {
                const probability = frame.ai_probability;
                const scored = typeof probability === 'number';
                const score = scored ? probability : 0;
                const heightPx = scored ? Math.max(8, Math.round(score * 64)) : 8;
                return (
                  <div
                    key={`${frame.index ?? index}-${frame.timestamp_sec ?? index}`}
                    className="flex h-16 min-w-0 flex-1 flex-col justify-end"
                  >
                    <div
                      className={`w-full rounded-t ${
                        scored ? (score >= 0.8 ? 'bg-red-500' : 'bg-slate-500') : 'bg-slate-300'
                      }`}
                      style={{ height: `${heightPx}px` }}
                      title={`Frame ${frame.index ?? index}: ${scored ? score.toFixed(2) : 'n/a'}`}
                    />
                  </div>
                );
              })}
            </div>
          ) : null}
          {frameScores.length > 0 && frameScores.every((frame) => typeof frame.ai_probability !== 'number') ? (
            <p className="mt-2 text-xs text-slate-500">
              Per-frame bars stay visible even when no ML detector is configured. Scores are n/a until a detector is enabled.
            </p>
          ) : null}
          {video.decode_error ? <p className="mt-2 text-sm text-amber-800">{video.decode_error}</p> : null}
        </div>
      ) : null}

      <div
        className={`rounded-2xl border p-4 sm:p-5 ${
          highlightExternal ? 'border-amber-300 bg-amber-50' : 'border-slate-200 bg-white'
        }`}
      >
        <h3 className="font-semibold text-slate-900">Verify further externally</h3>
        <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
          {externalLinks.map((link) => (
            <a
              key={link.label}
              href={link.href}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex min-h-12 items-center justify-center rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800"
            >
              {link.label}
            </a>
          ))}
        </div>
        <p className="mt-3 text-xs sm:text-sm text-slate-600">
          External services receive any file or URL you choose to upload or open there.
        </p>
      </div>

      <div className="rounded-2xl border border-slate-200 bg-white">
        <button
          type="button"
          onClick={() => setDetailsOpen((value) => !value)}
          className="flex w-full items-center justify-between px-4 py-4 text-left sm:px-5"
        >
          <span className="font-semibold text-slate-900">Technical details</span>
          <ChevronDown className={`h-5 w-5 text-slate-500 transition ${detailsOpen ? 'rotate-180' : ''}`} />
        </button>
        {detailsOpen ? (
          <div className="space-y-4 border-t border-slate-200 px-4 py-4 text-sm text-slate-700 sm:px-5">
            <DetailBlock title="C2PA Content Credentials">
              <DetailRow label="Manifest present" value={yesNo(c2pa?.exists)} />
              <DetailRow label="Signature valid" value={yesNo(c2pa?.valid)} />
              <DetailRow label="Validation state" value={display(c2pa?.validation_state)} />
              <DetailRow label="Issuer" value={display(c2pa?.issuer)} />
              <DetailRow label="Capture device confirmed" value={yesNo(c2pa?.capture_device)} />
              <DetailRow label="AI-generation claim" value={yesNo(c2pa?.ai_generated)} />
            </DetailBlock>

            <DetailBlock title="EXIF and editing software">
              <DetailRow label="Camera" value={display(metadata?.camera)} />
              <DetailRow label="Software" value={display(metadata?.software)} />
              <DetailRow label="Metadata stripped" value={yesNo(metadata?.stripped)} />
              <p className="text-slate-600">
                Editing software records history. It does not prove authenticity, and it does not
                increase a trust finding.
              </p>
            </DetailBlock>

            <DetailBlock title="AI disclosure">
              <DetailRow label="Disclosed" value={yesNo(disclosure?.disclosed)} />
              <DetailRow
                label="DigitalSourceType"
                value={display(disclosure?.ai_digital_source_types?.join(', ') || disclosure?.digital_source_types?.join(', '))}
              />
              <DetailRow
                label="Generator mentions"
                value={display(disclosure?.generator_mentions?.join('; '))}
              />
              {disclosure?.reasons?.length ? (
                <ul className="list-disc space-y-1 pl-5">
                  {disclosure.reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              ) : (
                <p>No AI disclosure metadata was reported.</p>
              )}
            </DetailBlock>

            <DetailBlock title="Forensics and ML detector">
              <DetailRow
                label="ELA score"
                value={
                  typeof forensic?.ela_score === 'number'
                    ? forensic.ela_score.toFixed(3)
                    : 'Not reported'
                }
              />
              <DetailRow label="ELA treated as proof" value="No — compression/re-save context only" />
              <DetailRow
                label="FFT available"
                value={yesNo(frequency?.available)}
              />
              <DetailRow
                label="FFT high-frequency ratio"
                value={
                  typeof frequency?.high_freq_ratio === 'number'
                    ? frequency.high_freq_ratio.toFixed(3)
                    : 'Not reported'
                }
              />
              <DetailRow
                label="FFT spectral peak score"
                value={
                  typeof frequency?.spectral_peak_score === 'number'
                    ? frequency.spectral_peak_score.toFixed(3)
                    : 'Not reported'
                }
              />
              <DetailRow label="FFT flag" value={frequency?.flag ? 'Supporting signal' : 'No strong spectral flag'} />
              <p className="text-slate-600">
                {frequency?.note ||
                  'FFT frequency metrics are supporting Digital Forensics context, not proof of AI.'}
              </p>
              <DetailRow
                label="ML detector available"
                value={yesNo(forensic?.detector_available ?? detector?.available)}
              />
              <DetailRow
                label="Detector provider"
                value={display(detector?.provider || forensic?.detector_provider, 'Not configured')}
              />
              <DetailRow
                label="Model"
                value={display(detector?.model_name || forensic?.detector_model, 'None')}
              />
              <DetailRow
                label="AI probability"
                value={aiProbability === null ? 'No score' : aiProbability.toFixed(2)}
              />
              <DetailRow
                label="Confidence band"
                value={display(detector?.confidence_band || forensic?.confidence_band, 'Not scored')}
              />
              <DetailRow
                label="Detector disclaimer"
                value={display(
                  detector?.disclaimer || forensic?.disclaimer,
                  'Probabilistic — verify source',
                )}
              />
              <DetailRow
                label="Detector status"
                value={
                  detector?.available ?? forensic?.detector_available
                    ? 'Available'
                    : 'Unavailable'
                }
              />
              {!(detector?.available ?? forensic?.detector_available) ? (
                <p className="text-slate-600">{detectorEnableHint(detector)}</p>
              ) : (
                <p className="text-slate-600">
                  Detector scores are probabilistic and can be wrong. A valid C2PA capture
                  signature or disclosed AI metadata still takes precedence.
                </p>
              )}
            </DetailBlock>

            {cache ? (
              <DetailBlock title="Local scan cache">
                <DetailRow label="Served from cache" value={yesNo(cache.hit)} />
                <DetailRow label="Match type" value={display(cache.match_type, 'Fresh scan')} />
                <DetailRow
                  label="Hamming distance"
                  value={
                    typeof cache.hamming_distance === 'number'
                      ? String(cache.hamming_distance)
                      : 'Not reported'
                  }
                />
                <DetailRow label="SHA-256" value={display(cache.sha256)} />
                <DetailRow label="Perceptual hash" value={display(cache.phash)} />
                <p className="text-slate-600">
                  The cache stores hashes and verdict metadata only. Raw uploaded images are not kept.
                </p>
              </DetailBlock>
            ) : null}
          </div>
        ) : null}
      </div>
    </section>
  );
}

function DetailBlock({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="space-y-2">
      <h4 className="font-medium text-slate-900">{title}</h4>
      {children}
    </div>
  );
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col gap-0.5 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
      <span className="shrink-0 text-slate-500">{label}</span>
      <span className="min-w-0 break-all sm:max-w-[70%] sm:text-right">{value}</span>
    </div>
  );
}
