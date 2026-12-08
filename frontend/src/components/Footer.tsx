import React from 'react';
import { ShieldCheck, Cpu, Database, Palette } from 'lucide-react';

export const Footer: React.FC = () => {
  return (
    <footer className="w-full border-t border-slate-200 bg-white py-8 mt-auto">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex flex-col md:flex-row items-center justify-between gap-4 text-xs text-slate-500">
          <div>
            <p className="font-medium text-slate-700">
              BILDX AI — AI-Powered Product Advertisement Generator
            </p>
            <p className="mt-0.5">
              Production-grade async workflow with authentic hero product asset preservation.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-4 text-slate-600">
            <span className="flex items-center gap-1">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
              <span>SSRF-Safe</span>
            </span>
            <span className="flex items-center gap-1">
              <Database className="w-3.5 h-3.5 text-blue-600" />
              <span>SQLite WAL</span>
            </span>
            <span className="flex items-center gap-1">
              <Palette className="w-3.5 h-3.5 text-purple-600" />
              <span>Deterministic Pillow</span>
            </span>
            <span className="flex items-center gap-1">
              <Cpu className="w-3.5 h-3.5 text-amber-600" />
              <span>Async Workers</span>
            </span>
          </div>
        </div>

        <div className="mt-6 pt-4 border-t border-slate-100 flex flex-col sm:flex-row items-center justify-between text-[11px] text-slate-400">
          <p>© 2026 BILDX AI Engineering Assignment. Built for high reliability and precision.</p>
          <p className="mt-1 sm:mt-0">REST API v1 • Grounded Creative Engine • Zero Fabrication</p>
        </div>
      </div>
    </footer>
  );
};
