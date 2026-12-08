import React from 'react';
import { cn } from '@/lib/utils';
import { GenerationStatus } from '@/types/api';
import { Clock, Loader2, CheckCircle2, XCircle, RotateCcw } from 'lucide-react';

export interface BadgeProps {
  status: GenerationStatus;
  className?: string;
  showIcon?: boolean;
}

export const Badge: React.FC<BadgeProps> = ({ status, className, showIcon = true }) => {
  const configs: Record<
    GenerationStatus,
    { label: string; bg: string; text: string; border: string; icon: React.ReactNode }
  > = {
    pending: {
      label: 'Pending',
      bg: 'bg-amber-50',
      text: 'text-amber-700',
      border: 'border-amber-200',
      icon: <Clock className="w-3 h-3 text-amber-500" />,
    },
    processing: {
      label: 'Processing',
      bg: 'bg-blue-50',
      text: 'text-blue-700',
      border: 'border-blue-200',
      icon: <Loader2 className="w-3 h-3 text-blue-500 animate-spin" />,
    },
    retrying: {
      label: 'Retrying',
      bg: 'bg-purple-50',
      text: 'text-purple-700',
      border: 'border-purple-200',
      icon: <RotateCcw className="w-3 h-3 text-purple-500 animate-spin" />,
    },
    completed: {
      label: 'Completed',
      bg: 'bg-emerald-50',
      text: 'text-emerald-700',
      border: 'border-emerald-200',
      icon: <CheckCircle2 className="w-3 h-3 text-emerald-500" />,
    },
    failed: {
      label: 'Failed',
      bg: 'bg-red-50',
      text: 'text-red-700',
      border: 'border-red-200',
      icon: <XCircle className="w-3 h-3 text-red-500" />,
    },
  };

  const config = configs[status] || configs.pending;

  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium border uppercase tracking-wider',
        config.bg,
        config.text,
        config.border,
        className
      )}
    >
      {showIcon && config.icon}
      <span>{config.label}</span>
    </span>
  );
};
