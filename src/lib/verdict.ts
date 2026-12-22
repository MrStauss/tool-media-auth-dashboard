import type { AnalysisResponse, VerdictLabel } from '../services/api';
import { VERDICTS, evidenceBullets } from '../services/api';

export type VerdictTone = 'verified' | 'disclosed' | 'suspicious' | 'unverified';

export interface VerdictPresentation {
  label: VerdictLabel | string;
  tone: VerdictTone;
  headline: string;
  summary: string;
  disclaimer?: string;
}

const PRESENTATIONS: Record<VerdictLabel, VerdictPresentation> = {
  'Verified Origin': {
    label: 'Verified Origin',
    tone: 'verified',
    headline: 'Verified Origin',
    summary:
      'A valid C2PA signature confirms a capture device, and the credentials do not claim AI generation.',
  },
  'AI-Generated (Disclosed)': {
    label: 'AI-Generated (Disclosed)',
    tone: 'disclosed',
    headline: 'AI-Generated (Disclosed)',
    summary:
      'The file itself discloses AI generation through C2PA, IPTC DigitalSourceType, or generator metadata.',
  },
  'Suspicious / Likely AI': {
    label: 'Suspicious / Likely AI',
    tone: 'suspicious',
    headline: 'Suspicious / Likely AI',
    summary:
      'No valid origin credentials were found, and forensic or detector signals look strong.',
    disclaimer: 'Probabilistic — verify source',
  },
  'Unverified / Inconclusive': {
    label: 'Unverified / Inconclusive',
    tone: 'unverified',
    headline: 'Unverified / Inconclusive',
    summary:
      'Metadata is missing or stripped, there is no C2PA origin, and no strong forensic signal was found. This is not a finding of authenticity.',
  },
};

export function isKnownVerdict(value: string): value is VerdictLabel {
  return (VERDICTS as readonly string[]).includes(value);
}

export function presentVerdict(verdict: string): VerdictPresentation {
  if (isKnownVerdict(verdict)) {
    return PRESENTATIONS[verdict];
  }
  return {
    label: verdict || 'Unverified / Inconclusive',
    tone: 'unverified',
    headline: verdict || 'Unverified / Inconclusive',
    summary:
      'The backend returned an unexpected label. Treat this result as inconclusive, never as authentic.',
  };
}

export function neverAuthenticLabel(verdict: string): boolean {
  return !/\bauthentic\b/i.test(verdict);
}

export function buildPlainTextSummary(result: AnalysisResponse): string {
  const presentation = presentVerdict(result.verdict);
  const bullets = evidenceBullets(result);
  const lines = [
    'MediaAuth evidence summary',
    `Scan ID: ${result.id}`,
    `File: ${result.filename}`,
    `Verdict: ${presentation.headline}`,
    `Confidence: ${result.confidence}`,
    presentation.disclaimer ? `Disclaimer: ${presentation.disclaimer}` : null,
    '',
    'Why we labeled it this way:',
    ...bullets.map((item) => `- ${item}`),
    '',
    'This report is probabilistic. Unknown or stripped images are labeled inconclusive, never authentic.',
  ];
  return lines.filter((line) => line !== null).join('\n');
}

export function buildEvidenceReport(result: AnalysisResponse): Record<string, unknown> {
  const { heatmap_base64: _heatmap, ...detailsWithoutHeatmap } = result.details || {};
  return {
    id: result.id,
    filename: result.filename,
    status: result.status,
    verdict: result.verdict,
    confidence: result.confidence,
    mime_type: result.mime_type ?? null,
    created_at: result.created_at,
    trust_score: result.trust_score,
    calibrated: Boolean(result.calibrated),
    agreement: result.agreement ?? result.details?.agreement ?? null,
    evidence_tracks: result.evidence_tracks ?? result.details?.evidence_tracks ?? null,
    evidence: evidenceBullets(result),
    details: detailsWithoutHeatmap,
    notes: {
      ela: 'ELA is a probabilistic visual aid, not proof of manipulation or authenticity.',
      authenticity:
        'Unverified or inconclusive results must not be read as a finding that the image is authentic.',
    },
  };
}
