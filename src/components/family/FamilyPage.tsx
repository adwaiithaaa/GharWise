import React, { useState } from 'react';
import { Copy, Eye, ShieldCheck, UserPlus, Users } from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { getTodayISO } from '../../data/demoData';
import { getMemberAvailabilityStatus } from '../../services/coordinatorEngine';
import { HouseholdRole, ScheduleVisibility } from '../../types';
import { MemberAvatar } from '../common/Illustrations';
import { StatusBadge } from '../common/StatusBadge';
import { TaraCompanion } from '../tara/TaraExperience';

export const FamilyPage: React.FC = () => {
  const {
    currentHousehold,
    currentUser,
    members,
    visibleEvents,
    visiblePersonalSchedules,
    openMySchedule,
    inviteMember,
    updateMemberRole,
    updateMemberVisibility,
    can,
    isApiMode,
    regenerateHouseholdInvite,
  } = useGharWise();

  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<HouseholdRole>('Member');
  const [copied, setCopied] = useState(false);
  const [inviteError, setInviteError] = useState('');
  const [regenerating, setRegenerating] = useState(false);

  const today = getTodayISO();
  const now = new Date();
  const currentHHMM = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;

  const copyInvite = () => {
    const link = `${window.location.origin}/?invite=${currentHousehold.inviteCode}`;
    navigator.clipboard?.writeText(link).catch(() => {});
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const copyInviteCode = () => {
    navigator.clipboard?.writeText(currentHousehold.inviteCode).catch(() => {});
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const regenerateInvite = async () => {
    if (!window.confirm('Regenerate this invitation code? The previous code will stop working.')) return;
    setInviteError('');
    setRegenerating(true);
    const result = await regenerateHouseholdInvite();
    if (!result.ok) setInviteError(result.error || 'Could not regenerate the invitation code.');
    setRegenerating(false);
  };

  const handleInvite = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    inviteMember(name, email || `${name.toLowerCase().replace(/\s+/g, '')}@family.demo`, role);
    setName('');
    setEmail('');
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold text-[#1E2B24]">
            {currentHousehold.name} — Family &amp; Roles
          </h1>
          <p className="text-xs sm:text-sm text-[#5E6E64]">
            Manage member profiles, household roles, invitations, and individual schedule visibility.
          </p>
        </div>

        <TaraCompanion
          expression="happy"
          message={`${members.length} household member${members.length === 1 ? '' : 's'} ${members.length === 1 ? 'is' : 'are'} in ${currentHousehold.name}.`}
          prompt="Explain how household roles and shared schedules work"
          actionLabel="Get guidance"
        />

        {/* Invite Code Pill */}
        <div className="flex items-center gap-2 bg-white border border-[#E5DEC9] rounded-2xl px-4 py-2 shadow-sm">
          <span className="text-xs text-[#6A7970]">Invite Code:</span>
          <code className="text-xs font-mono font-extrabold text-[#236B45]">
            {currentHousehold.inviteCode}
          </code>
          <button
            onClick={copyInvite}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#E6F2EA] text-[#236B45] text-xs font-bold hover:bg-[#D8EBE0]"
          >
            <Copy className="h-3 w-3" />
            {copied ? 'Copied Link!' : 'Copy Link'}
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Members List */}
        <div className="lg:col-span-8 space-y-4">
          {members.map((m) => {
            const avail = getMemberAvailabilityStatus(
              m,
              visibleEvents,
              visiblePersonalSchedules,
              today,
              currentHHMM
            );
            const canEditVisibility = m.id === currentUser.id || can('manage_roles');

            return (
              <div
                key={m.id}
                className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
              >
                <div className="flex items-center gap-3.5">
                  <MemberAvatar member={m} size="lg" />
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-base font-bold text-[#1E2B24]">{m.displayName}</h3>
                      <StatusBadge
                        label={m.role}
                        tone={
                          m.role === 'Admin'
                            ? 'purple'
                            : m.role === 'Parent'
                            ? 'green'
                            : m.role === 'Child'
                            ? 'blue'
                            : 'neutral'
                        }
                      />
                      {m.id === currentUser.id && <StatusBadge label="You" tone="amber" />}
                    </div>
                    <p className="text-xs text-[#6A7970] mt-0.5">{m.email}</p>
                    <div className="flex flex-wrap items-center gap-2 mt-1.5">
                      <StatusBadge
                        label={avail.status}
                        tone={
                          avail.status === 'Available'
                            ? 'green'
                            : avail.status === 'Busy'
                            ? 'rose'
                            : 'neutral'
                        }
                        dot
                      />
                      <span className="text-xs font-medium text-[#54645B]">{avail.detail}</span>
                      {m.id === currentUser.id && (
                        <button
                          type="button"
                          onClick={openMySchedule}
                          className="text-xs font-bold text-[#236B45] hover:underline"
                        >
                          Manage My Schedule →
                        </button>
                      )}
                    </div>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-3">
                  <div>
                    <label className="block text-[10px] font-bold uppercase text-[#6A7970] mb-1">
                      Role
                    </label>
                    <select
                      disabled={!can('manage_roles')}
                      value={m.role}
                      onChange={(e) => updateMemberRole(m.id, e.target.value as HouseholdRole)}
                      className="px-2.5 py-1.5 rounded-xl border border-[#DDD5C2] bg-[#FAF7EF] text-xs font-semibold disabled:opacity-60"
                    >
                      <option value="Admin">Admin</option>
                      <option value="Parent">Parent</option>
                      <option value="Member">Member</option>
                      <option value="Child">Child</option>
                    </select>
                  </div>

                  <div>
                    <label className="flex items-center gap-1 text-[10px] font-bold uppercase text-[#6A7970] mb-1">
                      <Eye className="h-3 w-3" /> Schedule Visibility
                    </label>
                    <select
                      disabled={!canEditVisibility}
                      value={m.scheduleVisibility}
                      onChange={(e) =>
                        updateMemberVisibility(m.id, e.target.value as ScheduleVisibility)
                      }
                      className="px-2.5 py-1.5 rounded-xl border border-[#DDD5C2] bg-[#FAF7EF] text-xs font-semibold disabled:opacity-60"
                    >
                      <option value="full">Full Details to Household</option>
                      <option value="busy_only">Busy / Free Only</option>
                      <option value="parents_only">Parents &amp; Admins Only</option>
                      <option value="private">Private (Hidden)</option>
                    </select>
                  </div>
                </div>
              </div>
            );
          })}
        </div>

        {/* Invite & Permissions Matrix */}
        <div className="lg:col-span-4 space-y-6">
          <section className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-3">
            <div className="flex items-center gap-2"><ShieldCheck className="h-5 w-5 text-[#236B45]" /><h3 className="text-base font-bold text-[#1E2B24]">Household Information</h3></div>
            <div className="rounded-xl bg-[#FAF7EF] p-3"><span className="block text-[10px] font-bold uppercase text-[#6A7970]">Household name</span><strong className="text-sm text-[#1E2B24]">{currentHousehold.name}</strong></div>
            <div className="rounded-xl bg-[#FAF7EF] p-3"><span className="block text-[10px] font-bold uppercase text-[#6A7970]">Household ID</span><code className="break-all text-xs font-mono font-bold text-[#236B45]">{currentHousehold.id}</code></div>
            <div className="rounded-xl bg-[#FAF7EF] p-3"><span className="block text-[10px] font-bold uppercase text-[#6A7970]">Invitation code</span><code className="font-mono font-bold text-[#236B45]">{currentHousehold.inviteCode}</code></div>
            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={copyInviteCode} className="inline-flex items-center gap-1 rounded-lg px-3 py-2 bg-[#E6F2EA] text-[#236B45] text-xs font-bold"><Copy className="h-3 w-3" />{copied ? 'Copied code' : 'Copy code'}</button>
              {can('manage_household') && <button type="button" disabled={regenerating} onClick={() => void regenerateInvite()} className="rounded-lg border border-[#DDD5C2] px-3 py-2 text-xs font-bold text-[#46554B] disabled:opacity-50">{regenerating ? 'Regenerating…' : 'Regenerate code'}</button>}
            </div>
            {can('manage_household') ? <p className="text-[11px] text-[#6A7970]">Only household Admins can regenerate invitations. The previous code will be revoked.</p> : <p className="text-[11px] text-[#6A7970]">Only household Admins can manage invitations.</p>}
            {inviteError && <p role="alert" className="text-xs text-[#B2432F]">{inviteError}</p>}
          </section>
          <form
            onSubmit={handleInvite}
            className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-3.5"
          >
            <div className="flex items-center gap-2">
              <UserPlus className="h-5 w-5 text-[#236B45]" />
              <h3 className="text-base font-bold text-[#1E2B24]">Invite Family Member</h3>
            </div>
            {!can('invite_members') ? (
              <p className="text-xs text-[#6A7970] bg-[#FAF7EF] p-3 rounded-xl">
                Switch to an Admin or Parent profile to invite new family members.
              </p>
            ) : isApiMode ? (
              <div className="space-y-3 text-xs text-[#5E6E64]">
                <p>Share this household code with the person joining. They must sign in with their own Cognito account and enter the code. New AWS members join as Member; an Admin can then assign a role.</p>
                <div className="flex items-center justify-between gap-3 rounded-xl bg-[#FAF7EF] border border-[#EFE9D8] p-3">
                  <code className="font-mono font-bold text-[#236B45]">{currentHousehold.inviteCode}</code>
                  <button type="button" onClick={copyInvite} className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 bg-[#E6F2EA] text-[#236B45] font-bold">
                    <Copy className="h-3 w-3" /> {copied ? 'Copied' : 'Copy invite link'}
                  </button>
                </div>
                <p className="text-[11px]">GharWise does not send invitation emails. The code is the household join authorization.</p>
              </div>
            ) : (
              <>
                <input
                  type="text"
                  required
                  placeholder="Member name (e.g. Dadi)"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] text-sm"
                />
                <input
                  type="email"
                  placeholder="Email address"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] text-sm"
                />
                <select
                  value={role}
                  onChange={(e) => setRole(e.target.value as HouseholdRole)}
                  className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] text-sm"
                >
                  <option value="Parent">Parent</option>
                  <option value="Member">Member</option>
                  <option value="Child">Child</option>
                </select>
                <button
                  type="submit"
                  className="w-full py-2.5 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]"
                >
                  Add to {currentHousehold.name}
                </button>
              </>
            )}
          </form>

          {/* Role Permissions Summary */}
          <div className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-3">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-[#236B45]" />
              <h3 className="text-base font-bold text-[#1E2B24]">Role Permissions</h3>
            </div>
            <div className="space-y-2 text-xs text-[#4B5A51]">
              <p>
                <strong className="text-[#1E2B24]">Admin:</strong> Full household setup, roles,
                integrations, bills, calendar &amp; AI coordination.
              </p>
              <p>
                <strong className="text-[#1E2B24]">Parent:</strong> Invites, bills, events, task
                assignment &amp; AI confirmations.
              </p>
              <p>
                <strong className="text-[#1E2B24]">Member:</strong> Own events, tasks, groceries &amp;
                festive checklists.
              </p>
              <p>
                <strong className="text-[#1E2B24]">Child:</strong> Complete assigned tasks, add
                groceries, view shared schedules.
              </p>
            </div>
            <div className="pt-2 border-t border-[#EFE9D8] flex items-center gap-1.5 text-[11px] text-[#6A7970]">
              <Users className="h-3.5 w-3.5 text-[#236B45]" />
              Enforced server-side in AWS Lambda + DynamoDB.
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
