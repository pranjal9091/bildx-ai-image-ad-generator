import React, { useState } from 'react';
import { ProductInput } from '@/types/api';
import { Input } from '@/components/Input';
import { Textarea } from '@/components/Textarea';
import { Button } from '@/components/Button';
import { useImagePreview } from '@/hooks/useImagePreview';
import {
  Sparkles,
  Plus,
  X,
  ImageIcon,
  AlertCircle,
  CheckCircle2,
  Bookmark,
  Loader2,
} from 'lucide-react';

export interface GenerationFormProps {
  onSubmit: (input: ProductInput) => Promise<void>;
  isSubmitting: boolean;
  initialValues?: ProductInput | null;
}

const TONE_PRESETS = [
  'Professional & Inspiring',
  'Energetic & Bold',
  'Minimalist & Clean',
  'Playful & Vibrant',
  'Luxury & Sophisticated',
  'Warm & Friendly',
  'Custom',
];

const SAMPLE_PRESETS: { label: string; data: ProductInput }[] = [
  {
    label: 'AeroBottle Titanium',
    data: {
      product_name: 'AeroBottle Titan 750',
      product_image_url:
        'https://images.unsplash.com/photo-1602143407151-7111542de6e8?w=800&auto=format&fit=crop&q=80',
      product_description:
        'Ultralight vacuum-insulated titanium hydration flask engineered for alpine mountaineers and endurance cyclists.',
      target_audience: 'Endurance cyclists, gravel riders, and alpine backpackers',
      key_benefits: [
        '140-gram aerospace-grade titanium construction',
        'Double-wall vacuum insulation keeps liquids cold for 24h',
        '100% leakproof magnetic lock cap',
      ],
      desired_tone: 'Minimalist & Clean',
    },
  },
  {
    label: 'Lumina Soy Candle',
    data: {
      product_name: 'Lumina Studio Soy Candle',
      product_image_url:
        'https://images.unsplash.com/photo-1603006905003-be475563bc59?w=800&auto=format&fit=crop&q=80',
      product_description:
        'Hand-poured pure soy wax candle infused with wild amber and botanical cedarwood essential oils.',
      target_audience: 'Home decor enthusiasts, mindfulness practitioners, and interior designers',
      key_benefits: [
        '100% organic natural soy wax blend',
        'Lead-free natural cotton braided wick',
        '50-hour clean and soot-free burn time',
      ],
      desired_tone: 'Warm & Friendly',
    },
  },
];

