import { describe, expect, it } from 'vitest';
import type { AnalysisResponse } from '../services/api';
import {
  cacheBadgeLabel,
  detectorEnableHint,
  evidenceBullets,
  externalVerifyLinks,
  friendlyApiMessage,
  isHttpUrl,
} from '../services/api';
import {
  buildEvidenceReport,
  buildPlainTextSummary,
  neverAuthenticLabel,
  presentVerdict,
} from './verdict';

const sample = (overrides: Partial<AnalysisResponse> = {}): AnalysisResponse => ({
  id: 'abc123',
  filename: 'photo.jpg',
  status: 'completed',
  trust_score: null,
  calibrated: false,
  verdict: 'Unverified / Inconclusive',
  confidence: 'low',
  metadata_score: 0,
  forensic_score: 0,
  details: {
    why: ['No C2PA Content Credentials were found.'],
    heatmap_base64: 'data:image/png;base64,aaa',
  },
  created_at: '2026-12-22T00:00:00Z',
  evidence: ['No C2PA Content Credentials were found.'],
  mime_type: 'image/jpeg',
  ...overrides,
});

describe('verdict presentation', () => {
  it('maps all four backend verdicts to distinct tones', () => {
    expect(presentVerdict('Verified Origin').tone).toBe('verified');
    expect(presentVerdict('AI-Generated (Disclosed)').tone).toBe('disclosed');
    expect(presentVerdict('Suspicious / Likely AI').tone).toBe('suspicious');
    expect(presentVerdict('Unverified / Inconclusive').tone).toBe('unverified');
  });

  it('adds the probabilistic disclaimer only for suspicious results', () => {
    expect(presentVerdict('Suspicious / Likely AI').disclaimer).toBe(
      'Probabilistic — verify source',
    );
    expect(presentVerdict('Verified Origin').disclaimer).toBeUndefined();
  });

  it('never treats unverified results as authentic', () => {
    const presentation = presentVerdict('Unverified / Inconclusive');
    expect(presentation.headline.toLowerCase()).not.toContain('authentic');
    expect(presentation.summary.toLowerCase()).toContain('not a finding of authenticity');
    expect(neverAuthenticLabel('Unverified / Inconclusive')).toBe(true);
    expect(neverAuthenticLabel('authentic')).toBe(false);
  });
});

describe('API mapping', () => {
  it('prefers top-level evidence bullets from the backend', () => {
    expect(evidenceBullets(sample())).toEqual(['No C2PA Content Credentials were found.']);
  });

  it('maps oversized, invalid, and unreachable errors to plain language', () => {
    expect(friendlyApiMessage(413, 'File exceeds the 10485760 byte upload limit')).toMatch(/too large|exceeds/i);
    expect(friendlyApiMessage(400, 'File is not a valid image')).toMatch(/not a valid image/i);
    expect(friendlyApiMessage(undefined, undefined)).toMatch(/failed/i);
  });

  it('builds a shareable summary and JSON report without the heatmap blob', () => {
    const result = sample({ verdict: 'Suspicious / Likely AI', confidence: 'medium' });
    const text = buildPlainTextSummary(result);
    expect(text).toContain('Suspicious / Likely AI');
    expect(text).toContain('Probabilistic — verify source');
    expect(text).toContain('No C2PA Content Credentials were found.');

    const report = buildEvidenceReport(result);
    expect(report.verdict).toBe('Suspicious / Likely AI');
    expect(JSON.stringify(report)).not.toContain('heatmap_base64');
  });

  it('labels cache hits and explains how to enable a detector', () => {
    expect(cacheBadgeLabel({ hit: true, match_type: 'exact' })).toBe('Cached · exact match');
    expect(cacheBadgeLabel({ hit: true, match_type: 'perceptual' })).toBe('Cached · near match');
    expect(cacheBadgeLabel({ hit: false })).toBeNull();
    expect(detectorEnableHint({ available: false })).toMatch(/HF_API_TOKEN/);
    expect(detectorEnableHint({ available: false })).toMatch(/DETECTOR_MODEL_PATH/);
    expect(detectorEnableHint({ available: false })).toMatch(/ONNX_MODELS_JSON/);
  });

  it('builds external verify links and uses public URLs when available', () => {
    expect(isHttpUrl('https://cdn.example.com/a.jpg')).toBe(true);
    expect(isHttpUrl('javascript:alert(1)')).toBe(false);
    const local = externalVerifyLinks(null);
    expect(local.map((item) => item.label)).toEqual([
      'SynthID Detector',
      'OpenAI Verify',
      'Content Credentials Verify',
      'Google Lens',
      'TinEye',
    ]);
    const linked = externalVerifyLinks('https://cdn.example.com/a.jpg');
    expect(linked.find((item) => item.label === 'Google Lens')?.href).toContain('uploadbyurl');
    expect(linked.find((item) => item.label === 'TinEye')?.href).toContain('tineye.com/search?url=');
  });
});
