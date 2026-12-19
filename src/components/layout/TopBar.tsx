import React, { useState } from 'react';
import {
  Bell,
  ChevronDown,
  Home,
  LogOut,
  Menu,
  PlusCircle,
  ShieldCheck,
  UserCheck,
  Sparkles,
} from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { MemberAvatar } from '../common/Illustrations';
import { StatusBadge } from '../common/StatusBadge';

interface TopBarProps {
  onOpenMobileMenu: () => void;
  onOpenNotifications: () => void;
  onOpenCreateHousehold: () => void;
}

export const TopBar: React.FC<TopBarProps> = ({
  onOpenMobileMenu,
  onOpenNotifications,
  onOpenCreateHousehold,
}) => {
  const {
    currentHousehold,
    households,
    switchHousehold,
    currentUser,
    authUser,
    isApiMode,
    members,
    switchMember,
    unreadCount,
    backendMode,
    signOut,
    setActiveNav,
  } = useGharWise();

  const [hhDropdownOpen, setHhDropdownOpen] = useState(false);
  const [userDropdownOpen, setUserDropdownOpen] = useState(false);

  const displayName = authUser?.name || currentUser?.name || 'Member';
  const displayEmail = authUser?.email || currentUser?.email || '';

  return (
    <header className="sticky top-0 z-30 bg-[#FAF7EF]/95 backdrop-blur-md border-b border-[#EAE3D2] px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-3">
      <div className="flex items-center gap-3">
        <button
          onClick={onOpenMobileMenu}
          className="lg:hidden p-2 rounded-xl border border-[#E5DEC9] bg-white text-[#2F3E35] hover:bg-[#F3EDE0]"
          aria-label="Open navigation menu"
        >
          <Menu className="h-5 w-5" />
        </button>

        {/* Household Switcher */}
        <div className="relative">
          <button
            onClick={() => {
              setHhDropdownOpen((v) => !v);
              setUserDropdownOpen(false);
            }}
            className="flex items-center gap-2.5 px-3.5 py-2 rounded-xl bg-white border border-[#E5DEC9] shadow-sm hover:border-[#236B45]/40 transition-colors"
          >
            <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-[#E6F2EA] text-[#236B45]">
              <Home className="h-3.5 w-3.5" />
            </span>
            <span className="text-sm font-semibold text-[#1E2B24] truncate max-w-[140px] sm:max-w-none">
              {currentHousehold.name}
            </span>
            <ChevronDown className="h-4 w-4 text-[#6A7970]" />
          </button>

          {hhDropdownOpen && (
            <div className="absolute left-0 mt-2 w-64 rounded-2xl bg-white border border-[#E5DEC9] shadow-xl py-2 z-40">
              <div className="px-3.5 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#6A7970]">
                Switch Household (Isolated)
              </div>
              {households.map((hh) => (
                <button
                  key={hh.id}
                  onClick={() => {
                    switchHousehold(hh.id);
                    setHhDropdownOpen(false);
                  }}
                  className={`w-full px-3.5 py-2 text-left text-sm flex items-center justify-between hover:bg-[#FAF7EF] ${
                    hh.id === currentHousehold.id ? 'bg-[#E6F2EA]/60 font-semibold text-[#236B45]' : 'text-[#2B3931]'
                  }`}
                >
                  <span>{hh.name}</span>
                  <span className="text-[11px] text-[#6A7970] font-mono">{hh.inviteCode}</span>
                </button>
              ))}
              <div className="border-t border-[#EFE9D8] mt-1.5 pt-1.5 px-2">
                <button
                  onClick={() => {
                    setHhDropdownOpen(false);
                    onOpenCreateHousehold();
                  }}
                  className="w-full flex items-center gap-2 px-2.5 py-2 rounded-xl text-xs font-semibold text-[#236B45] hover:bg-[#E6F2EA]"
                >
                  <PlusCircle className="h-4 w-4" />
                  Create or Join Another Household
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Clear Mode Indicator */}
        <div className="hidden md:flex items-center">
          <StatusBadge
            dot
            tone={backendMode === 'aws-connected' ? 'green' : 'amber'}
            label={
              backendMode === 'aws-connected'
                ? 'AWS Connected'
                : backendMode === 'python-api-demo'
                ? 'Local Python API (Demo Data)'
                : 'Demo Mode (Local Store)'
            }
          />
        </div>
      </div>

      {/* Right controls */}
      <div className="flex items-center gap-2.5">
        <button
          onClick={() => setActiveNav('assistant')}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537] shadow-sm transition-colors"
        >
          <Sparkles className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">AI Coordinator</span>
          <span className="sm:hidden">Coordinator</span>
        </button>

        {/* Notifications */}
        <button
          onClick={onOpenNotifications}
          className="relative p-2.5 rounded-xl bg-white border border-[#E5DEC9] text-[#435249] hover:bg-[#F3EDE0] transition-colors"
          aria-label="Open notification center"
        >
          <Bell className="h-4 w-4" />
          {unreadCount > 0 && (
            <span className="absolute -top-1 -right-1 flex h-4 w-4 items-center justify-center rounded-full bg-[#D97B48] text-[10px] font-bold text-white">
              {unreadCount}
            </span>
          )}
        </button>

        {/* Profile / Cognito Identity & Household Role Switcher */}
        <div className="relative">
          <button
            onClick={() => {
              setUserDropdownOpen((v) => !v);
              setHhDropdownOpen(false);
            }}
            className="flex items-center gap-2 pl-1.5 pr-3 py-1 rounded-full bg-white border border-[#E5DEC9] hover:border-[#236B45]/40 transition-colors"
          >
            <MemberAvatar
              member={{
                name: displayName,
                displayName,
                avatarBg: currentUser?.avatarBg,
                color: currentUser?.color,
              }}
              size="sm"
            />
            <div className="hidden sm:block text-left leading-tight">
              <span className="block text-xs font-bold text-[#1E2B24] max-w-[140px] truncate">
                {displayName}
              </span>
              <span className="block text-[10px] text-[#6A7970] max-w-[160px] truncate">
                {displayEmail || currentUser?.role}
              </span>
            </div>
            <ChevronDown className="h-3.5 w-3.5 text-[#6A7970]" />
          </button>

          {userDropdownOpen && (
            <div className="absolute right-0 mt-2 w-72 rounded-2xl bg-white border border-[#E5DEC9] shadow-xl py-2 z-40">
              <div className="px-4 py-2.5 border-b border-[#EFE9D8]">
                <p className="text-xs font-bold text-[#1E2B24] truncate">{displayName}</p>
                {displayEmail && (
                  <p className="text-[11px] text-[#6A7970] truncate">{displayEmail}</p>
                )}
                <div className="mt-1.5 flex items-center gap-1.5">
                  <ShieldCheck className="h-3.5 w-3.5 text-[#236B45]" />
                  <span className="text-[11px] font-semibold text-[#236B45]">
                    {isApiMode
                      ? `Cognito Signed In • Role: ${currentUser?.role}`
                      : `Cognito Signed In • Demo Role: ${currentUser?.role}`}
                  </span>
                </div>
              </div>

              {!isApiMode && (
                <>
                  <div className="px-4 pt-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-[#6A7970]">
                    Demo Household View As
                  </div>
                  {members.map((m) => (
                    <button
                      key={m.id}
                      onClick={() => {
                        switchMember(m.id);
                        setUserDropdownOpen(false);
                      }}
                      className={`w-full px-4 py-2 text-left text-xs flex items-center justify-between hover:bg-[#FAF7EF] ${
                        m.id === currentUser?.id ? 'bg-[#E6F2EA]/60 font-semibold' : ''
                      }`}
                    >
                      <span className="flex items-center gap-2">
                        <MemberAvatar member={m} size="sm" />
                        <span>
                          <span className="block font-semibold text-[#1E2B24]">{m.displayName}</span>
                          <span className="block text-[10px] text-[#6A7970]">{m.role}</span>
                        </span>
                      </span>
                      {m.id === currentUser?.id && <UserCheck className="h-3.5 w-3.5 text-[#236B45]" />}
                    </button>
                  ))}
                </>
              )}

              <div className="border-t border-[#EFE9D8] mt-1.5 pt-1.5 px-2">
                <button
                  onClick={() => {
                    setUserDropdownOpen(false);
                    signOut();
                  }}
                  className="w-full flex items-center gap-2 px-3 py-2 rounded-xl text-xs font-semibold text-[#B2432F] hover:bg-[#FCEBE7]"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  Sign Out
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
};
