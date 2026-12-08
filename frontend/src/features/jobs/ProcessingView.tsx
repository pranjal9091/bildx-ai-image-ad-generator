import React from 'react';
import { Badge } from '@/components/Badge';
import { Button } from '@/components/Button';
import { JobStatusResponse } from '@/types/api';
import {
  Loader2,
  AlertTriangle,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Palette,
  CheckCircle2,
  ArrowLeft,
  Copy,
  Check,
} from 'lucide-react';

export interface ProcessingViewProps {
  jobId: string;
  status: JobStatusResponse | null;
  productName: string;
  imageUrl: string;
  error: Error | null;
  onRetry: () => void;
  onCancel: () => void;
}

export const ProcessingView: React.FC<ProcessingViewProps> = ({
  jobId,
  status,
  productName,
  imageUrl,
  error,
  onRetry,
  onCancel,
}) => {
  const [copiedId, setCopiedId] = React.useState(false);

  const handleCopyJobId = () => {
    navigator.clipboard.writeText(jobId);
    setCopiedId(true);
    setTimeout(() => setCopiedId(false), 2000);
  };

  const isFailed = status?.status === 'failed' || Boolean(error);
  const currentStatus = status?.status || 'pending';

  const illustrativeStages = [
    {
      title: 'Product Brief & Security Pre-Flight',
      desc: 'Validating product attributes, DNS resolution, and anti-SSRF IP pinning.',
      icon: <ShieldCheck className="w-4 h-4 text-emerald-600" />,
      active: currentStatus === 'pending' || currentStatus === 'processing',
      done: currentStatus === 'completed',
    },
    {
      title: 'Grounded Copywriting Synthesis',
      desc: 'Crafting headline (≤8 words), copy (≤20 words), and CTA (≤4 words).',
      icon: <Sparkles className="w-4 h-4 text-blue-600" />,
      active: currentStatus === 'processing',
      done: currentStatus === 'completed',
    },
    {
      title: 'Deterministic Canvas Compositing',
      desc: 'Lanczos hero asset scaling, contrast scrims, and typography rasterization.',
      icon: <Palette className="w-4 h-4 text-purple-600" />,
      active: currentStatus === 'processing',
      done: currentStatus === 'completed',
    },
    {
      title: 'PNG Artifact Verification & Storage',
      desc: 'Verifying on-disk signature and generating high-resolution download.',
      icon: <CheckCircle2 className="w-4 h-4 text-amber-600" />,
      active: currentStatus === 'processing',
      done: currentStatus === 'completed',
    },
  ];

  return (
    <div className="max-w-3xl mx-auto space-y-8 py-4">
      {/* Top Bar with Cancel / Back Button */}
      <div className="flex items-center justify-between">
        <button
          onClick={onCancel}
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-slate-800 transition-colors"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Return to Editor</span>
        </button>

        <div className="flex items-center gap-2">
          <Badge status={currentStatus} />
        </div>
      </div>

      {/* Main Status Container */}
      <div className="bg-white border border-slate-200/90 rounded-2xl p-6 sm:p-10 shadow-sm space-y-8">
        {/* Header with Product Thumbnail and Live Spinner */}
        <div className="flex flex-col sm:flex-row items-center gap-6 pb-6 border-b border-slate-100">
          <div className="w-24 h-24 rounded-xl bg-slate-100 border border-slate-200 flex-shrink-0 overflow-hidden p-2 flex items-center justify-center">
            {imageUrl ? (
              <img
                src={imageUrl}
                alt={productName}
                className="w-full h-full object-contain"
              />
            ) : (
              <div className="w-8 h-8 rounded-full bg-slate-200 animate-pulse" />
            )}
          </div>

          <div className="space-y-1.5 text-center sm:text-left flex-1">
            <div className="flex items-center justify-center sm:justify-start gap-2">
              <h2 className="text-xl font-bold text-slate-900 tracking-tight">
                {productName || 'Generating Advertisement'}
              </h2>
            </div>
            <div className="flex items-center justify-center sm:justify-start gap-2 text-xs text-slate-500">
              <span>Job ID:</span>
              <code className="bg-slate-100 px-2 py-0.5 rounded text-[11px] font-mono text-slate-700">
                {jobId}
              </code>
              <button
                type="button"
                onClick={handleCopyJobId}
                className="p-1 text-slate-400 hover:text-slate-600 rounded transition-colors"
                title="Copy Job ID"
              >
                {copiedId ? (
                  <Check className="w-3.5 h-3.5 text-emerald-600" />
                ) : (
                  <Copy className="w-3.5 h-3.5" />
                )}
              </button>
            </div>
            <p className="text-xs text-slate-400 pt-1">
              Authoritative asynchronous worker is processing your ad in SQLite queue.
            </p>
          </div>
        </div>

        {/* Processing State Animation & Explanation */}
        {!isFailed ? (
          <div className="space-y-6">
            <div className="flex items-center gap-3 p-4 rounded-xl bg-blue-50/70 border border-blue-100 text-blue-900">
              <Loader2 className="w-5 h-5 text-blue-600 animate-spin flex-shrink-0" />
              <div className="text-xs">
                <p className="font-semibold text-blue-950">
                  Generation in Progress ({currentStatus.toUpperCase()})
                </p>
                <p className="text-blue-700 mt-0.5">
                  AI creative synthesis and Pillow compositing are running concurrently. This typically completes in 2–5 seconds.
                </p>
              </div>
            </div>

            {/* Illustrative Pipeline Stage Progression */}
            <div className="space-y-3 pt-2">
              <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                Orchestration Stages (Illustrative)
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {illustrativeStages.map((stage, idx) => (
                  <div
                    key={idx}
                    className="p-4 rounded-xl border border-slate-200/80 bg-slate-50/50 space-y-1.5 transition-all"
                  >
                    <div className="flex items-center gap-2">
                      <div className="p-1 rounded-md bg-white border border-slate-200 shadow-2xs">
                        {stage.icon}
                      </div>
                      <span className="text-xs font-bold text-slate-800">
                        {stage.title}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-500 leading-relaxed">
                      {stage.desc}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        ) : (
          /* Error State */
          <div className="space-y-6">
            <div className="p-6 rounded-xl border border-red-200 bg-red-50 text-red-900 space-y-3">
              <div className="flex items-center gap-2 text-red-800 font-bold text-sm">
                <AlertTriangle className="w-5 h-5 text-red-600 flex-shrink-0" />
                <span>Job Execution Encountered an Error</span>
              </div>
              <p className="text-xs text-red-700 leading-relaxed font-mono bg-red-100/60 p-3 rounded-lg border border-red-200/80">
                {status?.error_message || error?.message || 'Unknown execution failure.'}
              </p>
              {status?.error_category && (
                <p className="text-[11px] text-red-600">
                  Category:{' '}
                  <span className="font-semibold uppercase tracking-wider">
                    {status.error_category}
                  </span>
                </p>
              )}
            </div>

            <div className="flex items-center justify-end gap-3 pt-4 border-t border-slate-100">
              <Button variant="outline" onClick={onCancel}>
                Edit Brief & Resubmit
              </Button>
              <Button
                variant="primary"
                onClick={onRetry}
                leftIcon={<RotateCcw className="w-4 h-4" />}
              >
                Retry Generation
              </Button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
