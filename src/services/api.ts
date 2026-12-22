const DEFAULT_API_URL = 'http://localhost:8000';

export const API_URL = (import.meta.env.VITE_API_URL || DEFAULT_API_URL).replace(/\/$/, '');

export const VERDICTS = [
  'Verified Origin',
  'AI-Generated (Disclosed)',
  'Suspicious / Likely AI',
  'Unverified / Inconclusive',
] as const;

export type VerdictLabel = (typeof VERDICTS)[number];

export type ScanStatus = 'processing' | 'completed' | 'failed' | string;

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

export interface ForensicDetails {
  ela_score?: number | null;
  ela_probabilistic?: boolean | null;
  detector_available?: boolean | null;
  detector_reason?: string | null;
  detector_provider?: string | null;
  detector_model?: string | null;
  ai_probability?: number | null;
  confidence_band?: string | null;
  disclaimer?: string | null;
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
  confidence_band?: string | null;
  provider?: string | null;
  model_name?: string | null;
  disclaimer?: string | null;
  reason?: string | null;
}

export interface CacheDetails {
  hit?: boolean | null;
  match_type?: 'exact' | 'perceptual' | string | null;
  hamming_distance?: number | null;
  sha256?: string | null;
  phash?: string | null;
  cached_at?: string | null;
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
  heatmap_base64?: string | null;
  error?: string | null;
}

export interface AnalysisResponse {
  id: string;
  filename: string;
  status: ScanStatus;
  trust_score: number;
  verdict: string;
  confidence: string;
  metadata_score: number;
  forensic_score: number;
  details: AnalysisDetails;
  created_at: string;
  evidence: string[];
  mime_type?: string | null;
  cache?: CacheDetails | null;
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
    return parsed || 'This file is too large. Upload an image under the server size limit.';
  }
  if (status === 400) {
    return parsed || 'This file is not a valid image. Upload a JPEG, PNG, WEBP, GIF, or TIFF.';
  }
  if (status === 404) {
    return parsed || 'That scan could not be found.';
  }
  if (status && status >= 500) {
    return parsed || 'The analysis service failed while checking this image.';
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
  options?: { bypassCache?: boolean },
): Promise<AnalysisResponse> {
  const formData = new FormData();
  formData.append('file', file);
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
    'No ML detector is configured yet. Set HF_API_TOKEN for Hugging Face Inference, or DETECTOR_MODEL_PATH for a local ONNX model.'
  );
}

export function evidenceBullets(result: AnalysisResponse): string[] {
  const fromTop = result.evidence?.filter(Boolean) ?? [];
  if (fromTop.length > 0) return fromTop;
  const fromWhy = result.details?.why?.filter(Boolean) ?? [];
  if (fromWhy.length > 0) return fromWhy;
  return result.details?.evidence?.filter(Boolean) ?? [];
}
