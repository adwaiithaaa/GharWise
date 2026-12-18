import React, { useState } from 'react';
import { ArrowRight, KeyRound, PlusCircle, Shield, Users } from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { HouseholdRole } from '../../types';
import { GharWiseLogo, MemberAvatar, WarmHomeBannerIllustration } from '../common/Illustrations';
import { StatusBadge } from '../common/StatusBadge';

export const AuthOnboarding: React.FC = () => {
  const { signInDemo, createHousehold, joinHouseholdByCode, households } = useGharWise();
  const [tab, setTab] = useState<'demo' | 'create' | 'join'>('demo');

  const [householdName, setHouseholdName] = useState('');
  const [founderName, setFounderName] = useState('');
  const [founderEmail, setFounderEmail] = useState('');

  const [inviteCode, setInviteCode] = useState('SHARMA-2026');
  const [joinName, setJoinName] = useState('');
  const [joinEmail, setJoinEmail] = useState('');
  const [joinRole, setJoinRole] = useState<HouseholdRole>('Member');
  const [error, setError] = useState('');

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!householdName.trim() || !founderName.trim()) {
      setError('Please enter both a household name and your name.');
      return;
    }
    setError('');
    createHousehold(householdName, founderName, founderEmail);
  };

  const handleJoin = (e: React.FormEvent) => {
    e.preventDefault();
    if (!inviteCode.trim() || !joinName.trim()) {
      setError('Please provide an invitation code and your name.');
      return;
    }
    const res = joinHouseholdByCode(inviteCode, joinName, joinEmail, joinRole);
    if (!res.ok) {
      setError(res.error || 'Could not join household.');
    }
  };

  return (
    <div className="min-h-screen bg-[#FAF7EF] flex flex-col justify-center py-10 px-4 sm:px-6 lg:px-8">
      <div className="max-w-5xl w-full mx-auto grid lg:grid-cols-12 gap-8 items-center">
        {/* Brand & Value Pitch */}
        <div className="lg:col-span-6 space-y-6">
          <GharWiseLogo />
          <div className="space-y-3">
            <StatusBadge label="Amazon Cognito Ready • Demo Mode Active" tone="amber" dot />
            <h1 className="text-3xl sm:text-4xl font-extrabold text-[#1E2B24] tracking-tight leading-tight">
              An intelligent family coordinator for calmer, happier homes.
            </h1>
            <p className="text-sm sm:text-base text-[#54645B] leading-relaxed">
              Bring together everyone&apos;s schedules, errands, groceries, bills, and festive plans
              inside one private household workspace. Let GharWise spot conflicts and suggest who
              can help — always asking for confirmation first.
            </p>
          </div>

          <div className="rounded-2xl bg-[#E8F3EC] border border-[#CBE2D3] p-5 flex items-center justify-between gap-4">
            <div className="space-y-1.5">
              <p className="text-xs font-bold uppercase tracking-wider text-[#236B45]">
                Isolated Household Workspaces
              </p>
              <p className="text-xs text-[#395344] leading-relaxed">
                Each family has isolated DynamoDB-partitioned records, role-based permissions
                (Admin, Parent, Member, Child), and personal schedule privacy controls.
              </p>
            </div>
            <WarmHomeBannerIllustration />
          </div>
        </div>

        {/* Auth Card */}
        <div className="lg:col-span-6 bg-[#FDFCF9] rounded-3xl border border-[#E5DEC9] shadow-soft p-6 sm:p-8">
          <div className="grid grid-cols-3 gap-1.5 p-1 rounded-2xl bg-[#F3EDE0] mb-6">
            <button
              onClick={() => {
                setTab('demo');
                setError('');
              }}
              className={`py-2 px-3 rounded-xl text-xs font-bold transition-all ${
                tab === 'demo' ? 'bg-white text-[#236B45] shadow-sm' : 'text-[#5D6C63]'
              }`}
            >
              Sign In (Demo)
            </button>
            <button
              onClick={() => {
                setTab('create');
                setError('');
              }}
              className={`py-2 px-3 rounded-xl text-xs font-bold transition-all ${
                tab === 'create' ? 'bg-white text-[#236B45] shadow-sm' : 'text-[#5D6C63]'
              }`}
            >
              Create Home
            </button>
            <button
              onClick={() => {
                setTab('join');
                setError('');
              }}
              className={`py-2 px-3 rounded-xl text-xs font-bold transition-all ${
                tab === 'join' ? 'bg-white text-[#236B45] shadow-sm' : 'text-[#5D6C63]'
              }`}
            >
              Join via Code
            </button>
          </div>

          {error && (
            <div className="mb-4 px-4 py-2.5 rounded-xl bg-[#FCEBE7] border border-[#F4CBC3] text-xs font-semibold text-[#B2432F]">
              {error}
            </div>
          )}

          {tab === 'demo' && (
            <div className="space-y-4">
              <div>
                <h2 className="text-lg font-bold text-[#1E2B24]">Choose a household profile</h2>
                <p className="text-xs text-[#6A7970] mt-0.5">
                  Explore how role permissions and AI coordination adapt for each family member.
                </p>
              </div>

              <div className="space-y-2.5">
                {[
                  { id: 'mem-adwaitha', name: 'Adwaitha (Mom)', role: 'Admin • Sharma Family', bg: '#EFEAF8', color: '#7C6BA8' },
                  { id: 'mem-rohan', name: 'Rohan (Dad)', role: 'Parent • Sharma Family', bg: '#E6F2EA', color: '#236B45' },
                  { id: 'mem-aarav', name: 'Aarav', role: 'Child • Sharma Family', bg: '#E3EFF9', color: '#4A8BB8' },
                  { id: 'mem-meera', name: 'Meera Patel', role: 'Admin • Patel Residence (Isolated)', bg: '#E6F2EA', color: '#236B45' },
                ].map((p) => (
                  <button
                    key={p.id}
                    onClick={() => signInDemo(p.id)}
                    className="w-full flex items-center justify-between p-3.5 rounded-2xl border border-[#EAE3D2] bg-white hover:border-[#236B45] hover:bg-[#F5FAF7] transition-all text-left group"
                  >
                    <div className="flex items-center gap-3">
                      <MemberAvatar member={{ name: p.name, avatarBg: p.bg, color: p.color }} />
                      <div>
                        <p className="text-sm font-bold text-[#1E2B24]">{p.name}</p>
                        <p className="text-xs text-[#6A7970]">{p.role}</p>
                      </div>
                    </div>
                    <ArrowRight className="h-4 w-4 text-[#6A7970] group-hover:text-[#236B45] group-hover:translate-x-0.5 transition-transform" />
                  </button>
                ))}
              </div>
            </div>
          )}

          {tab === 'create' && (
            <form onSubmit={handleCreate} className="space-y-4">
              <div>
                <h2 className="text-lg font-bold text-[#1E2B24]">Create a new household</h2>
                <p className="text-xs text-[#6A7970] mt-0.5">
                  You will be the household Admin and receive an invite code for your family.
                </p>
              </div>
              <div>
                <label className="block text-xs font-semibold text-[#415047] mb-1">
                  Household Name
                </label>
                <input
                  type="text"
                  placeholder="e.g. Verma Family Home"
                  value={householdName}
                  onChange={(e) => setHouseholdName(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-[#DDD5C2] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#236B45]/25 focus:border-[#236B45]"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-[#415047] mb-1">
                  Your Name
                </label>
                <input
                  type="text"
                  placeholder="e.g. Priya Verma"
                  value={founderName}
                  onChange={(e) => setFounderName(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-[#DDD5C2] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#236B45]/25 focus:border-[#236B45]"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-[#415047] mb-1">
                  Email Address
                </label>
                <input
                  type="email"
                  placeholder="priya@example.com"
                  value={founderEmail}
                  onChange={(e) => setFounderEmail(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-[#DDD5C2] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#236B45]/25 focus:border-[#236B45]"
                />
              </div>
              <button
                type="submit"
                className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-[#236B45] text-white text-sm font-bold hover:bg-[#1C5537] transition-colors"
              >
                <PlusCircle className="h-4 w-4" />
                Create Household Workspace
              </button>
            </form>
          )}

          {tab === 'join' && (
            <form onSubmit={handleJoin} className="space-y-4">
              <div>
                <h2 className="text-lg font-bold text-[#1E2B24]">Join an existing household</h2>
                <p className="text-xs text-[#6A7970] mt-0.5">
                  Try demo codes:{' '}
                  {households.map((h) => (
                    <button
                      type="button"
                      key={h.id}
                      onClick={() => setInviteCode(h.inviteCode)}
                      className="font-mono font-bold text-[#236B45] underline mr-2"
                    >
                      {h.inviteCode}
                    </button>
                  ))}
                </p>
              </div>
              <div>
                <label className="block text-xs font-semibold text-[#415047] mb-1">
                  Invitation Code
                </label>
                <div className="relative">
                  <KeyRound className="h-4 w-4 text-[#78877D] absolute left-3.5 top-3" />
                  <input
                    type="text"
                    value={inviteCode}
                    onChange={(e) => setInviteCode(e.target.value)}
                    className="w-full pl-10 pr-3.5 py-2.5 rounded-xl border border-[#DDD5C2] bg-white text-sm font-mono uppercase focus:outline-none focus:ring-2 focus:ring-[#236B45]/25 focus:border-[#236B45]"
                  />
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-[#415047] mb-1">
                    Your Name
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. Dadi"
                    value={joinName}
                    onChange={(e) => setJoinName(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-xl border border-[#DDD5C2] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#236B45]/25 focus:border-[#236B45]"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-[#415047] mb-1">
                    Household Role
                  </label>
                  <select
                    value={joinRole}
                    onChange={(e) => setJoinRole(e.target.value as HouseholdRole)}
                    className="w-full px-3.5 py-2.5 rounded-xl border border-[#DDD5C2] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#236B45]/25 focus:border-[#236B45]"
                  >
                    <option value="Parent">Parent</option>
                    <option value="Member">Member</option>
                    <option value="Child">Child</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="block text-xs font-semibold text-[#415047] mb-1">
                  Email (optional)
                </label>
                <input
                  type="email"
                  placeholder="member@family.com"
                  value={joinEmail}
                  onChange={(e) => setJoinEmail(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-[#DDD5C2] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#236B45]/25 focus:border-[#236B45]"
                />
              </div>
              <button
                type="submit"
                className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-[#236B45] text-white text-sm font-bold hover:bg-[#1C5537] transition-colors"
              >
                <Users className="h-4 w-4" />
                Join Household
              </button>
            </form>
          )}

          <div className="mt-6 pt-4 border-t border-[#EFE9D8] flex items-center gap-2 text-[11px] text-[#6A7970]">
            <Shield className="h-3.5 w-3.5 text-[#236B45] shrink-0" />
            <span>
              Cognito User Pool auth is configured via environment variables; local sessions run in
              isolated demo mode.
            </span>
          </div>
        </div>
      </div>
    </div>
  );
};
