const DEFAULT_API_URL = 'http://localhost:8000';

export const API_URL = (import.meta.env.VITE_API_URL || DEFAULT_API_URL).replace(/\/$/, '');

export const VERDICTS = [
  'Verified Origin',
  'AI-Generated (Disclosed)',
  'Suspicious / Likely AI',
  'Unverified / Inconclusive',
] as const;

export type VerdictLabel = (typeof VERDICTS)[number];

export type ScanStatus = 'processing' | 'completed' | 'failed' | 'webpage' | string;

export interface C2paDetails {
  exists?: boolean | null;
  valid?: boolean | null;
  issuer?: string | null;
  ai_generated?: boolean | null;
  validation_state?: string | null;
  capture_device?: boolean | null;
}

export interface MetadataDetails {
  camera?: string | null;
  software?: string | null;
  c2pa?: boolean | null;
  editing_software?: boolean | null;
  stripped?: boolean | null;
}

export interface FrequencyDetails {
  available?: boolean | null;
  high_freq_ratio?: number | null;
  spectral_peak_score?: number | null;
  flag?: boolean | null;
  note?: string | null;
  supporting_only?: boolean | null;
}

export interface ForensicDetails {
  ela_score?: number | null;
  ela_probabilistic?: boolean | null;
  ela_supporting_only?: boolean | null;
  detector_available?: boolean | null;
  detector_reason?: string | null;
  detector_provider?: string | null;
  detector_model?: string | null;
  ai_probability?: number | null;
  confidence_band?: string | null;
  disclaimer?: string | null;
  agreement?: string | null;
  frequency?: FrequencyDetails | null;
}

export interface AiDisclosureDetails {
  disclosed?: boolean | null;
  digital_source_types?: string[];
  ai_digital_source_types?: string[];
  png_text_keys?: string[];
  generator_mentions?: string[];
  png_fingerprints?: string[];
  reasons?: string[];
}

export interface DetectorDetails {
  available?: boolean | null;
  configured?: boolean | null;
  prediction?: string | null;
  fake_probability?: number | null;
  ai_probability?: number | null;
  median_ai_probability?: number | null;
  confidence_band?: string | null;
  provider?: string | null;
  model_name?: string | null;
  disclaimer?: string | null;
  reason?: string | null;
  models?: ModelResult[] | null;
  agreement?: string | null;
}

export interface ModelResult {
  provider?: string | null;
  model_name?: string | null;
  available?: boolean | null;
  ai_probability?: number | null;
  median_ai_probability?: number | null;
  confidence_band?: string | null;
  error?: string | null;
  disclaimer?: string | null;
}

export interface CacheDetails {
  hit?: boolean | null;
  match_type?: 'exact' | 'perceptual' | string | null;
  hamming_distance?: number | null;
  sha256?: string | null;
  phash?: string | null;
  cached_at?: string | null;
}

export interface VideoFrameScore {
  index?: number;
  timestamp_sec?: number | null;
  ai_probability?: number | null;
}

export interface VideoDetails {
  frames_sampled?: number | null;
  highest_ai_probability?: number | null;
  max_ai_probability?: number | null;
  median_ai_probability?: number | null;
  decode_error?: string | null;
  temporal_persistence?: boolean | null;
  single_frame_spike?: boolean | null;
  high_score_frames?: {
    count?: number | null;
    ratio?: number | null;
    threshold?: number | null;
  } | null;
  per_frame_scores?: VideoFrameScore[];
  frames?: Array<{
    index?: number;
    timestamp_sec?: number | null;
    ela_score?: number | null;
    ai_probability?: number | null;
    confidence_band?: string | null;
  }>;
}

export interface EvidenceTrack {
  status?: string | null;
  summary?: string | null;
  signals?: string[];
  note?: string | null;
  detector?: Record<string, unknown> | null;
  ela?: Record<string, unknown> | null;
  frequency?: FrequencyDetails | null;
  video?: VideoDetails | null;
}

export interface EvidenceTracks {
  provenance?: EvidenceTrack | null;
  digital_forensics?: EvidenceTrack | null;
  physical_consistency?: EvidenceTrack | null;
  audio?: EvidenceTrack | null;
}

