import React, { useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  BrainCircuit,
  CalendarClock,
  Car,
  Check,
  ChevronDown,
  ChevronUp,
  Edit3,
  Send,
  Sparkles,
  X,
} from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { CoordinatorActionResponse } from '../../types';
import { StatusBadge } from '../common/StatusBadge';
import { Tara } from '../tara';
import { useTaraPreferences } from '../tara/TaraExperience';

export const AICoordinatorCard: React.FC<{
  conflictCount?: number;
}> = ({ conflictCount = 0 }) => {
  const {
    suggestions,
    members,
    currentUser,
    currentHousehold,
    respondToSuggestion,
    scanCoordinatorSuggestions,
    askCoordinator,
    commitCoordinatorAction,
    setActiveNav,
    can,
  } = useGharWise();
  const { preferences: taraPreferences } = useTaraPreferences(currentUser.id, currentHousehold.id);

  const [showReasoning, setShowReasoning] = useState(false);
  const [modifyingId, setModifyingId] = useState<string | null>(null);
  const [selectedOverrideId, setSelectedOverrideId] = useState<string>('');
  const [quickPrompt, setQuickPrompt] = useState('');
  const [liveResponse, setLiveResponse] = useState<CoordinatorActionResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [scanLoading, setScanLoading] = useState(false);

  const pendingSuggestions = suggestions.filter((s) => s.status === 'pending');
  const pendingSuggestion = pendingSuggestions[0];
  const adultMembers = members.filter((m) => m.role !== 'Child');
  const recommendedMember = members.find(
    (m) => m.id === pendingSuggestion?.recommendedMemberId
  );

  const handleQuickAsk = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!quickPrompt.trim()) return;
    setLoading(true);
    try {
      const res = await askCoordinator(quickPrompt.trim());
      setLiveResponse(res);
    } catch {
      // Toast already surfaced by GharWiseContext
    } finally {
      setLoading(false);
    }
  };

  return (
    <section
      aria-label="AI Family Coordinator"
      className="rounded-3xl bg-[#E7F2EA] border border-[#C6DFCD] shadow-card p-5 sm:p-6 relative overflow-hidden"
    >
      <div className="flex flex-col gap-4">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-xl bg-[#236B45] text-white flex items-center justify-center shadow-sm">
              <Sparkles className="h-4.5 w-4.5" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base sm:text-lg font-bold text-[#143B26]">
                  Talk to Tara, your AI Coordinator ✨
                </h2>
                {pendingSuggestions.length > 0 ? (
                  <StatusBadge
                    label={`${pendingSuggestions.length} Pending Decision${
                      pendingSuggestions.length > 1 ? 's' : ''
                    }`}
                    tone="amber"
                    dot
                  />
                ) : (
                  <StatusBadge label="Confirmation Required" tone="green" />
                )}
                {conflictCount > 0 && (
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-[#FCEBE7] text-[#B2432F] border border-[#F4CBC3]">
                    <AlertTriangle className="h-3 w-3" />
                    {conflictCount} Conflict{conflictCount > 1 ? 's' : ''}
                  </span>
                )}
              </div>
              <p className="text-xs text-[#3C5C49]">
                Connects household schedules, tasks, groceries &amp; bills — confirms before assigning.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setActiveNav('assistant')}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white border border-[#C6DFCD] text-xs font-bold text-[#1D5C3B] hover:bg-[#F2F8F4] transition-colors shrink-0"
          >
            Open AI Coordinator
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            disabled={scanLoading || !can('use_ai_coordinator')}
            onClick={async () => { setScanLoading(true); try { await scanCoordinatorSuggestions(); } finally { setScanLoading(false); } }}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white border border-[#C6DFCD] text-xs font-bold text-[#1D5C3B] disabled:opacity-50"
          >
            {scanLoading ? 'Refreshing…' : 'Refresh attention'}
          </button>
        </div>

        {/* Active Proactive Suggestion */}
        {pendingSuggestion ? (
          <div className="rounded-2xl bg-white/95 border border-[#D4E6D9] p-4 sm:p-5 shadow-sm">
            <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
              <div className="flex items-start gap-3.5">
                <div className="mt-0.5 h-10 w-10 rounded-xl bg-[#E6F2EA] text-[#236B45] flex items-center justify-center shrink-0">
                  <Car className="h-5 w-5" />
                </div>
                <div className="space-y-1">
                  <p className="text-xs font-semibold uppercase tracking-wider text-[#236B45]">
                    Proactive Schedule Match
                  </p>
                  <p className="text-sm sm:text-base font-semibold text-[#1E2B24] leading-snug">
                    {pendingSuggestion.summary}
                  </p>
                </div>
              </div>

              {/* Action Controls */}
              <div className="flex flex-wrap items-center gap-2 shrink-0">
                <button
                  disabled={!can('confirm_ai_suggestion')}
                  onClick={() => respondToSuggestion(pendingSuggestion.id, 'accept')}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537] disabled:opacity-45 transition-colors shadow-sm"
                >
                  <Check className="h-3.5 w-3.5" />
                  Assign to {recommendedMember?.name || 'Member'}
                </button>

                <button
                  disabled={!can('confirm_ai_suggestion')}
                  onClick={() => {
                    setModifyingId(modifyingId === pendingSuggestion.id ? null : pendingSuggestion.id);
                    setSelectedOverrideId(
                      adultMembers.find((m) => m.id !== pendingSuggestion.recommendedMemberId)?.id ||
                        pendingSuggestion.recommendedMemberId
                    );
                  }}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#FAF7EF] border border-[#DDD5C2] text-[#2E3C34] text-xs font-semibold hover:bg-[#F1EAD9] disabled:opacity-45 transition-colors"
                >
                  <Edit3 className="h-3.5 w-3.5" />
                  Modify
                </button>

                <button
                  onClick={() => setShowReasoning((v) => !v)}
                  className="inline-flex items-center gap-1 px-3 py-2 rounded-xl bg-white border border-[#D4E6D9] text-[#236B45] text-xs font-semibold hover:bg-[#F2F8F4] transition-colors"
                >
                  <BrainCircuit className="h-3.5 w-3.5" />
                  Reasoning
                  {showReasoning ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                </button>

                <button
                  disabled={!can('confirm_ai_suggestion')}
                  onClick={() => respondToSuggestion(pendingSuggestion.id, 'reject')}
                  className="p-2 rounded-xl text-[#7A877F] hover:text-[#B2432F] hover:bg-[#FCEBE7] transition-colors"
                  title="Dismiss suggestion"
                  aria-label="Reject suggestion"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>

            {/* Modify Assignment Inline Panel */}
            {modifyingId === pendingSuggestion.id && (
              <div className="mt-4 pt-3.5 border-t border-[#EFE9D8] flex flex-wrap items-center gap-3">
                <label className="text-xs font-semibold text-[#415047]">
                  Reassign responsibility to:
                </label>
                <select
                  value={selectedOverrideId}
                  onChange={(e) => setSelectedOverrideId(e.target.value)}
                  className="px-3 py-1.5 rounded-xl border border-[#DDD5C2] bg-[#FAF7EF] text-xs font-semibold text-[#1E2B24]"
                >
                  {adultMembers.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.displayName} ({m.role})
                    </option>
                  ))}
                </select>
                <button
                  onClick={() => {
                    respondToSuggestion(pendingSuggestion.id, 'modify', selectedOverrideId);
                    setModifyingId(null);
                  }}
                  className="px-3.5 py-1.5 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]"
                >
                  Confirm Modified Assignment
                </button>
              </div>
            )}

            {/* View Reasoning Panel */}
            {showReasoning && (
              <div className="mt-4 pt-3.5 border-t border-[#EFE9D8] bg-[#FAF7EF]/80 rounded-xl p-3.5">
                <p className="text-[11px] font-bold uppercase tracking-wider text-[#236B45] mb-2">
                  Schedule &amp; Conflict Reasoning
                </p>
                <ul className="space-y-1.5">
                  {pendingSuggestion.reasoning.map((step, i) => (
                    <li key={i} className="flex items-start gap-2 text-xs text-[#3C4B42]">
                      <span className="mt-1 h-1.5 w-1.5 rounded-full bg-[#236B45] shrink-0" />
                      <span>{step}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        ) : (
          <div className="rounded-2xl bg-white/90 border border-[#D4E6D9] px-4 py-3.5 flex items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <CalendarClock className="h-5 w-5 text-[#236B45]" />
              <p className="text-xs sm:text-sm font-medium text-[#2F3E35]">
                All current coordination suggestions are resolved. Describe a schedule change below to get a fresh recommendation.
              </p>
            </div>
          </div>
        )}

        {/* Natural Language Quick Coordinator Bar */}
        <form onSubmit={handleQuickAsk} className="flex flex-col sm:flex-row gap-2">
          <input
            type="text"
            value={quickPrompt}
            onChange={(e) => setQuickPrompt(e.target.value)}
            placeholder="Ask Tara a question or tell her what you need..."
            className="flex-1 px-4 py-2.5 rounded-xl bg-white/95 border border-[#C6DFCD] text-xs sm:text-sm text-[#1E2B24] placeholder:text-[#7D8C83] focus:outline-none focus:ring-2 focus:ring-[#236B45]/25"
          />
          <button
            type="submit"
            disabled={loading || !quickPrompt.trim()}
            className="inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-xl bg-[#1C5537] text-white text-xs font-bold hover:bg-[#16432C] disabled:opacity-50 transition-colors shrink-0"
          >
            <Send className="h-3.5 w-3.5" />
            {loading ? 'Checking...' : 'Coordinate'}
          </button>
        </form>

        {loading && (
          <div role="status" className="rounded-2xl bg-white/95 border border-[#C6DFCD] px-4 py-3 flex items-center gap-3">
            <Tara expression="thinking" animation="idle" size="small" animated={taraPreferences.animationsEnabled} />
            <p className="text-xs sm:text-sm font-semibold text-[#1D5C3B]">
              Tara is checking household schedules and availability…
            </p>
          </div>
        )}

        {/* Live Structured Response Preview */}
        {liveResponse && (
          <div className="rounded-2xl bg-white border border-[#C6DFCD] p-4 space-y-2.5">
            <div className="flex items-start justify-between gap-3">
              <div>
                <span className="text-[10px] font-bold uppercase tracking-wider text-[#236B45]">
                  Structured Output ({liveResponse.engine === 'google-gemini' ? 'Gemini + schedule checks' : liveResponse.engine === 'amazon-bedrock' ? 'Amazon Bedrock' : 'Deterministic Engine'})
                </span>
                <p className="text-sm font-semibold text-[#1E2B24] mt-0.5">{liveResponse.reply}</p>
              </div>
              <button
                onClick={() => setLiveResponse(null)}
                className="p-1 rounded-lg text-[#78877D] hover:bg-[#F3EDE0]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
            <ul className="space-y-1 text-xs text-[#4F5E55]">
              {liveResponse.reasoning.map((r, i) => (
                <li key={i}>• {r}</li>
              ))}
            </ul>
            {liveResponse.proposedAction && can('confirm_ai_suggestion') && (
              <div className="pt-1 flex items-center gap-2">
                <button
                  onClick={() => {
                    commitCoordinatorAction(liveResponse.proposedAction!);
                    setLiveResponse(null);
                    setQuickPrompt('');
                  }}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]"
                >
                  <Check className="h-3.5 w-3.5" />
                  Confirm &amp; Apply
                </button>
                <button
                  onClick={() => setLiveResponse(null)}
                  className="px-3 py-1.5 rounded-xl border border-[#DDD5C2] text-xs font-semibold text-[#5E6E64]"
                >
                  Cancel
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
};
