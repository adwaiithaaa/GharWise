import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { AlertTriangle, CalendarClock, Loader2, MessageSquare, Plus, RefreshCw, Send, Sparkles, X } from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { detectConflicts } from '../../services/coordinatorEngine';
import { CoordinatorActionResponse, CoordinatorRecommendation, TaraConversation } from '../../types';
import { StatusBadge } from '../common/StatusBadge';
import { getPreferredNickname } from '../../utils/userPreferences';
import { Tara } from '../tara';
import { TaraCompanion, useTaraPreferences } from '../tara/TaraExperience';
import { getTaraCoordinatorExpression, getTaraCoordinatorMessage } from '../tara/taraCoordinatorState';
import { listTaraConversationsApi, listTaraConversationTurnsApi } from '../../services/api';

const EXAMPLES = [
  'Who should handle grocery shopping this weekend?',
  'Find someone to pick up Dad on Friday.',
  'Reschedule the dentist appointment.',
  'Who has the least workload this week?',
  'What household responsibilities need attention?',
];

interface Turn { id: string; prompt: string; response?: CoordinatorActionResponse; error?: string }

export const CoordinatorRecommendationCard: React.FC<{
  recommendation: CoordinatorRecommendation;
  action?: NonNullable<CoordinatorActionResponse['proposedAction']>;
  onApprove: () => void;
  onModify: () => void;
  onReject: () => void;
  disabled?: boolean;
}> = ({ recommendation, action, onApprove, onModify, onReject, disabled = false }) => {
  const state = recommendation.availabilityState || 'Unknown';
  const badgeClass = state === 'Available'
    ? 'bg-[#E6F2EA] text-[#1D5C3B] border-[#C6DFCD]'
    : state === 'Busy' ? 'bg-[#FCEBE7] text-[#9E3B2C] border-[#F4CBC3]' : 'bg-[#F3F1EA] text-[#5E6E64] border-[#DDD8C9]';
  return <div className="rounded-2xl border bg-[#FDFCF9] border-[#EAE3D2] p-4">
    <div className="flex justify-between gap-3"><div><p className="text-sm font-bold text-[#1E2B24]">{recommendation.memberName || 'Family member'}</p><p className="text-xs text-[#5E6E64] mt-1">{action?.title || 'Coordination recommendation'}</p></div><span className={`h-fit rounded-full border px-2.5 py-1 text-[11px] font-bold ${badgeClass}`}>{state}</span></div>
    <p className="mt-3 text-xs text-[#425148]">{recommendation.date || action?.date || 'Date flexible'}{recommendation.startTime || action?.startTime ? ` · ${recommendation.startTime || action?.startTime}–${recommendation.endTime || action?.endTime}` : ''}</p>
    <p className="mt-2 text-xs text-[#5E6E64]">{recommendation.explanation}</p>
    {(recommendation.dayLoadCount !== undefined || recommendation.score !== undefined) && <p className="mt-2 text-[11px] text-[#718076]">{recommendation.dayLoadCount !== undefined ? `${recommendation.dayLoadCount} existing commitment(s)` : `Recommendation score ${recommendation.score}`}</p>}
    {!!recommendation.conflicts?.length && <div className="mt-2 text-xs text-[#9E3B2C]">{recommendation.conflicts.map((conflict, index) => <p key={index}>Conflict: {conflict.reason}</p>)}</div>}
    {!disabled && state !== 'Busy' && action && <div className="mt-3 flex gap-2"><button type="button" onClick={onApprove} className="rounded-lg bg-[#236B45] px-3 py-2 text-xs font-bold text-white">Approve</button><button type="button" onClick={onModify} className="rounded-lg border border-[#DDD5C2] px-3 py-2 text-xs font-bold text-[#405047]">Modify</button><button type="button" onClick={onReject} className="rounded-lg border border-[#DDD5C2] px-3 py-2 text-xs font-bold text-[#6A7970]">Reject</button></div>}
  </div>;
};