export interface AnalysisDetails {
  evidence?: string[];
  why?: string[];
  c2pa?: C2paDetails | null;
  c2pa_raw?: Record<string, unknown> | null;
  metadata?: MetadataDetails | null;
  forensic?: ForensicDetails | null;
  ai_disclosure?: AiDisclosureDetails | null;
  ela?: Record<string, unknown> | null;
  detector?: DetectorDetails | null;
  cache?: CacheDetails | null;
  models?: ModelResult[] | null;
  video?: VideoDetails | null;
  heatmap_base64?: string | null;
  source_url?: string | null;
  error?: string | null;
  evidence_tracks?: EvidenceTracks | null;
  frequency?: FrequencyDetails | null;
  agreement?: string | null;
  calibrated?: boolean | null;
}

export interface AnalysisResponse {
  id: string;
  filename: string;
  status: ScanStatus;
  trust_score: number | null;
  calibrated?: boolean | null;
  verdict: string;
  confidence: string;
  metadata_score: number;
  forensic_score: number;
  details: AnalysisDetails;
  created_at: string;
  evidence: string[];
  mime_type?: string | null;
  media_type?: string | null;
  cache?: CacheDetails | null;
  models?: ModelResult[] | null;
  source_type?: string | null;
  source_label?: string | null;
  source_url?: string | null;
  video?: VideoDetails | null;
  message?: string | null;
  agreement?: string | null;
  evidence_tracks?: EvidenceTracks | null;
  frequency?: FrequencyDetails | null;
}

export interface ScanHistoryItem {
  id: string;
  created_at: string;
  source_type: string;
  source_label: string;
  media_type: string;
  verdict: string;
  confidence_band?: string | null;
  ai_probability?: number | null;
  cache_hit?: boolean;
  evidence?: string[];
  filename?: string | null;
}

export interface WebpageCheckResponse {
  status: 'webpage';
  verdict: string;
  message: string;
  source_url?: string | null;
  source_label?: string | null;
  evidence?: string[];
}

export class ApiError extends Error {
  readonly status?: number;

  constructor(message: string, status?: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export function friendlyApiMessage(status: number | undefined, detail: unknown): string {
  const parsed = stringifyDetail(detail);

  if (status === 413) {
    return parsed || 'This file is too large. Upload a smaller image or video.';
  }
  if (status === 400) {
    return parsed || 'This file or link could not be checked. Use an original image, video, or direct media URL.';
  }
  if (status === 404) {
    return parsed || 'That scan could not be found.';
  }
  if (status && status >= 500) {
    return parsed || 'The analysis service failed while checking this media.';
  }
  return parsed || 'The analysis request failed.';
}

export function stringifyDetail(detail: unknown): string {
  if (typeof detail === 'string' && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (typeof item === 'string') return item;
        if (item && typeof item === 'object' && 'msg' in item) {
          return String((item as { msg: unknown }).msg);
        }
        return '';
      })
      .filter(Boolean)
      .join(' ');
  }
  return '';
}

async function readError(response: Response): Promise<ApiError> {
  let detail: unknown;
  try {
    const payload = await response.json();
    detail = payload?.detail ?? payload?.message ?? payload;
  } catch {
    detail = undefined;
  }
  return new ApiError(friendlyApiMessage(response.status, detail), response.status);
}

function unreachableError(): ApiError {
  return new ApiError(
    'The analysis service is unreachable. Check that the backend is running and VITE_API_URL is correct.',
  );
}

export async function uploadMedia(
  file: File,
  options?: { bypassCache?: boolean; sourceType?: 'upload' | 'paste' },
): Promise<AnalysisResponse> {
  const formData = new FormData();
  formData.append('file', file);
  formData.append('source_type', options?.sourceType || 'upload');
  if (options?.bypassCache) {
    formData.append('bypass_cache', 'true');
  }

  const url = options?.bypassCache
    ? `${API_URL}/analyze?bypass_cache=true`
    : `${API_URL}/analyze`;

  let response: Response;
  try {
    response = await fetch(url, {
      method: 'POST',
      body: formData,
    });
  } catch {
    throw unreachableError();
  }

  if (!response.ok) {
    throw await readError(response);
  }

  return response.json() as Promise<AnalysisResponse>;
}

export async function analyzeUrl(
  url: string,
  options?: { bypassCache?: boolean },
): Promise<AnalysisResponse | WebpageCheckResponse> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/analyze-url`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url, bypass_cache: Boolean(options?.bypassCache) }),
    });
  } catch {
    throw unreachableError();
  }

  if (!response.ok) {
    throw await readError(response);
  }

  return response.json() as Promise<AnalysisResponse | WebpageCheckResponse>;
}

export async function getScan(id: string): Promise<AnalysisResponse> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/scans/${encodeURIComponent(id)}`);
  } catch {
    throw unreachableError();
  }

  if (!response.ok) {
    throw await readError(response);
  }

  return response.json() as Promise<AnalysisResponse>;
}

