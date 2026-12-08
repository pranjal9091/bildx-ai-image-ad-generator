import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { ProcessingView } from '@/features/jobs/ProcessingView';
import { ResultView } from '@/features/results/ResultView';
import { JobResultResponse, JobStatusResponse } from '@/types/api';

describe('ProcessingView Component', () => {
  const sampleStatus: JobStatusResponse = {
    job_id: 'proc-job-999',
    status: 'processing',
    created_at: '2026-11-22T15:00:00Z',
    updated_at: '2026-11-22T15:00:02Z',
    completed_at: null,
    retry_count: 0,
    max_retries: 2,
    error_message: null,
    error_category: null,
    status_url: '/api/v1/jobs/proc-job-999',
    result_url: '/api/v1/jobs/proc-job-999/result',
    artifact_url: '/api/v1/jobs/proc-job-999/artifact',
  };

  it('renders product name, job id, and processing state', () => {
    render(
      <ProcessingView
        jobId="proc-job-999"
        status={sampleStatus}
        productName="Titanium Flask"
        imageUrl="https://example.com/flask.png"
        error={null}
        onRetry={vi.fn()}
        onCancel={vi.fn()}
      />
    );

    expect(screen.getByText('Titanium Flask')).toBeInTheDocument();
    expect(screen.getByText('proc-job-999')).toBeInTheDocument();
    expect(screen.getByText(/Generation in Progress/i)).toBeInTheDocument();
    expect(screen.getByText(/Grounded Copywriting Synthesis/i)).toBeInTheDocument();
  });

  it('renders error message and retry button when execution fails', () => {
    const handleRetry = vi.fn();
    const failedStatus: JobStatusResponse = {
      ...sampleStatus,
      status: 'failed',
      error_message: 'Rate limit exceeded on upstream provider.',
      error_category: 'PROVIDER_RATE_LIMIT',
    };

    render(
      <ProcessingView
        jobId="proc-job-999"
        status={failedStatus}
        productName="Titanium Flask"
        imageUrl="https://example.com/flask.png"
        error={new Error('Provider rate limit')}
        onRetry={handleRetry}
        onCancel={vi.fn()}
      />
    );

    expect(screen.getByText(/Job Execution Encountered an Error/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Rate limit exceeded on upstream provider/i)
    ).toBeInTheDocument();

    const retryBtn = screen.getByRole('button', { name: /Retry Generation/i });
    fireEvent.click(retryBtn);
    expect(handleRetry).toHaveBeenCalled();
  });
});

describe('ResultView Component', () => {
  const sampleResult: JobResultResponse = {
    job_id: 'completed-job-111',
    status: 'completed',
    headline: 'UltraLight Speed: Run Unstoppable',
    supporting_text: 'Engineered with carbon propulsion plate for elite marathon runners.',
    cta: 'Shop Now',
    visual_direction: 'Crisp studio photography on dark slate background.',
    artifact_url: '/api/v1/jobs/completed-job-111/artifact',
    completed_at: '2026-11-22T15:00:10Z',
  };

  it('renders generated headline, supporting copy, cta, and visual direction', () => {
    render(
      <ResultView
        jobId="completed-job-111"
        result={sampleResult}
        artifactBlobUrl="blob:http://localhost/test-ad.png"
        productName="AeroGlide Shoes"
        onNewAd={vi.fn()}
      />
    );

    expect(screen.getByText('UltraLight Speed: Run Unstoppable')).toBeInTheDocument();
    expect(
      screen.getByText(/Engineered with carbon propulsion plate for elite marathon runners/i)
    ).toBeInTheDocument();
    expect(screen.getByText('Shop Now')).toBeInTheDocument();
    expect(
      screen.getByText(/Crisp studio photography on dark slate background/i)
    ).toBeInTheDocument();
  });

  it('handles copy actions for headline, supporting text, and cta', async () => {
    render(
      <ResultView
        jobId="completed-job-111"
        result={sampleResult}
        artifactBlobUrl="blob:http://localhost/test-ad.png"
        productName="AeroGlide Shoes"
        onNewAd={vi.fn()}
      />
    );

    const copyButtons = screen.getAllByRole('button', { name: /Copy/i });
    expect(copyButtons.length).toBeGreaterThan(0);

    // Click first copy button
    fireEvent.click(copyButtons[0]);
    expect(navigator.clipboard.writeText).toHaveBeenCalled();
  });

  it('handles download action', () => {
    render(
      <ResultView
        jobId="completed-job-111"
        result={sampleResult}
        artifactBlobUrl="blob:http://localhost/test-ad.png"
        productName="AeroGlide Shoes"
        onNewAd={vi.fn()}
      />
    );

    const downloadButtons = screen.getAllByRole('button', { name: /Download PNG/i });
    expect(downloadButtons.length).toBeGreaterThan(0);

    // Click download
    fireEvent.click(downloadButtons[0]);
  });
});
