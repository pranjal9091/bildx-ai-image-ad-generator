import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { App } from '@/app/App';

describe('App End-to-End Workflow & Session Restoration', () => {
  beforeEach(() => {
    sessionStorage.clear();
    vi.restoreAllMocks();
  });

  it('starts at the generation form initially', () => {
    render(<App />);
    expect(screen.getByText(/Turn product photography into high-converting advertisements/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Generate Advertisement/i })).toBeInTheDocument();
  });

  it('transitions to processing on form submission and starts polling', async () => {
    const mockSubmission = {
      job_id: 'flow-job-456',
      status: 'pending',
      status_url: '/api/v1/jobs/flow-job-456',
      created_at: '2026-11-22T15:00:00Z',
    };

    const mockStatusProcessing = {
      job_id: 'flow-job-456',
      status: 'processing',
      created_at: '2026-11-22T15:00:00Z',
      updated_at: '2026-11-22T15:00:01Z',
      completed_at: null,
      retry_count: 0,
      max_retries: 2,
      error_message: null,
      error_category: null,
      status_url: '/api/v1/jobs/flow-job-456',
      result_url: '/api/v1/jobs/flow-job-456/result',
      artifact_url: '/api/v1/jobs/flow-job-456/artifact',
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url: RequestInfo | URL) => {
      const urlStr = String(url);
      if (urlStr.includes('/api/v1/generate')) {
        return {
          ok: true,
          status: 202,
          json: async () => mockSubmission,
        } as Response;
      }
      if (urlStr.includes('/api/v1/jobs/flow-job-456')) {
        return {
          ok: true,
          status: 200,
          json: async () => mockStatusProcessing,
        } as Response;
      }
      if (urlStr.includes('/healthz')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ status: 'ok' }),
        } as Response;
      }
      return { ok: false, status: 404 } as Response;
    });

    render(<App />);

    // Load sample preset to populate valid inputs
    fireEvent.click(screen.getByText(/AeroBottle Titanium/i));

    // Submit form
    fireEvent.click(screen.getByRole('button', { name: /Generate Advertisement/i }));

    // Should transition to processing screen
    expect(await screen.findByText(/flow-job-456/i)).toBeInTheDocument();
    expect(screen.getByText(/Generation in Progress/i)).toBeInTheDocument();

    // Verify session was persisted in sessionStorage for page reload protection
    expect(sessionStorage.getItem('bildx_active_job')).toContain('flow-job-456');
  });

  it('restores active job from sessionStorage on reload', async () => {
    sessionStorage.setItem(
      'bildx_active_job',
      JSON.stringify({
        jobId: 'restored-job-789',
        statusUrl: '/api/v1/jobs/restored-job-789',
        productName: 'Restored Item',
        imageUrl: 'https://example.com/item.png',
      })
    );

    const mockStatus = {
      job_id: 'restored-job-789',
      status: 'processing',
      created_at: '2026-11-22T15:00:00Z',
      updated_at: '2026-11-22T15:00:01Z',
      completed_at: null,
      retry_count: 0,
      max_retries: 2,
      error_message: null,
      error_category: null,
      status_url: '/api/v1/jobs/restored-job-789',
      result_url: '/api/v1/jobs/restored-job-789/result',
      artifact_url: '/api/v1/jobs/restored-job-789/artifact',
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url: RequestInfo | URL) => {
      const urlStr = String(url);
      if (urlStr.includes('/healthz')) {
        return { ok: true, json: async () => ({ status: 'ok' }) } as Response;
      }
      if (urlStr.includes('/api/v1/jobs/restored-job-789')) {
        return { ok: true, status: 200, json: async () => mockStatus } as Response;
      }
      return { ok: false, status: 404 } as Response;
    });

    render(<App />);

    // Directly renders processing screen with restored job ID
    expect(await screen.findByText('restored-job-789')).toBeInTheDocument();
    expect(screen.getByText('Restored Item')).toBeInTheDocument();
  });
});
