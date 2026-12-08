import React, { useEffect, useState } from 'react';
import { Header } from '@/components/Header';
import { Footer } from '@/components/Footer';
import { GenerationForm } from '@/features/generation/GenerationForm';
import { ProcessingView } from '@/features/jobs/ProcessingView';
import { ResultView } from '@/features/results/ResultView';
import {
  ActiveJobSession,
  clearActiveJobSession,
  getActiveJobSession,
  saveActiveJobSession,
  useJobPolling,
} from '@/hooks/useJobPolling';
import { submitGeneration } from '@/lib/api';
import { generateUUID } from '@/lib/utils';
import { ProductInput } from '@/types/api';

type AppWorkflowStep = 'form' | 'processing' | 'result';

export const App: React.FC = () => {
  const [currentStep, setCurrentStep] = useState<AppWorkflowStep>('form');
  const [activeSession, setActiveSession] = useState<ActiveJobSession | null>(() =>
    getActiveJobSession()
  );
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [lastSubmittedInput, setLastSubmittedInput] = useState<ProductInput | null>(null);

  const {
    status,
    result,
    artifactBlobUrl,
    error: pollingError,
    retryPolling,
    reset: resetPolling,
  } = useJobPolling(activeSession);

  // Auto-restore active session from sessionStorage on browser refresh
  useEffect(() => {
    const saved = getActiveJobSession();
    if (saved && saved.jobId) {
      setActiveSession(saved);
      setCurrentStep('processing');
    }
  }, []);

  // Transition to result view once result is loaded
  useEffect(() => {
    if (status?.status === 'completed' && result) {
      setCurrentStep('result');
    }
  }, [status?.status, result]);

  // Form submission handler
  const handleFormSubmit = async (payload: ProductInput) => {
    setIsSubmitting(true);
    setLastSubmittedInput(payload);

    try {
      // Generate a stable UUID4 for idempotency
      const idempotencyKey = generateUUID();
      const submission = await submitGeneration(payload, idempotencyKey);

      const session: ActiveJobSession = {
        jobId: submission.job_id,
        statusUrl: submission.status_url,
        productName: payload.product_name,
        imageUrl: payload.product_image_url,
        idempotencyKey,
      };

      saveActiveJobSession(session);
      setActiveSession(session);
      setCurrentStep('processing');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleCancelOrReset = () => {
    resetPolling();
    setActiveSession(null);
    clearActiveJobSession();
    setCurrentStep('form');
  };

  const handleRetryFailedJob = () => {
    if (lastSubmittedInput) {
      handleFormSubmit(lastSubmittedInput);
    } else {
      retryPolling();
    }
  };

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900 font-sans">
      <Header />

      <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 sm:py-12">
        {/* Step 1: Input Form */}
        {currentStep === 'form' && (
          <div className="space-y-8 animate-in fade-in duration-300">
            {/* Value Proposition Hero */}
            <div className="max-w-3xl space-y-2">
              <span className="text-xs font-bold uppercase tracking-wider text-blue-600 bg-blue-50 px-2.5 py-1 rounded-md border border-blue-200">
                Production AI Creative Engine
              </span>
              <h1 className="text-3xl sm:text-4xl font-extrabold text-slate-900 tracking-tight">
                Turn product photography into high-converting advertisements.
              </h1>
              <p className="text-sm sm:text-base text-slate-600 leading-relaxed">
                Provide an authentic product image URL and core specifications. BILDX AI synthesizes grounded copywriting, art direction, and a deterministic composite advertisement.
              </p>
            </div>

            <GenerationForm
              onSubmit={handleFormSubmit}
              isSubmitting={isSubmitting}
              initialValues={lastSubmittedInput}
            />
          </div>
        )}

        {/* Step 2: Processing Screen */}
        {currentStep === 'processing' && activeSession && (
          <div className="animate-in fade-in duration-300">
            <ProcessingView
              jobId={activeSession.jobId}
              status={status}
              productName={activeSession.productName}
              imageUrl={activeSession.imageUrl}
              error={pollingError}
              onRetry={handleRetryFailedJob}
              onCancel={handleCancelOrReset}
            />
          </div>
        )}

        {/* Step 3: Result Delivery Screen */}
        {currentStep === 'result' && activeSession && result && (
          <div className="animate-in fade-in duration-300">
            <ResultView
              jobId={activeSession.jobId}
              result={result}
              artifactBlobUrl={artifactBlobUrl}
              productName={activeSession.productName}
              onNewAd={handleCancelOrReset}
            />
          </div>
        )}
      </main>

      <Footer />
    </div>
  );
};
