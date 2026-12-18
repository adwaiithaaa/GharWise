import React from 'react';
import { CheckCircle2, Info, AlertTriangle, X } from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';

export const ToastContainer: React.FC = () => {
  const { toasts, dismissToast } = useGharWise();
  if (toasts.length === 0) return null;

  return (
    <div className="fixed bottom-5 right-5 z-50 flex flex-col gap-2 max-w-sm">
      {toasts.map((t) => (
        <div
          key={t.id}
          className="flex items-center gap-3 px-4 py-3 rounded-xl bg-[#1E2B24] text-[#FAF7EF] shadow-lg border border-white/10 text-sm"
        >
          {t.tone === 'success' && <CheckCircle2 className="h-4 w-4 text-[#85C09D] shrink-0" />}
          {t.tone === 'info' && <Info className="h-4 w-4 text-[#8EC2EA] shrink-0" />}
          {t.tone === 'warning' && <AlertTriangle className="h-4 w-4 text-[#F3C669] shrink-0" />}
          <span className="flex-1 leading-snug">{t.title}</span>
          <button
            onClick={() => dismissToast(t.id)}
            className="text-white/60 hover:text-white"
            aria-label="Dismiss notification"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ))}
    </div>
  );
};
