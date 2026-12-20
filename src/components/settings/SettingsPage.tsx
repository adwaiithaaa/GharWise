import React, { useState } from 'react';
import {
  BellRing,
  CheckCircle2,
  Database,
  Inbox,
  Link2,
  Mail,
  MessageCircle,
  Pencil,
  PhoneCall,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Unlink,
  UserRound,
  CalendarDays,
  Save,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { AccountPreferences, ConnectionState, TaraMemory } from '../../types';
import { StatusBadge } from '../common/StatusBadge';
import { MemberAvatar } from '../common/Illustrations';
import { DeleteAccountConfirmation } from './DeleteAccountConfirmation';
import { useTaraPreferences } from '../tara/TaraExperience';
import { getPreferredNickname, normalizePreferredNickname } from '../../utils/userPreferences';
import { clearTaraConversationsApi, createTaraMemoryApi, deleteTaraMemoryApi, listTaraMemoriesApi, updateTaraMemoryApi } from '../../services/api';

function badgeToneForState(state: ConnectionState): 'green' | 'amber' | 'neutral' {
  if (state === 'connected') return 'green';
  if (state === 'needs_attention') return 'amber';
  return 'neutral';
}

function labelForState(state: ConnectionState): string {
  if (state === 'connected') return 'Connected';
  if (state === 'needs_attention') return 'Needs attention';
  return 'Disconnected';
}

export const SettingsPage: React.FC = () => {
  const {
    gmailStatus,
    whatsappStatus,
    syncingGmail,
    connectGmail,
    syncGmail,
    disconnectGmail,
    linkWhatsAppPhone,
    members,
    reviewQueue,
    backendMode,
    currentUser,
    currentHousehold,
    authUser,
    resetDemoData,
    setActiveNav,
    can,
    isApiMode,
    signOut,
    updateProfile,
    updateAccountPreferences,
    deleteAccount,
  } = useGharWise();

  const [linkMemberId, setLinkMemberId] = useState(currentUser?.id || '');
  const [linkPhone, setLinkPhone] = useState(currentUser?.phone || '');
  const [profileName, setProfileName] = useState(currentUser?.displayName || '');
  const [nicknameDraft, setNicknameDraft] = useState(currentUser?.preferences?.preferredNickname || '');
  const [editingProfile, setEditingProfile] = useState(false);
  const [savingProfile, setSavingProfile] = useState(false);
  const [savingPreferences, setSavingPreferences] = useState(false);
  const [taraMemories, setTaraMemories] = useState<{ personal: TaraMemory[]; household: TaraMemory[]; canManageHousehold: boolean }>({ personal: [], household: [], canManageHousehold: false });
  const [memoryDraft, setMemoryDraft] = useState('');
  const [memoryScopeDraft, setMemoryScopeDraft] = useState<TaraMemory['scope']>('personal');
  const [editingMemory, setEditingMemory] = useState<TaraMemory | null>(null);
  const [memoryBusy, setMemoryBusy] = useState(false);
  const [memoryMessage, setMemoryMessage] = useState('');
  const [memoryError, setMemoryError] = useState('');
  const [clearingHistory, setClearingHistory] = useState(false);
  const [memoryEnabledDraft, setMemoryEnabledDraft] = useState(currentUser.preferences?.taraMemoryEnabled !== false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deletingAccount, setDeletingAccount] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [preferences, setPreferences] = useState<AccountPreferences>(currentUser.preferences || {
    dateFormat: 'DD/MM/YYYY',
    timeFormat: '12h',
    notifications: { taskAssignments: true, calendarUpdates: true, reminders: true },
  });
  const { preferences: taraPreferences, savePreferences: saveTaraPreferences } = useTaraPreferences(currentUser.id, currentHousehold.id);
  const [taraDraft, setTaraDraft] = useState(taraPreferences);
  React.useEffect(() => setTaraDraft(taraPreferences), [taraPreferences]);
  React.useEffect(() => setMemoryEnabledDraft(currentUser.preferences?.taraMemoryEnabled !== false), [currentUser.id, currentUser.preferences?.taraMemoryEnabled]);
  React.useEffect(() => {
    if (backendMode === 'local-demo') { setTaraMemories({ personal: [], household: [], canManageHousehold: false }); return; }
    let active = true;
    void listTaraMemoriesApi(currentHousehold.id, currentUser.id).then((result) => { if (active) setTaraMemories(result); }).catch((error) => { if (active) setMemoryError(error instanceof Error ? error.message : 'Tara memory is unavailable.'); });
    return () => { active = false; };
  }, [backendMode, currentHousehold.id, currentUser.id]);

  React.useEffect(() => {
    setProfileName(currentUser?.displayName || '');
    setNicknameDraft(currentUser?.preferences?.preferredNickname || '');
    setPreferences(currentUser?.preferences || {
      dateFormat: 'DD/MM/YYYY',
      timeFormat: '12h',
      notifications: { taskAssignments: true, calendarUpdates: true, reminders: true },
    });
  }, [currentUser.id, currentUser.displayName, currentUser.preferences]);

  const pendingReviews = reviewQueue.filter((r) => r.status === 'pending');
  const lambdaIntegrationUnavailable = isApiMode && backendMode === 'aws-connected';

  const handleLinkPhone = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!linkMemberId || !linkPhone.trim()) return;
    await linkWhatsAppPhone(linkMemberId, linkPhone.trim());
  };

  const startEditingProfile = () => {
    setProfileName(currentUser?.displayName || currentUser?.name || '');
    setNicknameDraft(currentUser?.preferences?.preferredNickname || '');
    setEditingProfile(true);
  };

  const cancelEditingProfile = () => {
    setProfileName(currentUser?.displayName || currentUser?.name || '');
    setNicknameDraft(currentUser?.preferences?.preferredNickname || '');
    setEditingProfile(false);
  };

  const saveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    try {
      const currentDisplayName = (currentUser?.displayName || currentUser?.name || '').trim();
      const nextDisplayName = profileName.trim();
      const currentNickname = normalizePreferredNickname(currentUser?.preferences?.preferredNickname);
      const nextNickname = normalizePreferredNickname(nicknameDraft);

      let ok = true;
      if (nextDisplayName && nextDisplayName !== currentDisplayName) {
        ok = await updateProfile(nextDisplayName);
      }
      if (ok && nextNickname !== currentNickname) {
        ok = await updateAccountPreferences({
          ...preferences,
          preferredNickname: nextNickname,
          taraIntroDone: true,
        });
      }
      if (ok) {
        setEditingProfile(false);
      }
    } finally {
      setSavingProfile(false);
    }
  };

  const saveTaraSettings = async () => {
    saveTaraPreferences(taraDraft);
    const currentNickname = normalizePreferredNickname(currentUser?.preferences?.preferredNickname);
    const nextNickname = normalizePreferredNickname(nicknameDraft);
    setSavingPreferences(true);
    try {
      await updateAccountPreferences({
        ...preferences,
        preferredNickname: nextNickname,
        taraIntroDone: true,
        taraMemoryEnabled: memoryEnabledDraft,
      });
    } finally { setSavingPreferences(false); }
  };

  const saveMemory = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!memoryDraft.trim() || memoryBusy) return;
    setMemoryBusy(true); setMemoryError(''); setMemoryMessage('');
    try {
      if (editingMemory) await updateTaraMemoryApi(editingMemory.id, { scope: editingMemory.scope, content: memoryDraft.trim() }, currentHousehold.id, currentUser.id);
      else await createTaraMemoryApi({ scope: memoryScopeDraft, content: memoryDraft.trim() }, currentHousehold.id, currentUser.id);
      const result = await listTaraMemoriesApi(currentHousehold.id, currentUser.id);
      setTaraMemories(result); setMemoryDraft(''); setEditingMemory(null); setMemoryMessage('Tara memory saved.');
    } catch (error) { setMemoryError(error instanceof Error ? error.message : 'Could not save this memory.'); }
    finally { setMemoryBusy(false); }
  };

  const removeMemory = async (memory: TaraMemory) => {
    if (memory.scope === 'household' && !taraMemories.canManageHousehold) return;
    if (!window.confirm(`Delete this remembered ${memory.scope === 'household' ? 'household' : 'personal'} item?`)) return;
    setMemoryBusy(true); setMemoryError(''); setMemoryMessage('');
    try {
      await deleteTaraMemoryApi(memory.id, currentHousehold.id, currentUser.id);
      const result = await listTaraMemoriesApi(currentHousehold.id, currentUser.id);
      setTaraMemories(result); setMemoryMessage('Memory deleted.');
    } catch (error) { setMemoryError(error instanceof Error ? error.message : 'Could not delete this memory.'); }
    finally { setMemoryBusy(false); }
  };

  const clearConversationHistory = async () => {
    if (!window.confirm('Clear Tara conversation history for this household?')) return;
    setClearingHistory(true); setMemoryError(''); setMemoryMessage('');
    try {
      await clearTaraConversationsApi(currentHousehold.id, currentUser.id);
      setMemoryMessage('Tara conversation history cleared.');
    } catch (error) { setMemoryError(error instanceof Error ? error.message : 'Could not clear conversation history.'); }
    finally { setClearingHistory(false); }
  };

  const savePreferences = async () => {
    setSavingPreferences(true);
    try {
      await updateAccountPreferences({
        ...preferences,
        preferredNickname: normalizePreferredNickname(nicknameDraft),
      });
    } finally {
      setSavingPreferences(false);
    }
  };

  const openDeleteDialog = () => {
    setDeleteError(null);
    setDeleteOpen(true);
  };

  const handleDeleteAccount = async () => {
    setDeletingAccount(true);
    setDeleteError(null);
    try {
      const result = await deleteAccount();
      if (!result.ok) {
        setDeleteError(result.error || 'Account deletion failed. Please try again.');
        setDeletingAccount(false);
      }
      // On success the context signs the user out; keep the dialog closed.
    } catch {
      setDeleteError('Account deletion failed. Please try again.');
      setDeletingAccount(false);
    }
  };

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold text-[#1E2B24]">
            Profile &amp; Settings
          </h1>
          <p className="text-xs sm:text-sm text-[#5E6E64]">
            Manage your household profile, account preferences, connected services and security.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setActiveNav('inbox')}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#E6F2EA] text-[#1D5C3B] text-xs font-bold hover:bg-[#D8EBE0]"
          >
            <Inbox className="h-3.5 w-3.5" />
            Open Inbox ({pendingReviews.length})
          </button>
          {!isApiMode && <button
            onClick={resetDemoData}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-[#DDD5C2] bg-white text-xs font-bold text-[#4B5A51] hover:bg-[#FAF7EF]"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset Local Data
          </button>}
        </div>
      </div>

      <nav aria-label="Profile and settings sections" className="flex flex-wrap gap-2">
        {[
          ['profile', 'My Profile'], ['preferences', 'Preferences'],
          ['connected-accounts', 'Connected Accounts'], ['security', 'Security'],
        ].map(([id, label]) => <a key={id} href={`#${id}`} className="rounded-xl border border-[#E5DEC9] bg-white px-3 py-2 text-xs font-bold text-[#236B45] hover:bg-[#F2F7F3]">{label}</a>)}
      </nav>

      <section id="profile" className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 sm:p-6 space-y-5 scroll-mt-5">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <UserRound className="h-5 w-5 text-[#236B45]" />
            <h2 className="text-lg font-bold text-[#1E2B24]">My Profile</h2>
          </div>
          {!editingProfile && (
            <button
              type="button"
              onClick={startEditingProfile}
              aria-label="Edit profile"
              title="Edit profile"
              className="inline-flex h-8 w-8 items-center justify-center rounded-xl border border-transparent text-[#53645A] hover:border-[#EAE3D2] hover:bg-[#FAF7EF] hover:text-[#236B45] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#236B45]/30 transition-colors"
            >
              <Pencil className="h-4 w-4" />
            </button>
          )}
        </div>
        <div className="flex items-center gap-4">
          <MemberAvatar member={currentUser} size="lg" />
          <div className="min-w-0">
            <p className="text-base font-bold text-[#1E2B24] truncate">
              {currentUser.displayName || currentUser.name}
            </p>
            <p className="text-xs font-medium text-[#4B5A51] truncate">
              {authUser?.email || currentUser.email || 'Email unavailable'}
            </p>
            <p className="text-[11px] text-[#6A7970] mt-0.5">
              Profile photo upload is unavailable because no safe image storage flow is configured.
            </p>
          </div>
        </div>
        {editingProfile && (
          <form onSubmit={saveProfile} className="rounded-2xl border border-[#EAE3D2] bg-[#FAF7EF]/70 p-4 space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="block text-xs font-bold text-[#53645A]">
                Display name
                <input
                  value={profileName}
                  maxLength={80}
                  autoFocus
                  onChange={(e) => setProfileName(e.target.value)}
                  className="mt-1 block w-full rounded-xl border border-[#DDD5C2] bg-white px-3 py-2 text-sm font-medium text-[#1E2B24] focus:border-[#236B45] focus:outline-none"
                />
              </label>
              <label className="block text-xs font-bold text-[#53645A]">
                Preferred nickname (for Tara)
                <input
                  value={nicknameDraft}
                  maxLength={40}
                  placeholder={`Fallback: ${getPreferredNickname({ ...currentUser, preferences: { ...preferences, preferredNickname: '' } })}`}
                  onChange={(e) => setNicknameDraft(e.target.value)}
                  className="mt-1 block w-full rounded-xl border border-[#DDD5C2] bg-white px-3 py-2 text-sm font-medium text-[#1E2B24] focus:border-[#236B45] focus:outline-none"
                />
              </label>
            </div>
            <p className="text-[11px] text-[#6A7970]">
              Tara greets you using your preferred nickname without changing your account name, email, or Cognito identity.
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="submit"
                disabled={savingProfile || !profileName.trim()}
                className="inline-flex justify-center items-center gap-2 rounded-xl bg-[#236B45] px-4 py-2 text-xs font-bold text-white hover:bg-[#1C5537] disabled:opacity-50"
              >
                <Save className="h-3.5 w-3.5" />
                {savingProfile ? 'Saving...' : 'Save Changes'}
              </button>
              <button
                type="button"
                onClick={cancelEditingProfile}
                disabled={savingProfile}
                className="inline-flex justify-center items-center rounded-xl border border-[#DDD5C2] bg-white px-4 py-2 text-xs font-bold text-[#4B5A51] hover:bg-[#FAF7EF] disabled:opacity-50"
              >
                Cancel
              </button>
            </div>
          </form>
        )}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          <div className="rounded-xl bg-[#FAF7EF] p-3"><span className="block text-[#6A7970]">Tara nickname</span><strong className="text-[#1E2B24]">{normalizePreferredNickname(currentUser?.preferences?.preferredNickname) || `${getPreferredNickname(currentUser)} (default)`}</strong></div>
          <div className="rounded-xl bg-[#FAF7EF] p-3"><span className="block text-[#6A7970]">Household</span><strong className="text-[#1E2B24]">{currentHousehold.name}</strong></div>
          <div className="rounded-xl bg-[#FAF7EF] p-3"><span className="block text-[#6A7970]">Household role</span><strong className="text-[#1E2B24]">{currentUser.role}</strong></div>
          <div className="rounded-xl bg-[#FAF7EF] p-3"><span className="block text-[#6A7970]">Identity source</span><strong className="text-[#1E2B24]">{isApiMode ? 'Amazon Cognito' : 'Local demo profile'}</strong></div>
        </div>
        <p className="text-[11px] text-[#6A7970]">Email changes are managed through Cognito’s verified email flow and are not editable here.</p>
      </section>

      <section id="preferences" className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 sm:p-6 space-y-5 scroll-mt-5">
        <div className="flex items-center gap-2"><CalendarDays className="h-5 w-5 text-[#236B45]" /><h2 className="text-lg font-bold text-[#1E2B24]">Account Preferences</h2></div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label className="text-xs font-bold text-[#53645A]">Date format<select value={preferences.dateFormat} onChange={(e) => setPreferences((p) => ({ ...p, dateFormat: e.target.value as AccountPreferences['dateFormat'] }))} className="mt-1 block w-full rounded-xl border border-[#DDD5C2] bg-white px-3 py-2 text-sm"><option>DD/MM/YYYY</option><option>MM/DD/YYYY</option><option>YYYY-MM-DD</option></select></label>
          <label className="text-xs font-bold text-[#53645A]">Time format<select value={preferences.timeFormat} onChange={(e) => setPreferences((p) => ({ ...p, timeFormat: e.target.value as AccountPreferences['timeFormat'] }))} className="mt-1 block w-full rounded-xl border border-[#DDD5C2] bg-white px-3 py-2 text-sm"><option value="12h">12-hour</option><option value="24h">24-hour</option></select></label>
        </div>
        <div className="space-y-2">
          <div className="flex items-center gap-2 text-sm font-bold text-[#1E2B24]"><Sparkles className="h-4 w-4 text-[#E59A48]" /> Tara companion</div>
          <label className="block text-xs font-bold text-[#53645A]">
            Preferred nickname (what Tara calls you)
            <input
              type="text"
              aria-label="Preferred nickname for Tara"
              maxLength={40}
              value={nicknameDraft}
              placeholder={`Leave blank to use ${getPreferredNickname({ ...currentUser, preferences: { ...preferences, preferredNickname: '' } })}`}
              onChange={(event) => setNicknameDraft(event.target.value)}
              className="mt-1 block w-full rounded-xl border border-[#DDD5C2] bg-white px-3 py-2 text-sm font-medium text-[#1E2B24]"
            />
          </label>
          <label className="block text-xs font-bold text-[#53645A]">Personality<select aria-label="Tara personality" value={taraDraft.frequency} onChange={(event) => setTaraDraft((value) => ({ ...value, frequency: event.target.value as typeof value.frequency }))} className="mt-1 block w-full rounded-xl border border-[#DDD5C2] bg-white px-3 py-2 text-sm"><option value="quiet">Quiet companion — important updates only</option><option value="friendly">Friendly companion — occasional greetings and suggestions</option><option value="chatty">Chatty companion — more playful interactions</option></select></label>
          <label className="flex items-center justify-between rounded-xl bg-[#FAF7EF] px-3 py-2.5 text-xs font-semibold text-[#4B5A51]">Tara animations<input aria-label="Enable Tara animations" type="checkbox" checked={taraDraft.animationsEnabled} onChange={(event) => setTaraDraft((value) => ({ ...value, animationsEnabled: event.target.checked }))} className="h-4 w-4 accent-[#236B45]" /></label>
          <label className="flex items-center justify-between rounded-xl bg-[#FAF7EF] px-3 py-2.5 text-xs font-semibold text-[#4B5A51]">Optional contextual pop-ins<input aria-label="Enable Tara pop-ins" type="checkbox" checked={taraDraft.popInsEnabled} onChange={(event) => setTaraDraft((value) => ({ ...value, popInsEnabled: event.target.checked }))} className="h-4 w-4 accent-[#236B45]" /></label>
          <label className="flex items-center justify-between rounded-xl bg-[#FAF7EF] px-3 py-2.5 text-xs font-semibold text-[#4B5A51]">Remember conversation context<input aria-label="Enable Tara conversational memory" type="checkbox" checked={memoryEnabledDraft} onChange={(event) => setMemoryEnabledDraft(event.target.checked)} className="h-4 w-4 accent-[#236B45]" /></label>
          <button type="button" onClick={() => void saveTaraSettings()} disabled={savingPreferences} className="rounded-xl border border-[#DDD5C2] bg-white px-3 py-2 text-xs font-bold text-[#236B45] hover:bg-[#F2F7F3] disabled:opacity-50">Save Tara preferences</button>
        </div>
        {backendMode !== 'local-demo' && <section className="rounded-2xl border border-[#EAE3D2] bg-[#FDFCF9] p-4 space-y-3" aria-labelledby="tara-memory-title">
          <div><h3 id="tara-memory-title" className="text-sm font-bold text-[#1E2B24]">What Tara remembers</h3><p className="mt-1 text-xs text-[#6A7970]">Personal memories are private to you. Shared household memories are visible to household members; only household admins can change them.</p></div>
          <form onSubmit={(event) => void saveMemory(event)} className="grid grid-cols-1 sm:grid-cols-[10rem_minmax(0,1fr)_auto] gap-2">
            <label className="sr-only" htmlFor="tara-memory-scope">Memory scope</label>
            <select id="tara-memory-scope" value={editingMemory?.scope || memoryScopeDraft} disabled={Boolean(editingMemory) || !taraMemories.canManageHousehold} onChange={(event) => setMemoryScopeDraft(event.target.value as TaraMemory['scope'])} className="rounded-xl border border-[#DDD5C2] bg-white px-3 py-2 text-xs"><option value="personal">Personal memory</option>{taraMemories.canManageHousehold && <option value="household">Shared household</option>}</select>
            <input aria-label="Memory for Tara" maxLength={260} value={memoryDraft} onChange={(event) => setMemoryDraft(event.target.value)} placeholder="For example: I prefer shopping on Saturdays" className="min-w-0 rounded-xl border border-[#DDD5C2] bg-white px-3 py-2 text-xs" />
            <button type="submit" disabled={!memoryDraft.trim() || memoryBusy} className="rounded-xl bg-[#236B45] px-3 py-2 text-xs font-bold text-white disabled:opacity-50">{memoryBusy ? 'Saving…' : editingMemory ? 'Update memory' : 'Remember this'}</button>
            {editingMemory && <button type="button" onClick={() => { setEditingMemory(null); setMemoryDraft(''); }} className="rounded-xl border border-[#DDD5C2] px-3 py-2 text-xs font-semibold text-[#53645A]">Cancel edit</button>}
          </form>
          {memoryError && <p role="alert" className="text-xs text-[#9E3B2C]">{memoryError}</p>}
          {memoryMessage && <p role="status" className="text-xs text-[#236B45]">{memoryMessage}</p>}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
            {([['Personal memories', taraMemories.personal], ['Shared household memories', taraMemories.household]] as const).map(([title, items]) => <div key={title} className="space-y-2"><h4 className="text-xs font-bold text-[#53645A]">{title}</h4>{items.length === 0 ? <p className="text-xs text-[#829087]">No saved memories.</p> : items.map((memory) => <article key={memory.id} className="flex items-start justify-between gap-2 rounded-xl bg-white border border-[#EEE8D9] p-3"><div className="min-w-0"><p className="text-xs text-[#2F3E35]">{memory.content}</p><p className="mt-1 text-[10px] text-[#829087]">{memory.category} · {memory.factStatus}{memory.createdByName ? ` · added by ${memory.createdByName}` : ''}</p></div><div className="flex shrink-0 gap-1"><button type="button" disabled={memory.scope === 'household' && !taraMemories.canManageHousehold} aria-label={`Edit memory: ${memory.content}`} onClick={() => { setEditingMemory(memory); setMemoryScopeDraft(memory.scope); setMemoryDraft(memory.content); }} className="rounded-lg border border-[#DDD5C2] px-2 py-1 text-[10px] font-bold text-[#236B45] disabled:opacity-40">Edit</button><button type="button" disabled={memory.scope === 'household' && !taraMemories.canManageHousehold || memoryBusy} aria-label={`Delete memory: ${memory.content}`} onClick={() => void removeMemory(memory)} className="rounded-lg border border-[#F4CBC3] px-2 py-1 text-[10px] font-bold text-[#9E3B2C] disabled:opacity-40">Delete</button></div></article>)}</div>)}
          </div>
          <button type="button" disabled={clearingHistory} onClick={() => void clearConversationHistory()} className="rounded-xl border border-[#DDD5C2] bg-white px-3 py-2 text-xs font-bold text-[#9E3B2C] disabled:opacity-50">{clearingHistory ? 'Clearing…' : 'Clear conversation history'}</button>
        </section>}
        <div className="space-y-2">
          <div className="flex items-center gap-2 text-sm font-bold text-[#1E2B24]"><BellRing className="h-4 w-4 text-[#236B45]" /> In-app notification preferences</div>
          {([['taskAssignments', 'Task assignments'], ['calendarUpdates', 'Calendar updates'], ['reminders', 'Reminders']] as const).map(([key, label]) => <label key={key} className="flex items-center justify-between rounded-xl bg-[#FAF7EF] px-3 py-2.5 text-xs font-semibold text-[#4B5A51]">{label}<input type="checkbox" checked={preferences.notifications[key]} onChange={(e) => setPreferences((p) => ({ ...p, notifications: { ...p.notifications, [key]: e.target.checked } }))} className="h-4 w-4 accent-[#236B45]" /></label>)}
        </div>
        <p className="text-[11px] text-[#6A7970]">These choices control updates shown in your notification center. External SNS delivery remains governed by the household’s existing AWS configuration.</p>
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3"><p className="text-[11px] text-[#6A7970]">Schedule privacy is managed in Family &amp; Roles and enforced by the API.</p><button onClick={savePreferences} disabled={savingPreferences} className="inline-flex justify-center items-center gap-2 rounded-xl bg-[#236B45] px-4 py-2.5 text-xs font-bold text-white disabled:opacity-50"><Save className="h-3.5 w-3.5" />{savingPreferences ? 'Saving...' : 'Save preferences'}</button></div>
      </section>

      <section id="security" className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 sm:p-6 space-y-4 scroll-mt-5">
        <div className="flex items-center gap-2"><ShieldCheck className="h-5 w-5 text-[#236B45]" /><h2 className="text-lg font-bold text-[#1E2B24]">Security &amp; Account</h2></div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs"><div className="rounded-xl bg-[#FAF7EF] p-3"><span className="block text-[#6A7970]">Authentication provider</span><strong className="text-[#1E2B24]">{isApiMode ? 'Amazon Cognito' : 'Demo mode'}</strong></div><div className="rounded-xl bg-[#FAF7EF] p-3"><span className="block text-[#6A7970]">Email verification</span><strong className="text-[#1E2B24]">{authUser ? (authUser.emailVerified ? 'Verified' : 'Not verified') : 'Demo profile'}</strong></div></div>
        <button onClick={() => void signOut()} className="rounded-xl border border-[#DDD5C2] bg-white px-4 py-2.5 text-xs font-bold text-[#B2432F] hover:bg-[#FCEBE7]">Sign out</button>

        <div className="rounded-2xl border border-[#F4CBC3] bg-[#FDF3F0] p-4 space-y-3">
          <div className="flex items-center gap-2">
            <Trash2 className="h-4 w-4 text-[#B2432F]" />
            <h3 className="text-sm font-bold text-[#8F2F1D]">Delete Account</h3>
          </div>
          <p className="text-xs text-[#6A4A40]">
            Permanently delete your GharWise account, profile and personal data. Your household
            memberships are removed and shared household records are preserved for other members.
            This action cannot be undone.
          </p>
          <button
            type="button"
            onClick={openDeleteDialog}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#E3A79B] bg-white px-4 py-2.5 text-xs font-bold text-[#B2432F] hover:bg-[#FCEBE7]"
          >
            <Trash2 className="h-3.5 w-3.5" />
            Delete my account
          </button>
        </div>
      </section>

      {/* Connected Accounts */}
      <section id="connected-accounts" className="space-y-3 scroll-mt-5">
      <div><h2 className="text-lg font-bold text-[#1E2B24]">Connected Accounts</h2><p className="text-xs text-[#6A7970]">Service health and configuration stay on the backend.</p></div>
      {lambdaIntegrationUnavailable && <p className="rounded-xl border border-[#F0D9A9] bg-[#FFF8E8] p-3 text-xs text-[#79561B]">Gmail OAuth and WhatsApp management endpoints are not exposed by the Lambda API. Their controls are available only when connected to the FastAPI integration service.</p>}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Gmail OAuth Card */}
        <div className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-4 flex flex-col justify-between">
          <div className="space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="h-10 w-10 rounded-2xl bg-[#FCECE2] text-[#B35829] flex items-center justify-center shrink-0">
                  <Mail className="h-5 w-5" />
                </div>
                <div>
                  <h3 className="text-base font-bold text-[#1E2B24]">Gmail (Google OAuth 2.0)</h3>
                  <p className="text-xs text-[#6A7970]">
                    {gmailStatus.accountEmail || 'No Gmail account connected'}
                  </p>
                </div>
              </div>
              <StatusBadge
                label={lambdaIntegrationUnavailable ? 'FastAPI only' : labelForState(gmailStatus.connectionState)}
                tone={lambdaIntegrationUnavailable ? 'neutral' : badgeToneForState(gmailStatus.connectionState)}
                dot
              />
            </div>

            <div className="rounded-xl bg-[#FAF7EF] border border-[#EFE9D8] p-3 text-xs text-[#4B5A51] space-y-1">
              <p>
                <strong className="text-[#1E2B24]">Minimum Scope:</strong>{' '}
                <code className="font-mono text-[11px]">{gmailStatus.scope}</code>
              </p>
              <p>
                <strong className="text-[#1E2B24]">OAuth Config:</strong>{' '}
                {gmailStatus.oauthConfigured
                  ? 'Client credentials detected in backend env'
                  : 'Set GOOGLE_OAUTH_CLIENT_ID & GOOGLE_OAUTH_CLIENT_SECRET'}
              </p>
              {gmailStatus.lastSyncedAt && (
                <p>
                  <strong className="text-[#1E2B24]">Last Synced:</strong>{' '}
                  {gmailStatus.lastSyncedAt}
                </p>
              )}
            </div>

            {gmailStatus.lastError && (
              <div className="rounded-xl bg-[#FCEBE7] border border-[#F4CBC3] p-3 text-xs font-medium text-[#B2432F]">
                {gmailStatus.lastError}
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2 pt-1">
            {gmailStatus.connectionState === 'connected' ? (
              <>
                <button
                  disabled={lambdaIntegrationUnavailable || !can('manage_integrations') || syncingGmail}
                  onClick={syncGmail}
                  className="flex-1 inline-flex items-center justify-center gap-1.5 py-2.5 px-3 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537] disabled:opacity-50"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${syncingGmail ? 'animate-spin' : ''}`} />
                  {syncingGmail ? 'Syncing...' : 'Sync Emails Now'}
                </button>
                <button
                  disabled={lambdaIntegrationUnavailable || !can('manage_integrations')}
                  onClick={disconnectGmail}
                  className="inline-flex items-center justify-center gap-1.5 py-2.5 px-3 rounded-xl border border-[#DDD5C2] bg-white text-xs font-bold text-[#B2432F] hover:bg-[#FCEBE7] disabled:opacity-50"
                >
                  <Unlink className="h-3.5 w-3.5" />
                  Disconnect
                </button>
              </>
            ) : (
              <button
                disabled={lambdaIntegrationUnavailable || !can('manage_integrations')}
                onClick={connectGmail}
                className="w-full inline-flex items-center justify-center gap-1.5 py-2.5 px-4 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537] disabled:opacity-50"
              >
                <Link2 className="h-3.5 w-3.5" />
                {gmailStatus.connectionState === 'needs_attention'
                  ? 'Reconnect Gmail Account'
                  : 'Connect Gmail'}
              </button>
            )}
          </div>
        </div>

        {/* WhatsApp Business Cloud API Card */}
        <div className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-4 flex flex-col justify-between">
          <div className="space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="h-10 w-10 rounded-2xl bg-[#E6F2EA] text-[#236B45] flex items-center justify-center shrink-0">
                  <MessageCircle className="h-5 w-5" />
                </div>
                <div>
                  <h3 className="text-base font-bold text-[#1E2B24]">WhatsApp Business Cloud API</h3>
                  <p className="text-xs text-[#6A7970]">
                    {whatsappStatus.phoneNumberId
                      ? `Phone ID: ${whatsappStatus.phoneNumberId}`
                      : 'Meta Cloud API credentials not configured'}
                  </p>
                </div>
              </div>
              <StatusBadge
                label={lambdaIntegrationUnavailable ? 'FastAPI only' : labelForState(whatsappStatus.connectionState)}
                tone={lambdaIntegrationUnavailable ? 'neutral' : badgeToneForState(whatsappStatus.connectionState)}
                dot
              />
            </div>

            <div className="rounded-xl bg-[#FAF7EF] border border-[#EFE9D8] p-3 text-xs text-[#4B5A51] space-y-1">
              <p>
                <strong className="text-[#1E2B24]">Webhook Endpoint:</strong>{' '}
                <code className="font-mono text-[11px]">/api/integrations/whatsapp/webhook</code>
              </p>
              <p>
                <strong className="text-[#1E2B24]">Signature Verification:</strong>{' '}
                {whatsappStatus.signatureVerificationEnabled
                  ? 'HMAC-SHA256 (X-Hub-Signature-256) active'
                  : 'Set WHATSAPP_APP_SECRET to enforce signature checks'}
              </p>
              <p>
                <strong className="text-[#1E2B24]">Privacy Guard:</strong> Processes forwarded
                messages from verified household phone numbers only.
              </p>
            </div>
          </div>

          <div className="text-[11px] text-[#5E6E64] flex items-center gap-1.5">
            <ShieldCheck className="h-3.5 w-3.5 text-[#236B45]" />
            <span>
              {whatsappStatus.verifiedMemberPhones.length} verified member phone number(s) linked in{' '}
              {currentUser?.householdId}.
            </span>
          </div>
        </div>
      </div>
      </section>

      {/* Link Verified WhatsApp Phone Numbers + Backend Status */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <form
          onSubmit={handleLinkPhone}
          className="lg:col-span-7 rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-4"
        >
          <div className="flex items-center gap-2">
            <PhoneCall className="h-4 w-4 text-[#236B45]" />
            <h3 className="text-base font-bold text-[#1E2B24]">
              Link Verified WhatsApp Phone Numbers
            </h3>
          </div>
          <p className="text-xs text-[#6A7970]">
            Incoming WhatsApp messages are matched strictly against verified household member phone
            numbers. Unknown senders are never attached to any household.
          </p>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <select
              disabled={lambdaIntegrationUnavailable}
              value={linkMemberId}
              onChange={(e) => setLinkMemberId(e.target.value)}
              className="px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-xs font-semibold"
            >
              {members.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.displayName}
                </option>
              ))}
            </select>
            <input
              disabled={lambdaIntegrationUnavailable}
              type="text"
              placeholder="+91-98200-11002"
              value={linkPhone}
              onChange={(e) => setLinkPhone(e.target.value)}
              className="px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-xs font-mono"
            />
            <button
              disabled={lambdaIntegrationUnavailable}
              type="submit"
              className="px-4 py-2 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]"
            >
              Verify &amp; Link Phone
            </button>
          </div>

          {whatsappStatus.verifiedMemberPhones.length > 0 && (
            <div className="space-y-1.5 pt-1">
              {whatsappStatus.verifiedMemberPhones.map((vp) => (
                <div
                  key={vp.memberId}
                  className="flex items-center justify-between px-3 py-2 rounded-xl bg-[#F2F7F3] border border-[#CCE4D4] text-xs"
                >
                  <span className="font-bold text-[#1E2B24]">{vp.name}</span>
                  <span className="inline-flex items-center gap-1 font-mono text-[#236B45]">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    {vp.phone}
                  </span>
                </div>
              ))}
            </div>
          )}
        </form>

        {/* Backend & Environment Summary */}
        <div className="lg:col-span-5 rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-3">
          <div className="flex items-center gap-2">
            <Database className="h-4 w-4 text-[#236B45]" />
            <h3 className="text-sm font-bold text-[#1E2B24]">Integration Runtime &amp; Security</h3>
          </div>
          <div className="space-y-2 text-xs text-[#4B5A51]">
            <p className="flex justify-between">
              <span>Backend Connection:</span>
              <strong className="text-[#1E2B24]">{backendMode}</strong>
            </p>
            <p className="flex justify-between">
              <span>OAuth Token Storage:</span>
              <span>Encrypted server-side (Fernet)</span>
            </p>
            <p className="flex justify-between">
              <span>Gmail Access Mode:</span>
              <span>Read-only (gmail.readonly)</span>
            </p>
            <p className="flex justify-between">
              <span>WhatsApp Policy:</span>
              <span>Forwarded + Approved Templates</span>
            </p>
            <p className="flex justify-between items-center">
              <span className="inline-flex items-center gap-1">
                <BellRing className="h-3 w-3 text-[#236B45]" /> Confirmation Gate:
              </span>
              <span>Always Required</span>
            </p>
          </div>
        </div>
      </div>

      <DeleteAccountConfirmation
        open={deleteOpen}
        loading={deletingAccount}
        error={deleteError}
        onCancel={() => { if (!deletingAccount) setDeleteOpen(false); }}
        onConfirm={() => { void handleDeleteAccount(); }}
      />
    </div>
  );
};
