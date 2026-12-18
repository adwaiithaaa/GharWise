import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  CalendarPlus,
  Check,
  CheckCheck,
  Edit3,
  Inbox,
  Mail,
  MapPin,
  MessageCircle,
  RefreshCw,
  Settings,
  X,
} from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { ReviewQueueItem } from '../../types';
import { StatusBadge } from '../common/StatusBadge';

type SourceFilter = 'all' | 'gmail' | 'whatsapp';
type StatusFilter = 'all' | 'pending' | 'approved' | 'rejected';

export const InboxPage: React.FC = () => {
  const {
    reviewQueue,
    members,
    gmailStatus,
    syncingGmail,
    syncGmail,
    confirmInboxItem,
    setActiveNav,
  } = useGharWise();

  const [sourceFilter, setSourceFilter] = useState<SourceFilter>('all');
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState<{
    title: string;
    date: string;
    startTime: string;
    endTime: string;
    location: string;
    memberId: string;
  }>({
    title: '',
    date: '',
    startTime: '',
    endTime: '',
    location: '',
    memberId: '',
  });

  const filteredItems = useMemo(() => {
    return reviewQueue.filter((item) => {
      const src = (item.sourceKey || item.source).toLowerCase();
      if (sourceFilter === 'gmail' && !src.includes('gmail')) return false;
      if (sourceFilter === 'whatsapp' && !src.includes('whatsapp')) return false;
      if (statusFilter === 'pending' && item.status !== 'pending') return false;
      if (statusFilter === 'approved' && item.status !== 'approved') return false;
      if (statusFilter === 'rejected' && item.status !== 'rejected' && item.status !== 'dismissed') {
        return false;
      }
      return true;
    });
  }, [reviewQueue, sourceFilter, statusFilter]);

  const startEdit = (item: ReviewQueueItem) => {
    setEditingId(item.id);
    setEditDraft({
      title: item.extractedTitle || '',
      date: item.extractedDate || '',
      startTime: item.extractedTime || '',
      endTime: item.endTime || '',
      location: item.location || '',
      memberId: item.suggestedMemberId || '',
    });
  };

  const saveEdit = async (itemId: string) => {
    await confirmInboxItem(itemId, 'edit', editDraft);
    setEditingId(null);
  };

  const pendingCount = reviewQueue.filter((i) => i.status === 'pending').length;

  return (
    <div className="space-y-6 max-w-5xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold text-[#1E2B24]">Unified Household Inbox</h1>
          <p className="text-xs sm:text-sm text-[#5E6E64]">
            Review extracted appointments, tasks, and bills from Gmail and WhatsApp before adding them to your household.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {gmailStatus.connectionState === 'connected' && (
            <button
              onClick={syncGmail}
              disabled={syncingGmail}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537] disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncingGmail ? 'animate-spin' : ''}`} />
              {syncingGmail ? 'Syncing Gmail...' : 'Sync Gmail'}
            </button>
          )}
          <button
            onClick={() => setActiveNav('settings')}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white border border-[#DDD5C2] text-xs font-bold text-[#2F3E35] hover:bg-[#FAF7EF]"
          >
            <Settings className="h-3.5 w-3.5" />
            Connected Accounts
          </button>
        </div>
      </div>

      {/* Filters Bar */}
      <div className="rounded-2xl bg-white border border-[#EAE3D2] p-4 shadow-card flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {(
            [
              { id: 'all', label: 'All Sources' },
              { id: 'gmail', label: 'Gmail' },
              { id: 'whatsapp', label: 'WhatsApp' },
            ] as const
          ).map((f) => (
            <button
              key={f.id}
              onClick={() => setSourceFilter(f.id)}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-colors ${
                sourceFilter === f.id
                  ? 'bg-[#236B45] text-white'
                  : 'bg-[#FAF7EF] text-[#5E6E64] hover:bg-[#EFE9D8]'
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {(
            [
              { id: 'all', label: 'All Statuses' },
              { id: 'pending', label: `Pending review (${pendingCount})` },
              { id: 'approved', label: 'Approved' },
              { id: 'rejected', label: 'Rejected' },
            ] as const
          ).map((s) => (
            <button
              key={s.id}
              onClick={() => setStatusFilter(s.id)}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold border transition-colors ${
                statusFilter === s.id
                  ? 'bg-[#E6F2EA] text-[#1D5C3B] border-[#236B45]'
                  : 'bg-white text-[#5E6E64] border-[#E5DEC9]'
              }`}
            >
              {s.label}
            </button>
          ))}
        </div>
      </div>

      {/* Inbox Cards */}
      {filteredItems.length === 0 ? (
        <div className="rounded-3xl bg-white border border-[#EAE3D2] p-10 text-center space-y-3 shadow-card">
          <Inbox className="h-10 w-10 mx-auto text-[#85C09D]" />
          <h3 className="text-base font-bold text-[#1E2B24]">No items in your review queue</h3>
          <p className="text-xs text-[#6A7970] max-w-md mx-auto leading-relaxed">
            Connect your Gmail account (read-only) or link verified household WhatsApp phone numbers
            in Settings to retrieve and extract household schedules, appointments, and bill reminders.
          </p>
          <button
            onClick={() => setActiveNav('settings')}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]"
          >
            <Settings className="h-3.5 w-3.5" />
            Configure Gmail &amp; WhatsApp
          </button>
        </div>
      ) : (
        <div className="space-y-4">
          {filteredItems.map((item) => {
            const isGmail = (item.sourceKey || item.source).toLowerCase().includes('gmail');
            const suggestedMember = members.find((m) => m.id === item.suggestedMemberId);
            const isEditing = editingId === item.id;
            const confidencePct = item.confidence ? Math.round(item.confidence * 100) : null;
            const hasUncertain = (item.uncertainFields?.length || 0) > 0;

            return (
              <div
                key={item.id}
                className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-3.5"
              >
                {/* Card Top Metadata */}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold ${
                        isGmail
                          ? 'bg-[#FCECE2] text-[#B35829]'
                          : 'bg-[#E6F2EA] text-[#1D5C3B]'
                      }`}
                    >
                      {isGmail ? <Mail className="h-3.5 w-3.5" /> : <MessageCircle className="h-3.5 w-3.5" />}
                      {isGmail ? 'Gmail' : 'WhatsApp'}
                    </span>
                    <span className="text-xs font-semibold text-[#4B5A51]">{item.sender}</span>
                    {confidencePct !== null && (
                      <StatusBadge
                        label={`${confidencePct}% confidence`}
                        tone={confidencePct >= 80 ? 'green' : 'amber'}
                      />
                    )}
                    {item.processingStatus === 'unsupported_media' && (
                      <StatusBadge label="Unsupported media (OCR pending)" tone="rose" />
                    )}
                  </div>

                  <StatusBadge
                    label={item.status}
                    tone={
                      item.status === 'approved'
                        ? 'green'
                        : item.status === 'rejected' || item.status === 'dismissed'
                        ? 'rose'
                        : item.status === 'reviewed'
                        ? 'blue'
                        : 'amber'
                    }
                  />
                </div>

                {/* Original Subject / Forwarded Message */}
                <div className="rounded-2xl bg-[#FAF7EF] border border-[#EFE9D8] p-3.5 space-y-1">
                  <p className="text-xs font-bold text-[#1E2B24]">{item.subject}</p>
                  {item.rawMessage && item.rawMessage !== item.subject && (
                    <p className="text-xs text-[#5E6E64] line-clamp-2">{item.rawMessage}</p>
                  )}
                  {item.originalReference?.message_id && (
                    <p className="text-[10px] font-mono text-[#78877D]">
                      Ref ID: {item.originalReference.message_id}
                    </p>
                  )}
                </div>

                {/* Uncertain Field Alert */}
                {hasUncertain && item.status === 'pending' && (
                  <div className="flex items-start gap-2 rounded-xl bg-[#FCF3D2]/80 border border-[#EFE0A5] px-3 py-2 text-xs text-[#7D5706]">
                    <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                    <span>
                      <strong>Review uncertain fields:</strong>{' '}
                      {item.uncertainFields?.join(', ')}
                      {item.dateNote ? ` (${item.dateNote})` : ''}. Use Edit before confirming.
                    </span>
                  </div>
                )}

                {/* Extracted Fields or Inline Editor */}
                {isEditing ? (
                  <div className="rounded-2xl bg-[#F6F2E7] border border-[#DFD7C5] p-4 space-y-3">
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="block text-[11px] font-bold text-[#415047] mb-1">
                          Event / Task Title
                        </label>
                        <input
                          type="text"
                          value={editDraft.title}
                          onChange={(e) => setEditDraft({ ...editDraft, title: e.target.value })}
                          className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-xs"
                        />
                      </div>
                      <div>
                        <label className="block text-[11px] font-bold text-[#415047] mb-1">
                          Suggested Family Member
                        </label>
                        <select
                          value={editDraft.memberId}
                          onChange={(e) => setEditDraft({ ...editDraft, memberId: e.target.value })}
                          className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-xs"
                        >
                          <option value="">Unassigned</option>
                          {members.map((m) => (
                            <option key={m.id} value={m.id}>
                              {m.displayName}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                      <div>
                        <label className="block text-[11px] font-bold text-[#415047] mb-1">Date</label>
                        <input
                          type="date"
                          value={editDraft.date}
                          onChange={(e) => setEditDraft({ ...editDraft, date: e.target.value })}
                          className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-xs"
                        />
                      </div>
                      <div>
                        <label className="block text-[11px] font-bold text-[#415047] mb-1">Start</label>
                        <input
                          type="time"
                          value={editDraft.startTime}
                          onChange={(e) =>
                            setEditDraft({ ...editDraft, startTime: e.target.value })
                          }
                          className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-xs"
                        />
                      </div>
                      <div>
                        <label className="block text-[11px] font-bold text-[#415047] mb-1">End</label>
                        <input
                          type="time"
                          value={editDraft.endTime}
                          onChange={(e) => setEditDraft({ ...editDraft, endTime: e.target.value })}
                          className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-xs"
                        />
                      </div>
                      <div>
                        <label className="block text-[11px] font-bold text-[#415047] mb-1">
                          Location
                        </label>
                        <input
                          type="text"
                          value={editDraft.location}
                          onChange={(e) =>
                            setEditDraft({ ...editDraft, location: e.target.value })
                          }
                          className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-xs"
                        />
                      </div>
                    </div>
                    <div className="flex justify-end gap-2">
                      <button
                        onClick={() => setEditingId(null)}
                        className="px-3 py-1.5 rounded-xl text-xs font-semibold text-[#5E6E64]"
                      >
                        Cancel
                      </button>
                      <button
                        onClick={() => saveEdit(item.id)}
                        className="px-3.5 py-1.5 rounded-xl bg-[#236B45] text-white text-xs font-bold"
                      >
                        Save Edits
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs">
                    <div>
                      <span className="block text-[10px] font-bold uppercase text-[#78877D]">
                        Extracted Item
                      </span>
                      <span className="font-bold text-[#1E2B24]">{item.extractedTitle}</span>
                    </div>
                    <div>
                      <span className="block text-[10px] font-bold uppercase text-[#78877D]">
                        Date &amp; Time
                      </span>
                      <span className="font-semibold text-[#1E2B24]">
                        {item.extractedDate || 'Unspecified'}
                        {item.extractedTime ? ` • ${item.extractedTime}` : ' • Time unspecified'}
                      </span>
                    </div>
                    <div>
                      <span className="block text-[10px] font-bold uppercase text-[#78877D]">
                        Family Member
                      </span>
                      <span className="font-semibold text-[#236B45]">
                        {suggestedMember?.displayName || item.suggestedMemberName || 'Unassigned'}
                      </span>
                    </div>
                    <div>
                      <span className="block text-[10px] font-bold uppercase text-[#78877D]">
                        Location / Type
                      </span>
                      <span className="inline-flex items-center gap-1 text-[#4B5A51]">
                        {item.location ? (
                          <>
                            <MapPin className="h-3 w-3" /> {item.location}
                          </>
                        ) : (
                          item.eventType || item.extractedType
                        )}
                      </span>
                    </div>
                  </div>
                )}

                {/* 5 Confirmation Actions */}
                {item.status === 'pending' && !isEditing && (
                  <div className="pt-2 border-t border-[#EFE9D8] flex flex-wrap items-center gap-2">
                    <button
                      onClick={() => confirmInboxItem(item.id, 'add_to_calendar')}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]"
                    >
                      <CalendarPlus className="h-3.5 w-3.5" />
                      Add to Calendar
                    </button>
                    <button
                      onClick={() => confirmInboxItem(item.id, 'create_task')}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#E6F2EA] text-[#1D5C3B] text-xs font-bold hover:bg-[#D8EBE0]"
                    >
                      <Check className="h-3.5 w-3.5" />
                      Create Task
                    </button>
                    <button
                      onClick={() => startEdit(item)}
                      className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-xs font-semibold text-[#2F3E35] hover:bg-[#FAF7EF]"
                    >
                      <Edit3 className="h-3.5 w-3.5" />
                      Edit
                    </button>
                    <button
                      onClick={() => confirmInboxItem(item.id, 'mark_reviewed')}
                      className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-xs font-semibold text-[#5E6E64] hover:bg-[#FAF7EF]"
                    >
                      <CheckCheck className="h-3.5 w-3.5" />
                      Mark Reviewed
                    </button>
                    <button
                      onClick={() => confirmInboxItem(item.id, 'reject')}
                      className="inline-flex items-center gap-1 px-3 py-2 rounded-xl text-xs font-semibold text-[#B2432F] hover:bg-[#FCEBE7]"
                    >
                      <X className="h-3.5 w-3.5" />
                      Reject
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
