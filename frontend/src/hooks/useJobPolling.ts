import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiClientError, fetchArtifactBlob, getJobResult, getJobStatus } from '@/lib/api';
import { JobResultResponse, JobStatusResponse } from '@/types/api';

const ACTIVE_JOB_STORAGE_KEY = 'bildx_active_job';

export interface ActiveJobSession {
  jobId: string;
  statusUrl?: string;
  productName: string;
  imageUrl: string;
  idempotencyKey?: string;
}

export function saveActiveJobSession(session: ActiveJobSession): void {
  try {
    sessionStorage.setItem(ACTIVE_JOB_STORAGE_KEY, JSON.stringify(session));
  } catch {
    // SessionStorage may be restricted
  }
}

export function getActiveJobSession(): ActiveJobSession | null {
  try {
    const raw = sessionStorage.getItem(ACTIVE_JOB_STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function clearActiveJobSession(): void {
  try {
    sessionStorage.removeItem(ACTIVE_JOB_STORAGE_KEY);
  } catch {
    // Ignore
  }
}

export interface UseJobPollingReturn {
  status: JobStatusResponse | null;
  result: JobResultResponse | null;
  artifactBlobUrl: string | null;
  isPolling: boolean;
  error: ApiClientError | Error | null;
  reconnectCount: number;
  retryPolling: () => void;
  reset: () => void;
}

export function useJobPolling(activeSession: ActiveJobSession | null): UseJobPollingReturn {
  const [status, setStatus] = useState<JobStatusResponse | null>(null);
  const [result, setResult] = useState<JobResultResponse | null>(null);
  const [artifactBlobUrl, setArtifactBlobUrl] = useState<string | null>(null);
  const [isPolling, setIsPolling] = useState<boolean>(false);
  const [error, setError] = useState<ApiClientError | Error | null>(null);
  const [reconnectCount, setReconnectCount] = useState<number>(0);

  const abortControllerRef = useRef<AbortController | null>(null);
  const pollingTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const consecutiveFailuresRef = useRef<number>(0);

  const cleanupArtifactBlob = useCallback(() => {
    if (artifactBlobUrl) {
      URL.revokeObjectURL(artifactBlobUrl);
      setArtifactBlobUrl(null);
    }
  }, [artifactBlobUrl]);

  const reset = useCallback(() => {
    if (pollingTimerRef.current) {
      clearTimeout(pollingTimerRef.current);
      pollingTimerRef.current = null;
    }
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    cleanupArtifactBlob();
    clearActiveJobSession();
    setStatus(null);
    setResult(null);
    setError(null);
    setIsPolling(false);
    consecutiveFailuresRef.current = 0;
  }, [cleanupArtifactBlob]);

  const pollCycle = useCallback(async () => {
    if (!activeSession?.jobId) return;

    // Abort previous in-flight poll request if any
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const currentStatus = await getJobStatus(
        activeSession.jobId,
        activeSession.statusUrl,
        controller.signal
      );

      setStatus(currentStatus);
      consecutiveFailuresRef.current = 0; // Reset network failure backoff counter

      if (currentStatus.status === 'completed') {
        setIsPolling(false);

        // Fetch creative copy result
        try {
          const res = await getJobResult(
            activeSession.jobId,
            currentStatus.result_url || undefined,
            controller.signal
          );
          setResult(res);
        } catch (resultErr) {
          setError(resultErr instanceof Error ? resultErr : new Error(String(resultErr)));
        }

        // Fetch PNG artifact blob
        try {
          const blob = await fetchArtifactBlob(
            activeSession.jobId,
            currentStatus.artifact_url || undefined,
            controller.signal
          );
          const blobUrl = URL.createObjectURL(blob);
          setArtifactBlobUrl(blobUrl);
        } catch (artifactErr) {
          setError(artifactErr instanceof Error ? artifactErr : new Error(String(artifactErr)));
        }

        return; // Complete; stop polling
      }

      if (currentStatus.status === 'failed') {
        setIsPolling(false);
        setError(
          new ApiClientError(
            currentStatus.error_message || 'Ad generation failed on worker.',
            409,
            currentStatus.error_category || 'JOB_FAILED'
          )
        );
        return; // Failed; stop polling
      }

      // Schedule next poll interval (1000ms)
      pollingTimerRef.current = setTimeout(pollCycle, 1000);
    } catch (err: unknown) {
      if (controller.signal.aborted) return;

      consecutiveFailuresRef.current += 1;
      const failures = consecutiveFailuresRef.current;

      // Exponential backoff up to 5s on intermittent network failure
      const backoffMs = Math.min(1000 * Math.pow(1.5, failures), 5000);

      if (failures >= 5) {
        // High failure threshold reached; pause and report recoverable error
        setIsPolling(false);
        setError(
          err instanceof Error
            ? err
            : new ApiClientError('Lost connection to backend status service.', 0, 'NETWORK_ERROR')
        );
      } else {
        pollingTimerRef.current = setTimeout(pollCycle, backoffMs);
      }
    }
  }, [activeSession]);

  const retryPolling = useCallback(() => {
    setError(null);
    consecutiveFailuresRef.current = 0;
    setIsPolling(true);
    setReconnectCount((prev) => prev + 1);
    pollCycle();
  }, [pollCycle]);

  useEffect(() => {
    if (!activeSession?.jobId) {
      setIsPolling(false);
      return;
    }

    setIsPolling(true);
    pollCycle();

    // Listen to tab visibility changes: immediate wakeup when user refocuses tab
    const handleVisibilityChange = () => {
      if (document.visibilityState === 'visible' && !error && status?.status !== 'completed' && status?.status !== 'failed') {
        if (pollingTimerRef.current) {
          clearTimeout(pollingTimerRef.current);
        }
        pollCycle();
      }
    };

    document.addEventListener('visibilitychange', handleVisibilityChange);

    return () => {
      document.removeEventListener('visibilitychange', handleVisibilityChange);
      if (pollingTimerRef.current) {
        clearTimeout(pollingTimerRef.current);
      }
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
    };
  }, [activeSession?.jobId]); // Only re-initiate on distinct job session

  return {
    status,
    result,
    artifactBlobUrl,
    isPolling,
    error,
    reconnectCount,
    retryPolling,
    reset,
  };
}
