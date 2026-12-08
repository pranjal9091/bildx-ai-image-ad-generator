import { describe, it, expect, vi, beforeEach } from 'vitest';
import {
  submitGeneration,
  getJobStatus,
  getJobResult,
  fetchArtifactBlob,
} from '@/lib/api';
import { ProductInput } from '@/types/api';

describe('API Client (lib/api.ts)', () => {
  const samplePayload: ProductInput = {
    product_name: 'Test Product',
    product_image_url: 'https://example.com/item.png',
    product_description: 'An engineered high-performance test item for athletes.',
    target_audience: 'Athletes',
    key_benefits: ['Benefit 1', 'Benefit 2'],
    desired_tone: 'Energetic',
  };

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('submitGeneration successfully posts payload and parses 202 response', async () => {
    const mockResponse = {
      job_id: 'job-1234-uuid',
      status: 'pending',
      status_url: '/api/v1/jobs/job-1234-uuid',
      created_at: '2026-11-22T15:00:00Z',
    };

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: true,
      status: 202,
      json: async () => mockResponse,
    } as Response);

    const res = await submitGeneration(samplePayload, 'test-idempotency-key');
    expect(res.job_id).toBe('job-1234-uuid');
    expect(res.status).toBe('pending');

    expect(fetchSpy).toHaveBeenCalledWith(
      '/api/v1/generate',
      expect.objectContaining({
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Idempotency-Key': 'test-idempotency-key',
        },
        body: JSON.stringify(samplePayload),
      })
    );
  });

  it('submitGeneration throws ApiClientError on 422 Unprocessable Entity', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: false,
      status: 422,
      json: async () => ({
        detail: 'Invalid request parameters or payload.',
        error_code: 'VALIDATION_ERROR',
        status_code: 422,
        details: { errors: [{ loc: ['body', 'product_name'], msg: 'Field required' }] },
      }),
    } as Response);

    await expect(submitGeneration(samplePayload)).rejects.toMatchObject({
      status: 422,
      errorCode: 'VALIDATION_ERROR',
    });
  });

  it('submitGeneration throws ApiClientError on 409 Conflict', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: false,
      status: 409,
      json: async () => ({
        detail: 'Idempotency conflict detected.',
        error_code: 'IDEMPOTENCY_CONFLICT',
        status_code: 409,
      }),
    } as Response);

    await expect(submitGeneration(samplePayload, 'key-1')).rejects.toMatchObject({
      status: 409,
      errorCode: 'IDEMPOTENCY_CONFLICT',
    });
  });

  it('getJobStatus calls the status endpoint and returns state', async () => {
    const statusData = {
      job_id: 'job-123',
      status: 'processing',
      created_at: '2026-11-22T15:00:00Z',
      updated_at: '2026-11-22T15:00:01Z',
      completed_at: null,
      retry_count: 0,
      max_retries: 2,
      error_message: null,
      error_category: null,
      status_url: '/api/v1/jobs/job-123',
      result_url: '/api/v1/jobs/job-123/result',
      artifact_url: '/api/v1/jobs/job-123/artifact',
    };

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => statusData,
    } as Response);

    const res = await getJobStatus('job-123');
    expect(res.status).toBe('processing');
    expect(res.job_id).toBe('job-123');
  });

  it('getJobResult returns creative copy and visual direction', async () => {
    const resultData = {
      job_id: 'job-123',
      status: 'completed',
      headline: 'AeroGlide: Pure Speed',
      supporting_text: 'Engineered for athletes with featherlight carbon propulsion.',
      cta: 'Shop AeroGlide',
      visual_direction: 'Minimalist studio lighting with blue rim highlights.',
      artifact_url: '/api/v1/jobs/job-123/artifact',
      completed_at: '2026-11-22T15:00:05Z',
    };

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => resultData,
    } as Response);

    const res = await getJobResult('job-123');
    expect(res.headline).toBe('AeroGlide: Pure Speed');
    expect(res.cta).toBe('Shop AeroGlide');
  });

  it('fetchArtifactBlob returns Blob on valid PNG response', async () => {
    const mockBlob = new Blob(['fake-png-content'], { type: 'image/png' });

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: true,
      status: 200,
      blob: async () => mockBlob,
    } as Response);

    const blob = await fetchArtifactBlob('job-123');
    expect(blob.type).toBe('image/png');
  });
});
