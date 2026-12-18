import React from 'react';

type BadgeTone = 'green' | 'amber' | 'rose' | 'blue' | 'purple' | 'neutral';

const TONE_CLASSES: Record<BadgeTone, string> = {
  green: 'bg-[#E6F2EA] text-[#1D5C3B] border-[#C9E2D1]',
  amber: 'bg-[#FCF3D2] text-[#8F6408] border-[#EFE0A5]',
  rose: 'bg-[#FCEBE7] text-[#B2432F] border-[#F4CBC3]',
  blue: 'bg-[#E3EFF9] text-[#2F6894] border-[#C4DDF2]',
  purple: 'bg-[#EFEAF8] text-[#5D4B8A] border-[#D9CEF0]',
  neutral: 'bg-[#F1ECE0] text-[#56635B] border-[#DFD7C5]',
};

export const StatusBadge: React.FC<{
  label: string;
  tone?: BadgeTone;
  dot?: boolean;
}> = ({ label, tone = 'neutral', dot = false }) => (
  <span
    className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold border ${TONE_CLASSES[tone]}`}
  >
    {dot && <span className="h-1.5 w-1.5 rounded-full bg-current" />}
    {label}
  </span>
);
