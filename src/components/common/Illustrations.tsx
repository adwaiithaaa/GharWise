import React from 'react';
import { HouseholdMember } from '../../types';

export const GharWiseLogo: React.FC<{ compact?: boolean }> = ({ compact = false }) => (
  <div className="flex items-center gap-2.5 select-none">
    <div className="relative flex h-9 w-9 items-center justify-center rounded-xl bg-forest-600/10">
      <svg width="28" height="28" viewBox="0 0 32 32" fill="none" aria-hidden="true">
        <path
          d="M4 15L16 5L28 15"
          stroke="#236B45"
          strokeWidth="2.8"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path
          d="M8 14V25.5C8 26.3284 8.67157 27 9.5 27H22.5C23.3284 27 24 26.3284 24 25.5V14"
          stroke="#236B45"
          strokeWidth="2.3"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path
          d="M16 21.8C16 21.8 12.2 19.3 12.2 16.9C12.2 15.6 13.2 14.7 14.4 14.7C15.1 14.7 15.7 15.1 16 15.6C16.3 15.1 16.9 14.7 17.6 14.7C18.8 14.7 19.8 15.6 19.8 16.9C19.8 19.3 16 21.8 16 21.8Z"
          fill="#D97B48"
        />
      </svg>
    </div>
    {!compact && (
      <div className="leading-tight">
        <span className="block text-xl font-bold tracking-tight text-forest-800">
          Ghar<span className="text-forest-600">Wise</span>
        </span>
      </div>
    )}
  </div>
);

export const WarmHomeBannerIllustration: React.FC = () => (
  <svg
    viewBox="0 0 220 110"
    className="h-24 w-48 shrink-0 opacity-90 hidden sm:block"
    fill="none"
    aria-hidden="true"
  >
    {/* Soft sun */}
    <circle cx="155" cy="30" r="18" fill="#FCF3D2" />
    {/* Rolling sage hills */}
    <path d="M10 98C45 72 92 75 130 92C160 76 192 78 214 96V106H10V98Z" fill="#D8EBE0" />
    <path d="M40 102C80 82 145 84 205 104H40Z" fill="#B5D9C3" opacity="0.6" />
    {/* House body */}
    <rect x="118" y="54" width="54" height="38" rx="4" fill="#FAF7EF" stroke="#C5B99E" strokeWidth="1.5" />
    {/* Roof */}
    <path d="M111 57L145 31L179 57H111Z" fill="#D97B48" />
    <path d="M118 57L145 36L172 57" stroke="#FAF7EF" strokeWidth="1.5" opacity="0.4" />
    {/* Door & windows */}
    <rect x="140" y="69" width="11" height="23" rx="2" fill="#236B45" />
    <rect x="125" y="64" width="9" height="9" rx="1.5" fill="#FCF3D2" stroke="#C5B99E" />
    <rect x="157" y="64" width="9" height="9" rx="1.5" fill="#FCF3D2" stroke="#C5B99E" />
    {/* Foliage */}
    <circle cx="98" cy="78" r="11" fill="#53A376" opacity="0.8" />
    <circle cx="107" cy="83" r="8" fill="#236B45" opacity="0.85" />
    <circle cx="184" cy="82" r="9" fill="#85C09D" />
  </svg>
);

export const SidebarHomeIllustration: React.FC = () => (
  <svg viewBox="0 0 180 76" className="w-full h-16" fill="none" aria-hidden="true">
    <path d="M0 70C40 48 110 50 180 68V76H0V70Z" fill="#E6F0E8" />
    <circle cx="32" cy="40" r="12" fill="#B5D9C3" opacity="0.8" />
    <circle cx="48" cy="45" r="9" fill="#85C09D" opacity="0.8" />
    <rect x="78" y="34" width="44" height="30" rx="3" fill="#FAF7EF" stroke="#D1C7B3" strokeWidth="1.2" />
    <path d="M72 37L100 17L128 37H72Z" fill="#236B45" />
    <rect x="95" y="47" width="9" height="17" rx="1.5" fill="#D97B48" />
    <circle cx="145" cy="24" r="9" fill="#FCF3D2" />
  </svg>
);

export const MemberAvatar: React.FC<{
  member?: Partial<HouseholdMember>;
  size?: 'sm' | 'md' | 'lg';
}> = ({ member, size = 'md' }) => {
  const sizeClass =
    size === 'sm' ? 'h-7 w-7 text-xs' : size === 'lg' ? 'h-11 w-11 text-base' : 'h-9 w-9 text-sm';
  const initials = (member?.name || '?')
    .split(' ')
    .map((p) => p[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();

  return (
    <div
      className={`${sizeClass} shrink-0 rounded-full flex items-center justify-center font-bold border border-black/5 shadow-sm`}
      style={{
        backgroundColor: member?.avatarBg || '#E6F2EA',
        color: member?.color || '#236B45',
      }}
      title={member?.displayName || member?.name}
    >
      {initials}
    </div>
  );
};
