import React from 'react';
import { cn } from '@/lib/utils';
import { AlertCircle } from 'lucide-react';

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  helperText?: string;
  error?: string;
  showCharCount?: boolean;
  maxLength?: number;
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  (
    {
      className,
      label,
      helperText,
      error,
      id,
      value,
      required,
      showCharCount,
      maxLength,
      ...props
    },
    ref
  ) => {
    const inputId = id || (label ? label.toLowerCase().replace(/\s+/g, '-') : undefined);
    const currentLength = typeof value === 'string' ? value.length : 0;

    return (
      <div className="w-full space-y-1.5">
        <div className="flex justify-between items-baseline">
          {label && (
            <label
              htmlFor={inputId}
              className="block text-xs font-semibold text-slate-700 tracking-wide uppercase"
            >
              {label} {required && <span className="text-red-500">*</span>}
            </label>
          )}
          {showCharCount && maxLength && (
            <span
              className={cn(
                'text-xs text-slate-400 tabular-nums',
                currentLength >= maxLength && 'text-amber-600 font-medium'
              )}
            >
              {currentLength}/{maxLength}
            </span>
          )}
        </div>

        <div className="relative">
          <input
            ref={ref}
            id={inputId}
            value={value}
            maxLength={maxLength}
            required={required}
            className={cn(
              'w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-sm transition placeholder:text-slate-400 focus:border-blue-600 focus:outline-none focus:ring-1 focus:ring-blue-600 disabled:bg-slate-50 disabled:text-slate-500',
              error && 'border-red-400 focus:border-red-600 focus:ring-red-600 bg-red-50/20',
              className
            )}
            {...props}
          />
        </div>

        {error ? (
          <p className="flex items-center gap-1 text-xs text-red-600 font-medium mt-1">
            <AlertCircle className="w-3.5 h-3.5 flex-shrink-0" />
            <span>{error}</span>
          </p>
        ) : helperText ? (
          <p className="text-xs text-slate-500 mt-1">{helperText}</p>
        ) : null}
      </div>
    );
  }
);

Input.displayName = 'Input';