export async function listScans(limit = 50, offset = 0): Promise<ScanHistoryItem[]> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/scans?limit=${limit}&offset=${offset}`);
  } catch {
    throw unreachableError();
  }
  if (!response.ok) {
    throw await readError(response);
  }
  const payload = (await response.json()) as { items?: ScanHistoryItem[] };
  return payload.items ?? [];
}

export async function deleteScan(id: string): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/scans/${encodeURIComponent(id)}`, { method: 'DELETE' });
  } catch {
    throw unreachableError();
  }
  if (!response.ok) {
    throw await readError(response);
  }
}

export async function clearScans(): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/scans`, { method: 'DELETE' });
  } catch {
    throw unreachableError();
  }
  if (!response.ok) {
    throw await readError(response);
  }
}

export async function waitForScan(
  initial: AnalysisResponse,
  onUpdate?: (result: AnalysisResponse) => void,
  options?: { intervalMs?: number; timeoutMs?: number },
): Promise<AnalysisResponse> {
  const intervalMs = options?.intervalMs ?? 800;
  const timeoutMs = options?.timeoutMs ?? 60000;
  let current = initial;
  onUpdate?.(current);

  if (current.status !== 'processing') {
    return current;
  }

  const started = Date.now();
  while (current.status === 'processing') {
    if (Date.now() - started > timeoutMs) {
      throw new ApiError('Timed out while waiting for analysis to finish.');
    }
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
    current = await getScan(current.id);
    onUpdate?.(current);
  }

  return current;
}

export function cacheBadgeLabel(cache: CacheDetails | null | undefined): string | null {
  if (!cache?.hit) return null;
  if (cache.match_type === 'perceptual') return 'Cached · near match';
  return 'Cached · exact match';
}

export function detectorEnableHint(detector: DetectorDetails | null | undefined): string {
  if (detector?.available) {
    return detector.disclaimer || 'Probabilistic — verify source';
  }
  return (
    detector?.reason ||
    'No ML detector is configured yet. Set HF_API_TOKEN for Hugging Face Inference, DETECTOR_MODEL_PATH for a local ONNX model, or ONNX_MODELS_JSON for a local multi-model ensemble.'
  );
}

export function evidenceBullets(result: AnalysisResponse): string[] {
  const fromTop = result.evidence?.filter(Boolean) ?? [];
  if (fromTop.length > 0) return fromTop;
  const fromWhy = result.details?.why?.filter(Boolean) ?? [];
  if (fromWhy.length > 0) return fromWhy;
  return result.details?.evidence?.filter(Boolean) ?? [];
}

export function modelResults(result: AnalysisResponse): ModelResult[] {
  return result.models || result.details?.models || result.details?.detector?.models || [];
}

export function agreementLabel(result: AnalysisResponse): string | null {
  return result.agreement || result.details?.agreement || result.details?.detector?.agreement || result.details?.forensic?.agreement || null;
}

export function evidenceTracks(result: AnalysisResponse): EvidenceTracks | null {
  return result.evidence_tracks || result.details?.evidence_tracks || null;
}

export function frequencyDetails(result: AnalysisResponse): FrequencyDetails | null {
  return (
    result.frequency ||
    result.details?.frequency ||
    result.details?.forensic?.frequency ||
    result.details?.evidence_tracks?.digital_forensics?.frequency ||
    null
  );
}

export function isHttpUrl(value: string): boolean {
  try {
    const parsed = new URL(value.trim());
    return parsed.protocol === 'http:' || parsed.protocol === 'https:';
  } catch {
    return false;
  }
}

export function externalVerifyLinks(sourceUrl?: string | null): Array<{ label: string; href: string }> {
  const publicUrl = sourceUrl && isHttpUrl(sourceUrl) ? sourceUrl : null;
  return [
    { label: 'SynthID Detector', href: 'https://synthid.com' },
    { label: 'OpenAI Verify', href: 'https://openai.com/verify' },
    { label: 'Content Credentials Verify', href: 'https://contentcredentials.org/verify' },
    {
      label: 'Google Lens',
      href: publicUrl
        ? `https://lens.google.com/uploadbyurl?url=${encodeURIComponent(publicUrl)}`
        : 'https://lens.google.com/',
    },
    {
      label: 'TinEye',
      href: publicUrl
        ? `https://tineye.com/search?url=${encodeURIComponent(publicUrl)}`
        : 'https://tineye.com/',
    },
  ];
}