export const GenerationForm: React.FC<GenerationFormProps> = ({
  onSubmit,
  isSubmitting,
  initialValues,
}) => {
  const [productName, setProductName] = useState(initialValues?.product_name || '');
  const [imageUrl, setImageUrl] = useState(initialValues?.product_image_url || '');
  const [description, setDescription] = useState(initialValues?.product_description || '');
  const [targetAudience, setTargetAudience] = useState(initialValues?.target_audience || '');
  const [keyBenefits, setKeyBenefits] = useState<string[]>(
    initialValues?.key_benefits || ['']
  );
  const [selectedTone, setSelectedTone] = useState<string>(
    initialValues?.desired_tone && TONE_PRESETS.includes(initialValues.desired_tone)
      ? initialValues.desired_tone
      : 'Professional & Inspiring'
  );
  const [customTone, setCustomTone] = useState<string>(
    initialValues?.desired_tone && !TONE_PRESETS.includes(initialValues.desired_tone)
      ? initialValues.desired_tone
      : ''
  );
  const [validationError, setValidationError] = useState<string | null>(null);

  const preview = useImagePreview(imageUrl);

  // Key Benefits handlers
  const handleAddBenefit = () => {
    if (keyBenefits.length < 10) {
      setKeyBenefits([...keyBenefits, '']);
    }
  };

  const handleRemoveBenefit = (index: number) => {
    if (keyBenefits.length > 1) {
      setKeyBenefits(keyBenefits.filter((_, i) => i !== index));
    } else {
      setKeyBenefits(['']);
    }
  };

  const handleBenefitChange = (index: number, value: string) => {
    const updated = [...keyBenefits];
    updated[index] = value;
    setKeyBenefits(updated);
  };

  const handleLoadSample = (sample: ProductInput) => {
    setProductName(sample.product_name);
    setImageUrl(sample.product_image_url);
    setDescription(sample.product_description);
    setTargetAudience(sample.target_audience);
    setKeyBenefits([...sample.key_benefits]);
    if (TONE_PRESETS.includes(sample.desired_tone)) {
      setSelectedTone(sample.desired_tone);
      setCustomTone('');
    } else {
      setSelectedTone('Custom');
      setCustomTone(sample.desired_tone);
    }
    setValidationError(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setValidationError(null);

    // Client-side validations matching backend schemas
    if (!imageUrl.trim()) {
      setValidationError('Product image URL is required.');
      return;
    }
    if (!productName.trim()) {
      setValidationError('Product name is required.');
      return;
    }
    if (description.trim().length < 10) {
      setValidationError('Product description must be at least 10 characters.');
      return;
    }
    if (targetAudience.trim().length < 2) {
      setValidationError('Target audience must be at least 2 characters.');
      return;
    }

    const filteredBenefits = keyBenefits
      .map((b) => b.trim())
      .filter((b) => b.length > 0);

    if (filteredBenefits.length === 0) {
      setValidationError('Please provide at least one verified product benefit.');
      return;
    }

    const effectiveTone =
      selectedTone === 'Custom' ? customTone.trim() : selectedTone.trim();

    if (!effectiveTone || effectiveTone.length < 2) {
      setValidationError('Please specify a desired advertising tone (at least 2 characters).');
      return;
    }

    const payload: ProductInput = {
      product_name: productName.trim(),
      product_image_url: imageUrl.trim(),
      product_description: description.trim(),
      target_audience: targetAudience.trim(),
      key_benefits: filteredBenefits,
      desired_tone: effectiveTone,
    };

    try {
      await onSubmit(payload);
    } catch (err: unknown) {
      if (err instanceof Error) {
        setValidationError(err.message);
      } else {
        setValidationError('Failed to submit generation request.');
      }
    }
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-8" noValidate>
      {/* Sample presets bar */}
      <div className="bg-white border border-slate-200/90 rounded-xl p-4 shadow-sm flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-xs font-medium text-slate-600">
          <Bookmark className="w-4 h-4 text-blue-600" />
          <span>Quick Evaluation Presets:</span>
        </div>
        <div className="flex flex-wrap gap-2">
          {SAMPLE_PRESETS.map((preset) => (
            <button
              key={preset.label}
              type="button"
              onClick={() => handleLoadSample(preset.data)}
              className="text-xs font-medium px-3 py-1.5 rounded-lg border border-slate-200 bg-slate-50 text-slate-700 hover:bg-blue-50 hover:text-blue-700 hover:border-blue-200 transition-colors shadow-2xs"
            >
              {preset.label}
            </button>
          ))}
        </div>
      </div>

      {/* Main Grid: Form Inputs (Left) and Live Preview (Right) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
        {/* Left Column: Form Fields */}
        <div className="lg:col-span-7 space-y-6 bg-white border border-slate-200/90 rounded-2xl p-6 sm:p-8 shadow-sm">
          <div>
            <h2 className="text-lg font-bold text-slate-900 tracking-tight">
              Product Specifications
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Input authentic product facts to anchor AI copy and layout composition.
            </p>
          </div>

          {/* Product Image URL */}
          <div className="space-y-1.5">
            <Input
              label="Product Image URL"
              placeholder="https://example.com/images/product.png"
              value={imageUrl}
              onChange={(e) => setImageUrl(e.target.value)}
              helperText="Must be a public, direct HTTP/HTTPS image URL (PNG, JPEG, WebP)."
              error={
                preview.status === 'error'
                  ? preview.error || 'Invalid image URL'
                  : undefined
              }
              required
            />
          </div>

          {/* Product Name */}
          <Input
            label="Product Name"
            placeholder="e.g. AeroGlide Carbon Running Shoe"
            value={productName}
            onChange={(e) => setProductName(e.target.value)}
            maxLength={120}
            showCharCount
            required
          />

          {/* Product Description */}
          <Textarea
            label="Product Description"
            placeholder="Describe the product, its purpose, materials, and engineering..."
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            maxLength={2000}
            rows={3}
            showCharCount
            helperText="Provide factual overview. BILDX AI will never invent claims outside this text."
            required
          />

          {/* Target Audience */}
          <Input
            label="Target Audience"
            placeholder="e.g. Marathon runners and endurance athletes"
            value={targetAudience}
            onChange={(e) => setTargetAudience(e.target.value)}
            maxLength={200}
            showCharCount
            required
          />

          {/* Key Benefits (Multi-item list) */}
          <div className="space-y-2">
            <div className="flex justify-between items-center">
              <label className="block text-xs font-semibold text-slate-700 tracking-wide uppercase">
                Key Verified Benefits <span className="text-red-500">*</span>
              </label>
              <button
                type="button"
                onClick={handleAddBenefit}
                disabled={keyBenefits.length >= 10}
                className="inline-flex items-center gap-1 text-xs font-semibold text-blue-600 hover:text-blue-700 disabled:opacity-40"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>Add Benefit</span>
              </button>
            </div>
            <p className="text-xs text-slate-500">
              List verified facts (max 10). The grounding engine strictly enforces these.
            </p>

            <div className="space-y-2.5 pt-1">
              {keyBenefits.map((benefit, index) => (
                <div key={index} className="flex items-center gap-2">
                  <span className="text-xs font-semibold text-slate-400 w-4 text-right">
                    {index + 1}.
                  </span>
                  <input
                    type="text"
                    value={benefit}
                    onChange={(e) => handleBenefitChange(index, e.target.value)}
                    placeholder={`Benefit #${index + 1} (e.g. 140g lightweight titanium chassis)`}
                    className="flex-1 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm text-slate-900 shadow-sm focus:border-blue-600 focus:outline-none focus:ring-1 focus:ring-blue-600"
                  />
                  <button
                    type="button"
                    onClick={() => handleRemoveBenefit(index)}
                    className="p-2 text-slate-400 hover:text-red-500 hover:bg-red-50 rounded-lg transition-colors"
                    aria-label={`Remove benefit ${index + 1}`}
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>
              ))}
            </div>
          </div>

          {/* Desired Tone */}
          <div className="space-y-2 pt-2">
            <label className="block text-xs font-semibold text-slate-700 tracking-wide uppercase">
              Desired Advertising Tone <span className="text-red-500">*</span>
            </label>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
              {TONE_PRESETS.map((tone) => (
                <button
                  key={tone}
                  type="button"
                  onClick={() => setSelectedTone(tone)}
                  className={`px-3 py-2 text-xs font-medium rounded-lg border text-left transition-all ${
                    selectedTone === tone
                      ? 'border-blue-600 bg-blue-50 text-blue-800 shadow-2xs font-semibold'
                      : 'border-slate-200 bg-white text-slate-700 hover:border-slate-300 hover:bg-slate-50'
                  }`}
                >
                  {tone}
                </button>
              ))}
            </div>

            {selectedTone === 'Custom' && (
              <div className="pt-2">
                <Input
                  placeholder="Enter custom advertising tone (e.g. Technical, Bold, Cinematic)"
                  value={customTone}
                  onChange={(e) => setCustomTone(e.target.value)}
                  maxLength={60}
                  required
                />
              </div>
            )}
          </div>

          {/* Inline Validation Alert */}
          {validationError && (
            <div className="p-4 rounded-xl border border-red-200 bg-red-50/80 text-red-700 text-sm flex items-start gap-3">
              <AlertCircle className="w-5 h-5 flex-shrink-0 text-red-500 mt-0.5" />
              <div className="flex-1">
                <p className="font-semibold text-red-800">Please review your input</p>
                <p className="text-xs text-red-600 mt-0.5">{validationError}</p>
              </div>
            </div>
          )}

          {/* Submit Action */}
          <div className="pt-4 border-t border-slate-100 flex items-center justify-between">
            <p className="text-xs text-slate-400">
              Protected by atomic idempotency & lease-based worker scheduling.
            </p>
            <Button
              type="submit"
              size="lg"
              isLoading={isSubmitting}
              leftIcon={<Sparkles className="w-4 h-4 text-blue-200" />}
            >
              {isSubmitting ? 'Submitting Job...' : 'Generate Advertisement'}
            </Button>
          </div>
        </div>

        {/* Right Column: Live Image Preview & Guidelines */}
        <div className="lg:col-span-5 space-y-6">
          {/* Live Preview Card */}
          <div className="bg-white border border-slate-200/90 rounded-2xl p-6 shadow-sm">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-xs font-semibold text-slate-700 tracking-wide uppercase">
                Product Image Preview
              </h3>
              {preview.status === 'success' && (
                <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-600 bg-emerald-50 px-2 py-0.5 rounded-md border border-emerald-200">
                  <CheckCircle2 className="w-3 h-3" />
                  Loaded ({preview.dimensions?.width}×{preview.dimensions?.height})
                </span>
              )}
            </div>

            <div className="aspect-square w-full rounded-xl bg-slate-100/80 border border-dashed border-slate-300 flex items-center justify-center overflow-hidden relative group">
              {preview.status === 'loading' && (
                <div className="flex flex-col items-center gap-2 text-slate-500 text-xs">
                  <Loader2 className="w-6 h-6 animate-spin text-blue-600" />
                  <span>Probing image stream...</span>
                </div>
              )}

              {preview.status === 'success' && preview.url && (
                <img
                  src={preview.url}
                  alt={productName || 'Product Preview'}
                  className="w-full h-full object-contain p-4 transition-transform duration-300 group-hover:scale-105"
                />
              )}

              {preview.status === 'error' && (
                <div className="p-6 text-center text-xs text-slate-500 space-y-2">
                  <AlertCircle className="w-8 h-8 text-amber-500 mx-auto" />
                  <p className="font-medium text-slate-700">Preview Unavailable</p>
                  <p className="text-[11px] text-slate-400 max-w-xs">{preview.error}</p>
                </div>
              )}

              {preview.status === 'idle' && (
                <div className="p-6 text-center text-xs text-slate-400 space-y-2">
                  <ImageIcon className="w-10 h-10 text-slate-300 mx-auto" />
                  <p className="font-medium text-slate-600">No Image Specified</p>
                  <p className="text-[11px]">
                    Enter a public image URL to inspect dimensions and aspect ratio.
                  </p>
                </div>
              )}
            </div>

            <p className="text-[11px] text-slate-400 mt-3 leading-relaxed">
              Note: The frontend preview is for visual verification. The backend validates and downloads the asset using anti-SSRF protections.
            </p>
          </div>

          {/* Architectural Notes Card */}
          <div className="bg-slate-50 border border-slate-200 rounded-2xl p-6 text-xs text-slate-600 space-y-3">
            <h4 className="font-bold text-slate-900 tracking-tight flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-blue-600" />
              <span>Grounded AI Guarantee</span>
            </h4>
            <p className="text-slate-600 leading-relaxed">
              BILDX AI enforces mathematical aspect-ratio preservation. Your original hero product pixels are composited with sub-millimeter precision—never hallucinated by diffusion.
            </p>
            <ul className="space-y-1.5 text-[11px] text-slate-500 list-disc list-inside">
              <li>Max 8-word high-impact headline</li>
              <li>Max 20-word verified supporting copy</li>
              <li>Max 4-word action-oriented CTA</li>
              <li>Clean, contrast-optimized typography overlay</li>
            </ul>
          </div>
        </div>
      </div>
    </form>
  );
};