export const CoordinatorRequestStatus: React.FC<{ loading?: boolean; error?: string; success?: string; animated?: boolean }> = ({ loading, error, success, animated = true }) => {
  if (loading) return <div role="status" className="rounded-2xl bg-[#F2F8F4] border border-[#C6DFCD] px-4 py-3 flex items-center gap-3 text-sm font-medium text-[#236B45]"><Tara expression="thinking" animation="idle" size="small" animated={animated} /><span>Tara is checking schedules and workload...</span></div>;
  if (error) return <div role="alert" className="rounded-xl bg-[#FCEBE7] p-3 text-sm text-[#9E3B2C]">{error}</div>;
  if (success) return <div role="status" className="rounded-2xl bg-[#E6F2EA] border border-[#C6DFCD] px-4 py-3 text-sm text-[#1D5C3B]">{success}</div>;
  return null;
};

export const AIAssistantPage: React.FC = () => {
  const location = useLocation();
  const {
    suggestions, members, currentUser, currentHousehold, visibleEvents, visiblePersonalSchedules, tasks, askCoordinator,
    commitCoordinatorAction, respondToSuggestion, scanCoordinatorSuggestions, can, backendMode,
  } = useGharWise();
  const { preferences: taraPreferences } = useTaraPreferences(currentUser.id, currentHousehold.id);
  const taraNickname = getPreferredNickname(currentUser);
  const [prompt, setPrompt] = useState('');
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [scanBusy, setScanBusy] = useState(false);
  const [pending, setPending] = useState<{ action: NonNullable<CoordinatorActionResponse['proposedAction']>; responseId: string; suggestionId?: string; alternatives?: CoordinatorRecommendation[] } | null>(null);
  const [assigneeId, setAssigneeId] = useState('');
  const [alternate, setAlternate] = useState<CoordinatorRecommendation | null>(null);
  const [success, setSuccess] = useState('');
  const [dismissed, setDismissed] = useState<string[]>([]);
  const [conversationId, setConversationId] = useState<string | undefined>();
  const [conversations, setConversations] = useState<TaraConversation[]>([]);
  const [historyError, setHistoryError] = useState('');
  const promptInputRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const suggestedPrompt = (location.state as { taraPrompt?: string } | null)?.taraPrompt;
    if (suggestedPrompt) setPrompt(suggestedPrompt);
  }, [location.key, location.state]);
  useEffect(() => {
    setConversationId(undefined);
    setTurns([]);
    setPending(null);
    setSuccess('');
    setHistoryError('');
    if (backendMode === 'local-demo') { setConversations([]); return; }
    let active = true;
    void listTaraConversationsApi(currentHousehold.id, currentUser.id).then((result) => {
      if (active) setConversations(result.conversations);
    }).catch(() => {
      if (active) setHistoryError('Conversation history is unavailable right now.');
    });
    return () => { active = false; };
  }, [backendMode, currentUser.id, currentHousehold.id]);
  const pendingSuggestions = useMemo(() => suggestions.filter((s) => s.status === 'pending'), [suggestions]);
  const upcomingConflicts = useMemo(() => {
    const today = new Date().toISOString().slice(0, 10);
    const found = new Map<string, { title: string; date: string; reason: string }>();
    for (const event of visibleEvents) {
      if (event.date < today || !event.memberId) continue;
      const conflicts = detectConflicts(visibleEvents, event.memberId, event.date, event.startTime, event.endTime, 15, event.id, visiblePersonalSchedules);
      conflicts.forEach((conflict) => found.set(`${event.id}:${conflict.eventId || conflict.reason}`, { title: event.title, date: event.date, reason: conflict.reason }));
    }
    return [...found.values()].slice(0, 3);
  }, [visibleEvents, visiblePersonalSchedules]);
  const latestTurn = turns[turns.length - 1];
  const responseConflictCount = Math.max(
    latestTurn?.response?.conflictsDetected?.length || 0,
    ...(latestTurn?.response?.recommendations || []).map((recommendation) => recommendation.conflicts?.length || 0),
    0
  );
  const overdueTaskCount = tasks.filter((task) => task.status === 'Pending' && task.dueDate < new Date().toISOString().slice(0, 10)).length;
  const coordinatorSignals = {
    processing: busy || scanBusy,
    confirmed: Boolean(success),
    conflictCount: Math.max(upcomingConflicts.length, responseConflictCount),
    errorMessage: latestTurn?.error,
    asksQuestion: Boolean(latestTurn?.response?.reply.includes('?') || latestTurn?.response?.confirmationPrompt?.includes('?')),
    pendingSuggestionCount: pendingSuggestions.length,
    overdueTaskCount,
    successfulRequestCount: turns.filter((turn) => Boolean(turn.response)).length,
    questionMessage: latestTurn?.response?.confirmationPrompt || latestTurn?.response?.reply,
  };
  const taraExpression = getTaraCoordinatorExpression(coordinatorSignals);
  const taraMessage = getTaraCoordinatorMessage(taraExpression, coordinatorSignals, taraNickname === 'there' ? undefined : taraNickname);
  const adults = members.filter((member) => member.role !== 'Child');
  const assignableAdults = can('assign_any_task') ? adults : adults.filter((member) => member.id === currentUser.id);

  const ask = async (value: string) => {
    const query = value.trim();
    if (!query || busy || !can('use_ai_coordinator')) return;
    const turnId = `turn-${Date.now()}`;
    setTurns((current) => [...current, { id: turnId, prompt: query }]);
    setPrompt(''); setBusy(true); setSuccess('');
    try {
      const response = await askCoordinator(query, conversationId, turnId);
      if (response.conversationId) setConversationId(response.conversationId);
      setTurns((current) => current.map((turn) => turn.id === turnId ? { ...turn, response } : turn));
      if (backendMode !== 'local-demo') {
        void listTaraConversationsApi(currentHousehold.id, currentUser.id).then((result) => setConversations(result.conversations)).catch(() => undefined);
      }
    } catch (error) {
      setTurns((current) => current.map((turn) => turn.id === turnId ? { ...turn, error: error instanceof Error ? error.message : 'The coordinator could not complete this request.' } : turn));
    } finally { setBusy(false); }
  };

  const openConversation = async (nextConversationId: string) => {
    if (!nextConversationId) return;
    try {
      const result = await listTaraConversationTurnsApi(nextConversationId, currentHousehold.id, currentUser.id);
      setConversationId(nextConversationId);
      setTurns(result.turns.map((turn) => ({
        id: turn.id,
        prompt: turn.userMessage,
        response: turn.responsePayload,
      })));
      setPending(null);
      setSuccess('');
      setDismissed([]);
    } catch (error) {
      setHistoryError(error instanceof Error ? error.message : 'Could not open this conversation.');
    }
  };

  const stageApproval = (action: NonNullable<CoordinatorActionResponse['proposedAction']>, responseId: string, suggestionId?: string, alternatives?: CoordinatorRecommendation[]) => {
    setPending({ action, responseId, suggestionId, alternatives });
    setAssigneeId(action.assignedToId || action.memberId || '');
    setAlternate(null);
    setSuccess('');
  };

  const confirm = async () => {
    if (!pending || !can('confirm_ai_suggestion')) return;
    const action = { ...pending.action };
    if (assigneeId && (action.type === 'assign_responsibility' || action.type === 'create_task')) action.assignedToId = assigneeId;
    if (assigneeId && action.type === 'create_event') action.memberId = assigneeId;
    if (alternate?.action) Object.assign(action, alternate.action);
    setBusy(true);
    try {
      let ok: boolean;
      if (pending.suggestionId) {
        ok = await respondToSuggestion(pending.suggestionId, assigneeId && assigneeId !== pending.action.assignedToId ? 'modify' : 'accept', assigneeId || undefined);
      } else {
        ok = await commitCoordinatorAction(action, pending.responseId);
      }
      if (ok) {
        setSuccess('Confirmed. The household view reflects the server response.');
        setDismissed((current) => [...current, pending.responseId]);
        setPending(null);
      }
    } finally { setBusy(false); }
  };

  const refreshSuggestions = async () => {
    setScanBusy(true);
    try { await scanCoordinatorSuggestions(); } finally { setScanBusy(false); }
  };

  const eventName = (id?: string) => visibleEvents.find((event) => event.id === id)?.title || 'Existing event';

  return (
    <main className="max-w-7xl mx-auto space-y-6" aria-label="AI Family Coordinator">
      <header className="rounded-3xl bg-gradient-to-br from-[#143B26] to-[#236B45] text-white p-6 sm:p-8 shadow-card">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
          <div className="flex items-center gap-2 text-[#CDE6D4] text-xs font-bold uppercase tracking-[0.16em]">
            <Sparkles size={16} /> Tara · Household coordination
          </div>
          <StatusBadge label={backendMode === 'aws-connected' ? 'Connected household workspace' : 'Demo workspace'} tone="green" dot />
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)] gap-6 items-center">
          <div className="min-w-0">
            <h1 className="text-2xl sm:text-3xl font-extrabold leading-tight">
              A calmer way to coordinate family life
            </h1>
            <p className="mt-2.5 text-sm text-white/85 leading-relaxed">
              Ask Tara for help with responsibilities, schedules and conflicts. Availability stays Available, Busy or Unknown, and changes wait for your confirmation.
            </p>
          </div>

          <div className="min-w-0 rounded-2xl bg-white/10 border border-white/15 p-4 sm:p-5">
            <TaraCompanion
              className="tara-coordinator-companion"
              expression={taraExpression}
              animation={taraExpression === 'celebrating' ? 'celebrate' : 'idle'}
              size="medium"
              message={taraMessage}
              onInteract={() => promptInputRef.current?.focus()}
              prompt={latestTurn?.response ? 'Explain the recommendation in simple language' : undefined}
              actionLabel="Ask Tara"
            />
          </div>
        </div>
      </header>

      {backendMode === 'aws-connected' && <section className="flex flex-wrap items-center gap-3 rounded-2xl border border-[#EAE3D2] bg-white px-4 py-3" aria-label="Conversation history">
        <MessageSquare size={17} className="text-[#236B45]" />
        <label className="min-w-0 flex-1 text-xs font-semibold text-[#405047]">Recent conversations
          <select aria-label="Recent conversations" value={conversationId || ''} onChange={(event) => void openConversation(event.target.value)} className="ml-2 max-w-full rounded-lg border border-[#DDD5C2] bg-white px-2 py-1.5 text-xs">
            <option value="">Current conversation</option>
            {conversations.map((conversation) => <option key={conversation.id} value={conversation.id}>{conversation.title || 'Conversation with Tara'} ({conversation.turnCount})</option>)}
          </select>
        </label>
        <button type="button" onClick={() => { setConversationId(undefined); setTurns([]); setPending(null); setSuccess(''); setPrompt(''); }} className="inline-flex items-center gap-1.5 rounded-lg border border-[#DDD5C2] px-3 py-2 text-xs font-bold text-[#236B45]"><Plus size={14} />New conversation</button>
        {historyError && <p role="status" className="w-full text-xs text-[#9E3B2C]">{historyError}</p>}
      </section>}
      <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1.45fr)_minmax(300px,0.75fr)] gap-6 items-start">
        <section className="space-y-4">
          <div className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 sm:p-6">
            <div className="flex items-center gap-2"><div className="rounded-xl bg-[#E6F2EA] p-2 text-[#236B45]"><Sparkles size={18}/></div><div><h2 className="font-bold text-[#1E2B24]">Talk to Tara, your AI Coordinator ✨</h2><p className="text-xs text-[#6A7970]">Natural language in, deterministic schedule checks out.</p></div></div>
            <div className="flex flex-wrap gap-2 mt-4">{EXAMPLES.map((example) => <button key={example} type="button" onClick={() => ask(example)} disabled={busy || !can('use_ai_coordinator')} className="rounded-full border border-[#E5DEC9] bg-[#FAF7EF] px-3 py-1.5 text-xs text-[#405047] hover:border-[#236B45] disabled:opacity-50">{example}</button>)}</div>
            <form onSubmit={(event) => { event.preventDefault(); void ask(prompt); }} className="mt-4 flex gap-2">
              <input ref={promptInputRef} aria-label="Ask Tara a question or tell her what you need" value={prompt} onChange={(event) => setPrompt(event.target.value)} placeholder="Ask Tara a question or tell her what you need..." className="min-w-0 flex-1 rounded-xl border border-[#DDD5C2] px-4 py-3 text-sm focus:outline-none focus:ring-2 focus:ring-[#236B45]/25" />
              <button disabled={busy || !prompt.trim() || !can('use_ai_coordinator')} className="inline-flex items-center gap-2 rounded-xl bg-[#236B45] text-white px-4 py-3 text-sm font-bold disabled:opacity-50">{busy ? <Loader2 size={16} className="animate-spin"/> : <Send size={16}/>}<span className="hidden sm:inline">Ask</span></button>
            </form>
            {!can('use_ai_coordinator') && <p className="mt-2 text-xs text-[#9E3B2C]">Your account does not have permission to use the coordinator.</p>}
          </div>

          <CoordinatorRequestStatus success={success} animated={taraPreferences.animationsEnabled} />
          {turns.map((turn) => <article key={turn.id} className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-4">
            <div className="flex gap-3"><div className="h-8 px-2.5 shrink-0 rounded-xl bg-[#FAF7EF] border border-[#EAE3D2] grid place-items-center text-[#236B45]"><span className="text-xs font-bold">{taraNickname === 'there' ? 'You' : taraNickname}</span></div><p className="pt-1 text-sm font-semibold text-[#1E2B24]">{turn.prompt}</p></div>
            {turn.error ? <CoordinatorRequestStatus error={turn.error} /> : turn.response && <div className="pl-3 sm:pl-11 space-y-4">
              <div className="flex items-start gap-3 rounded-2xl bg-[#F8FAF7] border border-[#E2ECE4] p-3.5">
                <Tara expression="happy" animation="idle" size="small" animated={false} className="shrink-0" />
                <div className="min-w-0 flex-1 space-y-1.5">
                  <div className="flex flex-wrap gap-2 items-center">
                    <span className="text-xs font-extrabold text-[#143B26]">Tara</span>
                    <StatusBadge label={turn.response.engine === 'google-gemini' ? 'Gemini + coordinator checks' : turn.response.engine === 'amazon-bedrock' ? 'Bedrock + coordinator checks' : 'Deterministic fallback'} tone={turn.response.engine === 'deterministic-nlp-fallback' ? 'neutral' : 'green'} />
                  </div>
                  <p className="text-sm text-[#34443A] leading-relaxed">{turn.response.reply}</p>
                </div>
              </div>
              {turn.response.engine === 'deterministic-nlp-fallback' && <p className="text-xs text-[#6A7970]">Handled by the local deterministic coordinator.</p>}
              {!!turn.response.reasoning.length && <ul className="space-y-1 text-xs text-[#5E6E64]">{turn.response.reasoning.map((reason, index) => <li key={index}>• {reason}</li>)}</ul>}
              {turn.response.recommendations?.length ? <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">{turn.response.recommendations.map((recommendation, index) => {
                const action = recommendation.action || turn.response!.proposedAction;
                const key = `${turn.id}-${index}`;
                const isDismissed = dismissed.includes(key);
                return <div key={key} className={isDismissed ? 'opacity-50' : ''}><CoordinatorRecommendationCard recommendation={recommendation} action={action} disabled={!can('confirm_ai_suggestion') || isDismissed} onApprove={() => stageApproval(action!, key, undefined, turn.response?.recommendations)} onModify={() => stageApproval(action!, key, undefined, turn.response?.recommendations)} onReject={() => setDismissed((current) => [...current, key])}/></div>;
              })}</div> : turn.response.proposedAction && !dismissed.includes(turn.id) && can('confirm_ai_suggestion') && <div className="rounded-2xl border border-[#C6DFCD] bg-[#F5FAF6] p-4"><p className="text-sm font-bold text-[#1E2B24]">Proposed: {turn.response.proposedAction.title}</p><div className="mt-3 flex gap-2"><button type="button" onClick={() => stageApproval(turn.response!.proposedAction!, turn.id)} className="rounded-lg bg-[#236B45] px-3 py-2 text-xs font-bold text-white">Approve</button><button type="button" onClick={() => stageApproval(turn.response!.proposedAction!, turn.id)} className="rounded-lg border border-[#DDD5C2] px-3 py-2 text-xs font-bold text-[#405047]">Modify</button><button type="button" onClick={() => setDismissed((current) => [...current, turn.id])} className="rounded-lg border border-[#DDD5C2] px-3 py-2 text-xs font-bold text-[#6A7970]">Reject</button></div></div>}
            </div>}
          </article>)}
          <CoordinatorRequestStatus loading={busy} animated={taraPreferences.animationsEnabled} />
        </section>

        <aside className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-4">
          <div className="flex justify-between gap-3 items-start"><div><div className="flex items-center gap-2"><CalendarClock size={18} className="text-[#236B45]"/><h2 className="font-bold text-[#1E2B24]">Needs your attention</h2></div><p className="mt-1 text-xs text-[#6A7970]">Persisted household suggestions and upcoming coordination gaps.</p></div><button type="button" onClick={() => void refreshSuggestions()} disabled={scanBusy || !can('use_ai_coordinator')} aria-label="Refresh suggestions" className="inline-flex items-center gap-2 rounded-xl border border-[#DDD5C2] px-3 py-2 text-xs font-bold text-[#236B45] disabled:opacity-50">{scanBusy ? <Loader2 size={16} className="animate-spin"/> : <RefreshCw size={16}/>} Refresh</button></div>
          {!pendingSuggestions.length ? <div className="rounded-2xl border border-dashed border-[#DDD5C2] bg-[#FAF7EF] p-4 text-center"><p className="text-sm font-semibold text-[#405047]">Nothing needs attention right now.</p><p className="mt-1 text-xs text-[#718076]">Refresh to check for unassigned tasks, events and conflicts.</p></div> : pendingSuggestions.map((suggestion) => {
            const isHidden = dismissed.includes(`suggestion-${suggestion.id}`);
            const action = suggestion.proposedAction || (suggestion.relatedEventId ? { type: 'assign_responsibility' as const, title: suggestion.title, eventId: suggestion.relatedEventId, assignedToId: suggestion.recommendedMemberId, date: suggestion.date, startTime: suggestion.startTime, endTime: suggestion.endTime } : { type: 'create_task' as const, title: suggestion.title, assignedToId: suggestion.recommendedMemberId, date: suggestion.date, priority: suggestion.priority || 'Medium' });
            return <div key={suggestion.id} className={`rounded-2xl border border-[#EAE3D2] bg-[#FDFCF9] p-4 ${isHidden ? 'opacity-50' : ''}`}>
              <div className="flex justify-between gap-2"><p className="text-sm font-bold text-[#1E2B24]">{suggestion.title}</p><StatusBadge label={suggestion.priority || 'Medium'} tone={suggestion.priority === 'High' ? 'amber' : 'neutral'}/></div>
              <p className="mt-1 text-xs text-[#536158]">{suggestion.summary}</p>
              <p className="mt-2 text-[11px] text-[#718076]">{suggestion.date} · {suggestion.startTime}–{suggestion.endTime}{suggestion.recommendedMemberName ? ` · Suggested: ${suggestion.recommendedMemberName}` : ''}</p>
              {suggestion.relatedEventId && <p className="mt-1 text-[11px] text-[#718076]">Event: {eventName(suggestion.relatedEventId)}</p>}
              {!!suggestion.reasoning?.length && <p className="mt-2 text-xs text-[#5E6E64]">{suggestion.reasoning[0]}</p>}
              {!isHidden && can('confirm_ai_suggestion') && <div className="mt-3 flex gap-2"><button type="button" onClick={() => stageApproval(action, `suggestion-${suggestion.id}`, suggestion.id)} className="rounded-lg bg-[#236B45] px-3 py-2 text-xs font-bold text-white">Approve</button><button type="button" onClick={() => stageApproval(action, `suggestion-${suggestion.id}`, suggestion.id)} className="rounded-lg border border-[#DDD5C2] px-3 py-2 text-xs font-bold text-[#405047]">Modify</button><button type="button" onClick={() => void respondToSuggestion(suggestion.id, 'reject')} className="rounded-lg border border-[#DDD5C2] px-3 py-2 text-xs font-bold text-[#6A7970]">Reject</button></div>}
            </div>;
          })}
          {!!upcomingConflicts.length && <div className="rounded-xl bg-[#FCF3D2]/60 p-3"><p className="flex items-center gap-2 text-xs font-bold text-[#785A14]"><AlertTriangle size={15}/> Upcoming conflicts</p>{upcomingConflicts.map((conflict, index) => <p key={index} className="mt-2 text-xs text-[#785A14]">{conflict.title} · {conflict.date}: {conflict.reason}</p>)}</div>}
          <p className="text-[11px] text-[#829087]">{tasks.length} household task(s) · {pendingSuggestions.length} pending suggestion(s)</p>
        </aside>
      </div>

      {pending && <div role="dialog" aria-modal="true" aria-labelledby="confirm-title" className="fixed inset-0 z-50 bg-black/35 p-4 grid place-items-center"><div className="w-full max-w-lg rounded-3xl bg-white p-6 shadow-xl space-y-4"><div className="flex justify-between"><div><h2 id="confirm-title" className="text-lg font-bold text-[#1E2B24]">Review before applying</h2><p className="text-xs text-[#6A7970] mt-1">Nothing changes until you confirm below.</p></div><button onClick={() => setPending(null)} aria-label="Close confirmation" className="rounded-lg p-2 hover:bg-[#FAF7EF]"><X size={18}/></button></div>
        <div className="rounded-2xl bg-[#FAF7EF] p-4"><p className="text-sm font-bold text-[#1E2B24]">{pending.action.title}</p>{pending.action.type === 'reschedule_event' && <p className="mt-1 text-xs text-[#5E6E64]">{eventName(pending.action.eventId)} · {pending.action.date} · {pending.action.startTime}–{pending.action.endTime}</p>}
          {(pending.action.type === 'assign_responsibility' || pending.action.type === 'create_task' || pending.action.type === 'create_event') && <label className="mt-3 block text-xs font-semibold text-[#405047]">Assigned to<select value={assigneeId} onChange={(event) => setAssigneeId(event.target.value)} className="mt-1 block w-full rounded-xl border border-[#DDD5C2] bg-white p-2.5 text-sm">{assignableAdults.map((member) => <option key={member.id} value={member.id}>{member.name} · {member.role}</option>)}</select></label>}
          {pending.action.type === 'reschedule_event' && !!pending.alternatives?.length && <label className="mt-3 block text-xs font-semibold text-[#405047]">Choose another valid slot<select value={alternate?.action?.startTime || pending.action.startTime} onChange={(event) => setAlternate(pending.alternatives?.find((choice) => choice.action?.startTime === event.target.value) || null)} className="mt-1 block w-full rounded-xl border border-[#DDD5C2] bg-white p-2.5 text-sm">{pending.alternatives.filter((choice) => choice.action?.type === 'reschedule_event' && choice.availabilityState !== 'Busy').map((choice, index) => <option key={`${choice.action?.startTime}-${index}`} value={choice.action?.startTime}>{choice.action?.date} · {choice.action?.startTime}–{choice.action?.endTime} · {choice.availabilityState}</option>)}</select></label>}
          {pending.action.type === 'reschedule_event' && <p className="mt-2 text-xs text-[#6A7970]">Availability: {alternate?.availabilityState || 'Review the selected recommendation'}; Unknown means no declared availability and is not treated as free.</p>}
        </div>
        <div className="flex justify-end gap-2"><button onClick={() => setPending(null)} className="rounded-xl border border-[#DDD5C2] px-4 py-2 text-sm font-semibold text-[#5E6E64]">Cancel</button><button disabled={busy || !can('confirm_ai_suggestion')} onClick={() => void confirm()} className="rounded-xl bg-[#236B45] px-4 py-2 text-sm font-bold text-white disabled:opacity-50">{busy ? 'Applying…' : 'Confirm and apply'}</button></div>
      </div></div>}
    </main>
  );
};
