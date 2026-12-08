import React, { useEffect, useState } from 'react';
import { Layers } from 'lucide-react';

export const Header: React.FC = () => {
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);

  useEffect(() => {
    let isMounted = true;
    const checkHealth = async () => {
      try {
        const res = await fetch('/healthz');
        if (res.ok) {
          const data = await res.json();
          if (isMounted) setBackendOnline(data.status === 'ok');
        } else {
          if (isMounted) setBackendOnline(false);
        }
      } catch {
        if (isMounted) setBackendOnline(false);
      }
    };

    checkHealth();
    const interval = setInterval(checkHealth, 15000);
    return () => {
      isMounted = false;
      clearInterval(interval);
    };
  }, []);

  return (
    <header className="sticky top-0 z-40 w-full border-b border-slate-200/80 bg-white/90 backdrop-blur-md">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
        {/* Brand */}
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-slate-900 text-white flex items-center justify-center shadow-sm">
            <Layers className="w-5 h-5 text-blue-400" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-bold text-lg text-slate-900 tracking-tight">
                BILDX<span className="text-blue-600">.AI</span>
              </span>
              <span className="text-[10px] font-semibold uppercase px-1.5 py-0.5 rounded bg-blue-50 text-blue-700 border border-blue-200 tracking-wider">
                Studio
              </span>
            </div>
            <p className="text-xs text-slate-500 font-medium hidden sm:block">
              Intelligent Product Advertisement Generator
            </p>
          </div>
        </div>

        {/* Live Backend Status */}
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2 px-3 py-1.5 rounded-full border border-slate-200 bg-slate-50 text-xs font-medium text-slate-600">
            <span
              className={`w-2 h-2 rounded-full ${
                backendOnline === true
                  ? 'bg-emerald-500 ring-2 ring-emerald-200'
                  : backendOnline === false
                  ? 'bg-red-500 ring-2 ring-red-200'
                  : 'bg-amber-400 animate-pulse'
              }`}
            />
            <span className="hidden sm:inline">Backend API:</span>
            <span>
              {backendOnline === true
                ? 'Online (v1)'
                : backendOnline === false
                ? 'Offline'
                : 'Connecting...'}
            </span>
          </div>
        </div>
      </div>
    </header>
  );
};
