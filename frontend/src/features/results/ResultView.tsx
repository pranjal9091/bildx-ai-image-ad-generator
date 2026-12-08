import React, { useState } from 'react';
import { Badge } from '@/components/Badge';
import { Button } from '@/components/Button';
import { JobResultResponse } from '@/types/api';
import { formatTimestamp } from '@/lib/utils';
import {
  Download,
  Copy,
  Check,
  ExternalLink,
  Sparkles,
  ArrowLeft,
  FileText,
  MousePointerClick,
  Palette,
  Maximize2,
  X,
} from 'lucide-react';

export interface ResultViewProps {
  jobId: string;
  result: JobResultResponse;
  artifactBlobUrl: string | null;
  productName: string;
  onNewAd: () => void;
}

export const ResultView: React.FC<ResultViewProps> = ({
  jobId,
  result,
  artifactBlobUrl,
  productName,
  onNewAd,
}) => {
  const [copiedHeadline, setCopiedHeadline] = useState(false);
  const [copiedSupporting, setCopiedSupporting] = useState(false);
  const [copiedCta, setCopiedCta] = useState(false);
  const [copiedAll, setCopiedAll] = useState(false);
  const [isModalOpen, setIsModalOpen] = useState(false);

  // Reliable browser download from blob URL or direct endpoint
  const handleDownload = () => {
    const filename = `bildx-ad-${jobId.slice(0, 8)}.png`;
    const downloadUrl = artifactBlobUrl || result.artifact_url;

    const link = document.createElement('a');
    link.href = downloadUrl;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const copyToClipboard = (text: string, setter: (val: boolean) => void) => {
    navigator.clipboard.writeText(text);
    setter(true);
    setTimeout(() => setter(false), 2000);
  };

  const handleCopyAll = () => {
    const bundle = `PRODUCT: ${productName}
HEADLINE: ${result.headline}
BODY: ${result.supporting_text}
CTA: ${result.cta}
VISUAL DIRECTION: ${result.visual_direction}`;
    copyToClipboard(bundle, setCopiedAll);
  };

  const displayImageSrc = artifactBlobUrl || result.artifact_url;

  return (
    <div className="space-y-8 py-2">
      {/* Top Bar Navigation */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-slate-200">
        <div className="flex items-center gap-3">
          <Button
            variant="ghost"
            size="sm"
            onClick={onNewAd}
            leftIcon={<ArrowLeft className="w-4 h-4" />}
          >
            Create Another Ad
          </Button>
          <span className="text-slate-300">|</span>
          <div className="flex items-center gap-2">
            <Badge status="completed" />
            <span className="text-xs text-slate-500">
              Completed at {formatTimestamp(result.completed_at)}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={handleCopyAll}
            leftIcon={
              copiedAll ? (
                <Check className="w-3.5 h-3.5 text-emerald-600" />
              ) : (
                <Copy className="w-3.5 h-3.5" />
              )
            }
          >
            {copiedAll ? 'Copied All!' : 'Copy Bundle'}
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={handleDownload}
            leftIcon={<Download className="w-4 h-4" />}
          >
            Download PNG
          </Button>
        </div>
      </div>

      {/* Main Two-Column Delivery Workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
        {/* Left Column: Composed Advertisement Preview (Prominent) */}
        <div className="lg:col-span-6 space-y-4">
          <div className="bg-white border border-slate-200/90 rounded-2xl p-5 sm:p-6 shadow-sm space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <span className="text-xs font-semibold text-slate-700 tracking-wide uppercase">
                  Finished Advertisement
                </span>
                <p className="text-[11px] text-slate-400">
                  1080×1080 PNG • Mathematical Aspect Preservation
                </p>
              </div>

              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setIsModalOpen(true)}
                  className="p-1.5 text-slate-500 hover:text-slate-900 hover:bg-slate-100 rounded-lg transition-colors"
                  title="Expand preview"
                >
                  <Maximize2 className="w-4 h-4" />
                </button>
                <a
                  href={displayImageSrc}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="p-1.5 text-slate-500 hover:text-slate-900 hover:bg-slate-100 rounded-lg transition-colors"
                  title="Open image in new tab"
                >
                  <ExternalLink className="w-4 h-4" />
                </a>
              </div>
            </div>

            {/* Canvas Container */}
            <div className="aspect-square w-full rounded-xl bg-slate-900/5 border border-slate-200/80 overflow-hidden relative shadow-sm group">
              <img
                src={displayImageSrc}
                alt={`${productName} advertisement`}
                className="w-full h-full object-contain cursor-pointer transition-transform duration-300 group-hover:scale-[1.01]"
                onClick={() => setIsModalOpen(true)}
              />
              <div className="absolute bottom-3 right-3 opacity-0 group-hover:opacity-100 transition-opacity bg-black/70 backdrop-blur-xs text-white text-[10px] px-2 py-1 rounded-md font-medium pointer-events-none">
                Click to inspect
              </div>
            </div>

            <div className="flex items-center justify-between pt-2">
              <div className="text-[11px] text-slate-400">
                Asset ID: <code className="font-mono">{jobId.slice(0, 8)}</code>
              </div>
              <Button
                variant="outline"
                size="sm"
                onClick={handleDownload}
                leftIcon={<Download className="w-3.5 h-3.5" />}
              >
                Save High-Res PNG
              </Button>
            </div>
          </div>
        </div>

        {/* Right Column: Structured Creative Deliverables & Actions */}
        <div className="lg:col-span-6 space-y-6">
          {/* Product Header */}
          <div>
            <span className="text-xs font-semibold text-blue-600 tracking-wider uppercase">
              Grounded Creative Deliverable
            </span>
            <h1 className="text-2xl font-bold text-slate-900 tracking-tight mt-1">
              {productName}
            </h1>
          </div>

          {/* Deliverables Cards */}
          <div className="space-y-4">
            {/* 1. Headline Card */}
            <div className="bg-white border border-slate-200/90 rounded-xl p-5 shadow-sm space-y-2 relative group hover:border-blue-200 transition-colors">
              <div className="flex items-center justify-between text-xs font-semibold text-slate-500 uppercase tracking-wide">
                <span className="flex items-center gap-1.5">
                  <FileText className="w-3.5 h-3.5 text-blue-600" />
                  Grounded Headline (≤ 8 Words)
                </span>
                <button
                  type="button"
                  onClick={() => copyToClipboard(result.headline, setCopiedHeadline)}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-500 hover:text-blue-600 transition-colors"
                >
                  {copiedHeadline ? (
                    <>
                      <Check className="w-3.5 h-3.5 text-emerald-600" />
                      <span className="text-emerald-600">Copied</span>
                    </>
                  ) : (
                    <>
                      <Copy className="w-3.5 h-3.5" />
                      <span>Copy</span>
                    </>
                  )}
                </button>
              </div>
              <p className="text-lg font-bold text-slate-900 leading-snug">
                {result.headline}
              </p>
            </div>

            {/* 2. Supporting Copy Card */}
            <div className="bg-white border border-slate-200/90 rounded-xl p-5 shadow-sm space-y-2 relative group hover:border-blue-200 transition-colors">
              <div className="flex items-center justify-between text-xs font-semibold text-slate-500 uppercase tracking-wide">
                <span className="flex items-center gap-1.5">
                  <Sparkles className="w-3.5 h-3.5 text-purple-600" />
                  Supporting Copy (≤ 20 Words)
                </span>
                <button
                  type="button"
                  onClick={() => copyToClipboard(result.supporting_text, setCopiedSupporting)}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-500 hover:text-blue-600 transition-colors"
                >
                  {copiedSupporting ? (
                    <>
                      <Check className="w-3.5 h-3.5 text-emerald-600" />
                      <span className="text-emerald-600">Copied</span>
                    </>
                  ) : (
                    <>
                      <Copy className="w-3.5 h-3.5" />
                      <span>Copy</span>
                    </>
                  )}
                </button>
              </div>
              <p className="text-sm text-slate-700 leading-relaxed">
                {result.supporting_text}
              </p>
            </div>

            {/* 3. Call To Action (CTA) Card */}
            <div className="bg-white border border-slate-200/90 rounded-xl p-5 shadow-sm space-y-3 relative group hover:border-blue-200 transition-colors">
              <div className="flex items-center justify-between text-xs font-semibold text-slate-500 uppercase tracking-wide">
                <span className="flex items-center gap-1.5">
                  <MousePointerClick className="w-3.5 h-3.5 text-amber-600" />
                  Call-To-Action (≤ 4 Words)
                </span>
                <button
                  type="button"
                  onClick={() => copyToClipboard(result.cta, setCopiedCta)}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-500 hover:text-blue-600 transition-colors"
                >
                  {copiedCta ? (
                    <>
                      <Check className="w-3.5 h-3.5 text-emerald-600" />
                      <span className="text-emerald-600">Copied</span>
                    </>
                  ) : (
                    <>
                      <Copy className="w-3.5 h-3.5" />
                      <span>Copy</span>
                    </>
                  )}
                </button>
              </div>
              <div>
                <span className="inline-block px-4 py-2 rounded-lg bg-blue-600 text-white font-bold text-xs uppercase tracking-wider shadow-sm">
                  {result.cta}
                </span>
              </div>
            </div>

            {/* 4. Visual Art Direction Card */}
            {result.visual_direction && (
              <div className="bg-slate-50 border border-slate-200/80 rounded-xl p-5 space-y-2">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-600 uppercase tracking-wide">
                  <Palette className="w-3.5 h-3.5 text-slate-500" />
                  <span>Visual Art Direction</span>
                </div>
                <p className="text-xs text-slate-600 leading-relaxed">
                  {result.visual_direction}
                </p>
              </div>
            )}
          </div>

          {/* Action Row */}
          <div className="pt-2 flex flex-col sm:flex-row items-center gap-3">
            <Button
              variant="primary"
              size="lg"
              className="w-full sm:w-auto flex-1"
              onClick={handleDownload}
              leftIcon={<Download className="w-4 h-4" />}
            >
              Download Finished PNG
            </Button>
            <Button
              variant="outline"
              size="lg"
              className="w-full sm:w-auto"
              onClick={onNewAd}
            >
              Create New Ad
            </Button>
          </div>
        </div>
      </div>

      {/* Expanded Image Modal */}
      {isModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4 sm:p-8 animate-in fade-in duration-200">
          <div className="relative max-w-4xl w-full bg-slate-900 rounded-2xl overflow-hidden shadow-2xl border border-slate-700">
            <div className="flex items-center justify-between p-4 border-b border-slate-800 text-white">
              <span className="text-sm font-semibold">{productName} — Advertisement Canvas</span>
              <button
                type="button"
                onClick={() => setIsModalOpen(false)}
                className="p-1 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="p-4 flex items-center justify-center max-h-[80vh] overflow-auto">
              <img
                src={displayImageSrc}
                alt={`${productName} full advertisement`}
                className="max-h-[75vh] w-auto object-contain rounded-lg shadow-lg"
              />
            </div>
            <div className="p-4 bg-slate-950/80 border-t border-slate-800 flex justify-end gap-3">
              <Button variant="outline" size="sm" onClick={() => setIsModalOpen(false)}>
                Close
              </Button>
              <Button variant="primary" size="sm" onClick={handleDownload} leftIcon={<Download className="w-4 h-4" />}>
                Download PNG
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
