import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Bell,
  Calendar,
  CalendarClock,
  CalendarDays,
  CalendarPlus,
  Check,
  CheckSquare,
  FileText,
  FileUp,
  Lightbulb,
  Link2,
  Mail,
  MessageCircle,
  Plus,
  ShoppingBasket,
  Sparkles,
} from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import {
  detectConflicts,
  eventOccursOnDate,
  getMemberAvailabilityStatus,
  toMinutes,
} from '../../services/coordinatorEngine';
import { MemberAvatar } from '../common/Illustrations';
import { StatusBadge } from '../common/StatusBadge';
import { formatBillAmount } from '../../utils/formatBillAmount';
import { formatDateForPreference, formatTimeForPreference, getPreferredNickname } from '../../utils/userPreferences';
import { AICoordinatorCard } from './AICoordinatorCard';
import { QuickEventModal, QuickGroceryModal, QuickTaskModal } from './QuickModals';
import { DashboardTaraGreeting, getDashboardTaraTip } from './DashboardTaraGreeting';
import { getTaraLocalDate, useTaraPreferences } from '../tara/TaraExperience';
import { Tara } from '../tara';
import './DashboardHero.css';

export const DashboardPage: React.FC = () => {
  const {
    currentUser,
    currentHousehold,
    accountPreferences,
    visibleEvents,
    visiblePersonalSchedules,
    tasks,
    bills,
    members,
    groceries,
    gmailStatus,
    whatsappStatus,
    toggleTaskStatus,
    acceptTaskAssignment,
    setActiveNav,
    openMySchedule,
    can,
  } = useGharWise();
  const { preferences: taraPreferences } = useTaraPreferences(currentUser.id, currentHousehold.id);

  const [eventModalOpen, setEventModalOpen] = useState(false);
  const [taskModalOpen, setTaskModalOpen] = useState(false);
  const [groceryModalOpen, setGroceryModalOpen] = useState(false);

  const now = new Date();
  const userTimeZone = currentHousehold.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone;
  const today = getTaraLocalDate(now, userTimeZone);
  const formatTime12h = (value: string) => formatTimeForPreference(value, accountPreferences.timeFormat);
  const taraNickname = getPreferredNickname(currentUser);
  // Resolved personal nickname above for Tara greeting
  const clockParts = new Intl.DateTimeFormat('en-GB', { timeZone: userTimeZone, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(now);
  const currentHHMM = `${clockParts.find((part) => part.type === 'hour')?.value || '00'}:${clockParts.find((part) => part.type === 'minute')?.value || '00'}`;
  const formattedDate = formatDateForPreference(today, accountPreferences.dateFormat);

  const todayEvents = visibleEvents
    .filter((e) => eventOccursOnDate(e, today))
    .sort((a, b) => toMinutes(a.startTime) - toMinutes(b.startTime));

  const upcomingEvents = visibleEvents
    .filter((e) => e.date > today)
    .sort((a, b) => a.date.localeCompare(b.date))
    .slice(0, 4);
  const weekEndDate = new Date(`${today}T12:00:00`);
  weekEndDate.setDate(weekEndDate.getDate() + 7);
  const weekEnd = getTaraLocalDate(weekEndDate, userTimeZone);
  const eventsThisWeek = upcomingEvents.filter((event) => event.date <= weekEnd);
  const personalPendingTasks = tasks.filter((task) => task.status === 'Pending' && task.assignedToId === currentUser.id);
  const unassignedPendingTaskCount = tasks.filter((task) => task.status === 'Pending' && !task.assignedToId).length;
  const noVisibleEveningEvents = todayEvents.every((event) => event.endTime <= '17:00');

  const taraConflictCount = useMemo(() => {
    const pairs = new Set<string>();
    visibleEvents.filter((event) => event.memberId === currentUser.id && event.date >= today).forEach((event) => {
      detectConflicts(visibleEvents, currentUser.id, event.date, event.startTime, event.endTime, 15, event.id, visiblePersonalSchedules).forEach((conflict) => pairs.add([event.id, conflict.eventId || conflict.reason].sort().join(':')));
    });
    return pairs.size;
  }, [visibleEvents, visiblePersonalSchedules, currentUser.id, today]);
  const taraTip = getDashboardTaraTip({
    conflictCount: taraConflictCount,
    unassignedTaskCount: unassignedPendingTaskCount,
    upcomingEventTitle: eventsThisWeek[0]?.title,
    upcomingEventDate: eventsThisWeek[0] ? formatDateForPreference(eventsThisWeek[0].date, accountPreferences.dateFormat) : undefined,
    noVisibleEveningEvents,
  });

  const scheduleConflicts = useMemo(() => {
    const seen = new Set<string>();
    const list: Array<{
      id: string;
      memberName: string;
      eventTitle: string;
      date: string;
      reason: string;
    }> = [];
    for (const ev of visibleEvents) {
      if (ev.date < today) continue;
      const found = detectConflicts(
        visibleEvents,
        ev.memberId,
        ev.date,
        ev.startTime,
        ev.endTime,
        15,
        ev.id,
        visiblePersonalSchedules
      );
      for (const c of found) {
        const pairKey = [ev.id, c.eventId].sort().join(':');
        if (seen.has(pairKey)) continue;
        seen.add(pairKey);
        const member = members.find((m) => m.id === ev.memberId);
        list.push({
          id: pairKey,
          memberName: member?.name || 'Member',
          eventTitle: ev.title,
          date: ev.date,
          reason: c.reason,
        });
      }
    }
    return list;
  }, [visibleEvents, visiblePersonalSchedules, members, today]);

  const pendingTasks = useMemo(
    () => tasks.filter((t) => t.status === 'Pending'),
    [tasks]
  );

  const importantTasks = useMemo(() => {
    const priorityRank = { High: 0, Medium: 1, Low: 2 };
    return [...tasks]
      .sort((a, b) => {
        if (a.status !== b.status) return a.status === 'Pending' ? -1 : 1;
        const aOverdue = a.status === 'Pending' && a.dueDate < today ? 0 : 1;
        const bOverdue = b.status === 'Pending' && b.dueDate < today ? 0 : 1;
        if (aOverdue !== bOverdue) return aOverdue - bOverdue;
        return priorityRank[a.priority] - priorityRank[b.priority];
      })
      .slice(0, 5);
  }, [tasks, today]);

  const suggestedAssignments = useMemo(
    () => pendingTasks.filter((t) => !t.accepted),
    [pendingTasks]
  );

  const upcomingBills = useMemo(
    () =>
      bills
        .filter((b) => b.status !== 'Paid')
        .sort((a, b) => a.dueDate.localeCompare(b.dueDate)),
    [bills]
  );

  const pendingGroceries = groceries.filter((g) => !g.purchased);

  const categoryColor = (cat: string) => {
    switch (cat) {
      case 'Work':
        return 'bg-[#EFEAF8] text-[#5D4B8A]';
      case 'Class':
        return 'bg-[#E3EFF9] text-[#2F6894]';
      case 'Festival':
        return 'bg-[#FCF3D2] text-[#8F6408]';
      case 'Appointment':
        return 'bg-[#FCECE2] text-[#B35829]';
      default:
        return 'bg-[#E6F2EA] text-[#236B45]';
    }
  };

  return (
    <div className="space-y-6">
      <section
        className="dashboard-tara-hero"
        data-tara-hero="true"
        aria-labelledby="dashboard-tara-title"
      >
        <DashboardTaraGreeting
          greetingTitle={`Welcome back, ${taraNickname}!`}
          message="I've been keeping an eye on your home today. Here's a quick look at what needs your attention."
          metaLabel={`${currentHousehold.name} · ${formattedDate}`}
          heroKey={`${currentHousehold.id}:${currentUser.id}`}
          animationsEnabled={taraPreferences.animationsEnabled}
          onOpenCoordinator={() => setActiveNav('assistant')}
        >
          <div className="dashboard-tara-summary" aria-label="Household summary">
            <button type="button" onClick={() => setActiveNav('tasks')} className="dashboard-tara-stat">
              <CheckSquare aria-hidden="true" />
              <span><strong>{personalPendingTasks.length}</strong> task{personalPendingTasks.length === 1 ? '' : 's'} for you</span>
            </button>
            <button type="button" onClick={() => setActiveNav('calendar')} className="dashboard-tara-stat">
              <CalendarDays aria-hidden="true" />
              <span><strong>{eventsThisWeek.length}</strong> upcoming event{eventsThisWeek.length === 1 ? '' : 's'}</span>
            </button>
            <button type="button" onClick={() => setActiveNav('groceries')} className="dashboard-tara-stat">
              <ShoppingBasket aria-hidden="true" />
              <span><strong>{pendingGroceries.length}</strong> grocery item{pendingGroceries.length === 1 ? '' : 's'} pending</span>
            </button>
            {taraConflictCount > 0 && (
              <button type="button" onClick={() => setActiveNav('calendar')} className="dashboard-tara-stat dashboard-tara-stat-alert">
                <AlertTriangle aria-hidden="true" />
                <span><strong>{taraConflictCount}</strong> scheduling conflict{taraConflictCount === 1 ? '' : 's'}</span>
              </button>
            )}
          </div>

          <div className="dashboard-tara-quick-actions" aria-label="Quick actions">
            <button
              type="button"
              className="dashboard-tara-primary-cta"
              disabled={!can('use_ai_coordinator')}
              onClick={() => setActiveNav('assistant')}
            >
              <Sparkles aria-hidden="true" />Ask Tara anything
            </button>
            <button type="button" disabled={!can('create_event')} onClick={() => setEventModalOpen(true)}>
              <CalendarPlus aria-hidden="true" />Plan something
            </button>
            <button type="button" disabled={!can('create_task')} onClick={() => setTaskModalOpen(true)}>
              <CheckSquare aria-hidden="true" />Assign a task
            </button>
            <button type="button" disabled={!can('manage_groceries')} onClick={() => setGroceryModalOpen(true)}>
              <ShoppingBasket aria-hidden="true" />Update groceries
            </button>
            <button type="button" onClick={openMySchedule}>
              <CalendarClock aria-hidden="true" />My Schedule
            </button>
          </div>
        </DashboardTaraGreeting>
      </section>
      {/* Main 12-Column Responsive Grid */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        {/* Left/Center Primary Column */}
        <div className="xl:col-span-8 space-y-6">
          {/* AI Family Coordinator Hero */}
          <AICoordinatorCard conflictCount={scheduleConflicts.length} />

          {/* Scheduling Conflicts & Suggested Task Assignments (when active) */}
          {(scheduleConflicts.length > 0 || suggestedAssignments.length > 0) && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {scheduleConflicts.length > 0 && (
                <section className="rounded-3xl bg-[#FCEBE7]/60 border border-[#F4CBC3] p-5 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <AlertTriangle className="h-4 w-4 text-[#B2432F]" />
                      <h3 className="text-sm font-bold text-[#1E2B24]">
                        Scheduling Conflicts ({scheduleConflicts.length})
                      </h3>
                    </div>
                    <button
                      type="button"
                      onClick={() => setActiveNav('calendar')}
                      className="text-xs font-bold text-[#B2432F] hover:underline"
                    >
                      Resolve →
                    </button>
                  </div>
                  <div className="space-y-2">
                    {scheduleConflicts.slice(0, 2).map((c) => (
                      <div
                        key={c.id}
                        className="rounded-2xl bg-white border border-[#F4CBC3] p-3"
                      >
                        <p className="text-xs font-bold text-[#1E2B24]">
                          {c.memberName} • {c.eventTitle} ({c.date})
                        </p>
                        <p className="text-[11px] text-[#B2432F] mt-0.5">{c.reason}</p>
                      </div>
                    ))}
                  </div>
                </section>
              )}

              {suggestedAssignments.length > 0 && (
                <section className="rounded-3xl bg-[#FEFBF0] border border-[#EFE0A5] p-5 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <Sparkles className="h-4 w-4 text-[#8F6408]" />
                      <h3 className="text-sm font-bold text-[#1E2B24]">
                        Suggested Assignments ({suggestedAssignments.length})
                      </h3>
                    </div>
                    <button
                      type="button"
                      onClick={() => setActiveNav('tasks')}
                      className="text-xs font-bold text-[#236B45] hover:underline"
                    >
                      All Tasks →
                    </button>
                  </div>
                  <div className="space-y-2">
                    {suggestedAssignments.slice(0, 2).map((task) => {
                      const assignee = members.find((m) => m.id === task.assignedToId);
                      return (
                        <div
                          key={task.id}
                          className="rounded-2xl bg-white border border-[#EFE0A5] p-3 flex items-center justify-between gap-2"
                        >
                          <div className="min-w-0">
                            <p className="text-xs font-bold text-[#1E2B24] truncate">
                              {task.title}
                            </p>
                            <p className="text-[11px] text-[#6A7970]">
                              Suggested: <strong>{assignee?.name || 'Member'}</strong> • Due{' '}
                              {task.dueDate}
                            </p>
                          </div>
                          {assignee?.id === currentUser.id ? (
                            <button
                              type="button"
                              onClick={() => acceptTaskAssignment(task.id)}
                              className="px-2.5 py-1 rounded-xl bg-[#236B45] text-white text-[11px] font-bold hover:bg-[#1C5537] shrink-0"
                            >
                              Accept
                            </button>
                          ) : (
                            <StatusBadge label="Awaiting" tone="amber" />
                          )}
                        </div>
                      );
                    })}
                  </div>
                </section>
              )}
            </div>
          )}

          {/* Today's Schedule + My Tasks */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* Today's Schedule */}
            <section className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-4">
                  <h3 className="text-base font-bold text-[#1E2B24]">Today&apos;s Schedule</h3>
                  <button
                    onClick={() => setActiveNav('calendar')}
                    className="text-xs font-semibold text-[#5E6E64] hover:text-[#236B45]"
                  >
                    {formattedDate} →
                  </button>
                </div>

                {todayEvents.length === 0 ? (
                  <p className="text-xs text-[#6A7970] py-8 text-center">
                    No events scheduled for today.
                  </p>
                ) : (
                  <div className="space-y-2.5">
                    {todayEvents.map((ev) => {
                      const assignedMember = members.find((m) => m.id === ev.assignedToId);
                      return (
                        <div
                          key={ev.id}
                          className="flex items-center gap-3 p-2.5 rounded-2xl bg-[#FAF7EF]/70 border border-[#EFE9D8]"
                        >
                          <div className="w-20 shrink-0 text-[11px] font-semibold text-[#5E6E64] leading-tight">
                            <span>{formatTime12h(ev.startTime)}</span>
                            <span className="block text-[10px] text-[#88948D]">
                              – {formatTime12h(ev.endTime)}
                            </span>
                          </div>
                          <div className="flex-1 min-w-0">
                            <span
                              className={`inline-block px-2 py-0.5 rounded-lg text-[10px] font-bold mb-1 ${categoryColor(
                                ev.category
                              )}`}
                            >
                              {ev.category}
                            </span>
                            <p className="text-xs font-bold text-[#1E2B24] truncate">{ev.title}</p>
                            {ev.status === 'Needs Driver' ? (
                              <p className="text-[10px] font-semibold text-[#C06232]">
                                Needs driver assignment
                              </p>
                            ) : assignedMember && ev.assignedToId !== ev.memberId ? (
                              <p className="text-[10px] font-semibold text-[#236B45]">
                                Assigned: {assignedMember.name}
                              </p>
                            ) : null}
                          </div>
                          {ev.reminderMinutes > 0 && (
                            <Bell className="h-3.5 w-3.5 text-[#236B45] shrink-0" />
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {can('create_event') && (
                <button
                  onClick={() => setEventModalOpen(true)}
                  className="mt-4 w-full py-2 rounded-xl border border-dashed border-[#D3CAB5] text-xs font-semibold text-[#236B45] hover:bg-[#F2F7F3] flex items-center justify-center gap-1.5 transition-colors"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Add Event
                </button>
              )}
            </section>

            {/* Important Household Tasks */}
            <section className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-4">
                  <h3 className="text-base font-bold text-[#1E2B24]">Important Tasks</h3>
                  <button
                    onClick={() => setActiveNav('tasks')}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-[#236B45] hover:underline"
                  >
                    View All <ArrowRight className="h-3 w-3" />
                  </button>
                </div>

                <div className="space-y-2.5">
                  {importantTasks.map((task) => {
                    const assignee = members.find((m) => m.id === task.assignedToId);
                    const isOverdue = task.status === 'Pending' && task.dueDate < today;
                    return (
                      <div
                        key={task.id}
                        className="flex items-start gap-2.5 p-2.5 rounded-2xl bg-[#FAF7EF]/60 border border-[#EFE9D8]"
                      >
                        <button
                          onClick={() => toggleTaskStatus(task.id)}
                          className={`mt-0.5 h-5 w-5 rounded-md border flex items-center justify-center shrink-0 transition-colors ${
                            task.status === 'Completed'
                              ? 'bg-[#236B45] border-[#236B45] text-white'
                              : 'bg-white border-[#C9C1AE] hover:border-[#236B45]'
                          }`}
                          aria-label={`Mark ${task.title} complete`}
                        >
                          {task.status === 'Completed' && <Check className="h-3.5 w-3.5" />}
                        </button>
                        <div className="flex-1 min-w-0">
                          <p
                            className={`text-xs font-semibold leading-snug ${
                              task.status === 'Completed'
                                ? 'line-through text-[#88948D]'
                                : 'text-[#1E2B24]'
                            }`}
                          >
                            {task.title}
                          </p>
                          <div className="flex flex-wrap items-center gap-1.5 mt-1">
                            <span
                              className={`text-[10px] px-1.5 py-0.5 rounded font-bold ${
                                task.priority === 'High'
                                  ? 'bg-[#FCEBE7] text-[#B2432F]'
                                  : 'bg-[#EFE9D8] text-[#54625A]'
                              }`}
                            >
                              {task.priority}
                            </span>
                            <span className="text-[10px] px-1.5 py-0.5 rounded bg-[#EFE9D8] text-[#54625A] font-medium">
                              {task.category}
                            </span>
                            <span
                              className={`text-[10px] font-semibold ${
                                isOverdue ? 'text-[#B2432F]' : 'text-[#78877D]'
                              }`}
                            >
                              {isOverdue ? 'Overdue' : task.dueDate === today ? 'Today' : task.dueDate}
                            </span>
                          </div>
                        </div>
                        <MemberAvatar member={assignee} size="sm" />
                      </div>
                    );
                  })}
                </div>
              </div>

              {can('create_task') && (
                <button
                  onClick={() => setTaskModalOpen(true)}
                  className="mt-4 w-full py-2 rounded-xl border border-dashed border-[#D3CAB5] text-xs font-semibold text-[#236B45] hover:bg-[#F2F7F3] flex items-center justify-center gap-1.5 transition-colors"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Add Task
                </button>
              )}
            </section>
          </div>

          {/* Upcoming Bills & Deadlines + Upcoming Calendar Events + Grocery Preview */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* Upcoming Bills & Deadlines */}
            <section className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5">
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-2">
                  <FileText className="h-4 w-4 text-[#D97B48]" />
                  <h3 className="text-base font-bold text-[#1E2B24]">
                    Upcoming Bills &amp; Deadlines
                  </h3>
                </div>
                <button
                  onClick={() => setActiveNav('bills')}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-[#236B45] hover:underline"
                >
                  View Bills <ArrowRight className="h-3 w-3" />
                </button>
              </div>
              {upcomingBills.length === 0 ? (
                <p className="text-xs text-[#6A7970] py-6 text-center">
                  No upcoming unpaid bills right now.
                </p>
              ) : (
                <div className="space-y-2.5">
                  {upcomingBills.slice(0, 3).map((bill) => {
                    const isOverdue = bill.dueDate < today;
                    return (
                      <button
                        key={bill.id}
                        type="button"
                        onClick={() => setActiveNav('bills')}
                        className="w-full text-left flex items-center justify-between p-3 rounded-2xl bg-[#FAF7EF] border border-[#EFE9D8] hover:border-[#236B45]/40 transition-colors"
                      >
                        <div className="min-w-0">
                          <p className="text-xs font-bold text-[#1E2B24] truncate">{bill.title}</p>
                          <p
                            className={`text-[11px] ${
                              isOverdue ? 'font-semibold text-[#B2432F]' : 'text-[#6A7970]'
                            }`}
                          >
                            {isOverdue ? 'Overdue' : 'Due'} {bill.dueDate} • {bill.category}
                          </p>
                        </div>
                        <span className="text-xs font-extrabold text-[#1E2B24] shrink-0 ml-2">
                          {formatBillAmount(bill.amount, bill.currency)}
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
            </section>

            {/* Upcoming Calendar Events */}
            <section className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5">
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-2">
                  <Calendar className="h-4 w-4 text-[#236B45]" />
                  <h3 className="text-base font-bold text-[#1E2B24]">Upcoming Calendar Events</h3>
                </div>
                <button
                  onClick={() => setActiveNav('calendar')}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-[#236B45] hover:underline"
                >
                  Open Calendar <ArrowRight className="h-3 w-3" />
                </button>
              </div>
              {upcomingEvents.length === 0 ? (
                <p className="text-xs text-[#6A7970] py-6 text-center">
                  No upcoming events on the shared calendar.
                </p>
              ) : (
                <div className="space-y-2.5">
                  {upcomingEvents.slice(0, 3).map((ev) => (
                    <div
                      key={ev.id}
                      className="flex items-center justify-between p-3 rounded-2xl bg-[#FAF7EF] border border-[#EFE9D8]"
                    >
                      <div className="min-w-0">
                        <p className="text-xs font-bold text-[#1E2B24] truncate">{ev.title}</p>
                        <p className="text-[11px] text-[#6A7970]">
                          {formatDateForPreference(ev.date, accountPreferences.dateFormat)} • {formatTime12h(ev.startTime)}
                        </p>
                      </div>
                      <StatusBadge
                        label={ev.category}
                        tone={ev.category === 'Festival' ? 'amber' : 'blue'}
                      />
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>

          {/* Grocery List Preview */}
          <section className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5">
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-2">
                <ShoppingBasket className="h-4 w-4 text-[#236B45]" />
                <h3 className="text-base font-bold text-[#1E2B24]">Shared Grocery List</h3>
              </div>
              <button
                onClick={() => setActiveNav('groceries')}
                className="inline-flex items-center gap-1 text-xs font-semibold text-[#236B45] hover:underline"
              >
                View List <ArrowRight className="h-3 w-3" />
              </button>
            </div>
            <div className="flex flex-wrap gap-2">
              {pendingGroceries.slice(0, 5).map((item) => (
                <button
                  key={item.id}
                  onClick={() => setActiveNav('groceries')}
                  className="px-3 py-2 rounded-2xl bg-[#FAF7EF] border border-[#EAE3D2] text-left hover:border-[#236B45]/40 transition-colors"
                >
                  <span className="block text-xs font-bold text-[#1E2B24]">{item.name}</span>
                  <span className="block text-[10px] text-[#6A7970]">
                    {item.quantity}
                    {item.unit ? ` ${item.unit}` : ''}
                  </span>
                </button>
              ))}
              {pendingGroceries.length > 5 && (
                <button
                  onClick={() => setActiveNav('groceries')}
                  className="px-3 py-2 rounded-2xl bg-[#E6F2EA] text-[#236B45] text-xs font-bold"
                >
                  +{pendingGroceries.length - 5} more
                </button>
              )}
            </div>
          </section>
        </div>

        {/* Right Secondary Column */}
        <div className="xl:col-span-4 space-y-6">
          {/* Tara Tip Card (aligned beside AI Coordinator) */}
          <section className="dashboard-tara-tip-card" aria-labelledby="dashboard-tara-tip-title">
            <div className="dashboard-tara-tip-avatar">
              <Tara
                expression={taraConflictCount > 0 ? 'alert' : 'happy'}
                animation="idle"
                size="small"
                animated={taraPreferences.animationsEnabled}
              />
            </div>
            <div className="dashboard-tara-tip-body">
              <div className="dashboard-tara-tip-head">
                <Lightbulb aria-hidden="true" />
                <h2 id="dashboard-tara-tip-title">Tara tip for today</h2>
              </div>
              <p>{taraTip}</p>
            </div>
            <button
              type="button"
              onClick={() => setActiveNav('assistant')}
              aria-label="Ask Tara about today's tip"
            >
              <ArrowRight aria-hidden="true" />
            </button>
          </section>
          {/* Family Availability */}
          <section className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-base font-bold text-[#1E2B24]">Our Family</h3>
              <div className="flex items-center gap-3">
                <button
                  onClick={openMySchedule}
                  className="inline-flex items-center gap-1 text-xs font-bold text-[#236B45] hover:underline"
                >
                  <CalendarClock className="h-3.5 w-3.5" />
                  My Schedule
                </button>
                <button
                  onClick={() => setActiveNav('family')}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-[#5E6E64] hover:text-[#236B45]"
                >
                  View All <ArrowRight className="h-3 w-3" />
                </button>
              </div>
            </div>
            <div className="space-y-3">
              {members.map((m) => {
                const avail = getMemberAvailabilityStatus(
                  m,
                  visibleEvents,
                  visiblePersonalSchedules,
                  today,
                  currentHHMM
                );
                const tone =
                  avail.status === 'Available'
                    ? 'green'
                    : avail.status === 'Busy'
                    ? 'rose'
                    : 'neutral';

                return (
                  <div
                    key={m.id}
                    className="flex items-center justify-between gap-3 p-2.5 rounded-2xl bg-[#FAF7EF]/70 border border-[#EFE9D8]"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <MemberAvatar member={m} />
                      <div className="min-w-0">
                        <p className="text-xs font-bold text-[#1E2B24] truncate">{m.name}</p>
                        <p className="text-[11px] text-[#6A7970] truncate">{avail.detail}</p>
                      </div>
                    </div>
                    <StatusBadge label={avail.status} tone={tone} dot />
                  </div>
                );
              })}
            </div>
          </section>

          {/* Connected Accounts Summary */}
          <section className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5">
            <div className="flex items-center justify-between mb-3.5">
              <div className="flex items-center gap-2">
                <Link2 className="h-4 w-4 text-[#236B45]" />
                <h3 className="text-base font-bold text-[#1E2B24]">Connected Accounts</h3>
              </div>
              <button
                onClick={() => setActiveNav('settings')}
                className="inline-flex items-center gap-1 text-xs font-semibold text-[#236B45] hover:underline"
              >
                Manage <ArrowRight className="h-3 w-3" />
              </button>
            </div>
            <div className="space-y-2.5">
              {[
                {
                  id: 'gmail-card',
                  provider: 'Gmail',
                  subtitle: gmailStatus.accountEmail || 'Read-only OAuth (not connected)',
                  state: gmailStatus.connectionState,
                },
                {
                  id: 'wa-card',
                  provider: 'WhatsApp Business',
                  subtitle: whatsappStatus.configured
                    ? `${whatsappStatus.verifiedMemberPhones.length} verified member(s)`
                    : 'Cloud API webhook (not configured)',
                  state: whatsappStatus.connectionState,
                },
              ].map((intg) => (
                <div
                  key={intg.id}
                  className="flex items-center justify-between gap-2 p-3 rounded-2xl bg-[#FAF7EF] border border-[#EFE9D8]"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <div className="h-8 w-8 rounded-xl bg-white border border-[#EAE3D2] flex items-center justify-center shrink-0">
                      {intg.provider === 'Gmail' ? (
                        <Mail className="h-4 w-4 text-[#D97B48]" />
                      ) : (
                        <MessageCircle className="h-4 w-4 text-[#236B45]" />
                      )}
                    </div>
                    <div className="min-w-0">
                      <p className="text-xs font-bold text-[#1E2B24]">{intg.provider}</p>
                      <p className="text-[10px] text-[#6A7970] truncate">{intg.subtitle}</p>
                    </div>
                  </div>
                  <StatusBadge
                    label={
                      intg.state === 'connected'
                        ? 'Connected'
                        : intg.state === 'needs_attention'
                        ? 'Needs attention'
                        : 'Disconnected'
                    }
                    tone={
                      intg.state === 'connected'
                        ? 'green'
                        : intg.state === 'needs_attention'
                        ? 'amber'
                        : 'neutral'
                    }
                  />
                </div>
              ))}
            </div>
          </section>

          {/* Quick Actions */}
          <section className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5">
            <h3 className="text-base font-bold text-[#1E2B24] mb-3.5">Quick Actions</h3>
            <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-2 gap-2.5">
              <button
                onClick={() => setEventModalOpen(true)}
                className="flex flex-col items-center justify-center gap-1.5 p-3 rounded-2xl bg-[#FAF7EF] border border-[#EAE3D2] hover:border-[#236B45]/40 transition-colors"
              >
                <CalendarPlus className="h-4 w-4 text-[#D97B48]" />
                <span className="text-xs font-semibold text-[#1E2B24]">Add Event</span>
              </button>
              <button
                onClick={() => setTaskModalOpen(true)}
                className="flex flex-col items-center justify-center gap-1.5 p-3 rounded-2xl bg-[#FAF7EF] border border-[#EAE3D2] hover:border-[#236B45]/40 transition-colors"
              >
                <CheckSquare className="h-4 w-4 text-[#236B45]" />
                <span className="text-xs font-semibold text-[#1E2B24]">Add Task</span>
              </button>
              <button
                onClick={() => setGroceryModalOpen(true)}
                className="flex flex-col items-center justify-center gap-1.5 p-3 rounded-2xl bg-[#FAF7EF] border border-[#EAE3D2] hover:border-[#236B45]/40 transition-colors"
              >
                <ShoppingBasket className="h-4 w-4 text-[#D6A128]" />
                <span className="text-xs font-semibold text-[#1E2B24]">Add Grocery</span>
              </button>
              <button
                onClick={() => setActiveNav('bills')}
                className="flex flex-col items-center justify-center gap-1.5 p-3 rounded-2xl bg-[#FAF7EF] border border-[#EAE3D2] hover:border-[#236B45]/40 transition-colors"
              >
                <FileUp className="h-4 w-4 text-[#4A8BB8]" />
                <span className="text-xs font-semibold text-[#1E2B24]">Upload Bill</span>
              </button>
              <button
                onClick={openMySchedule}
                className="col-span-2 sm:col-span-1 xl:col-span-2 flex items-center justify-center gap-2 p-3 rounded-2xl bg-[#FAF7EF] border border-[#C6DFCD] text-[#1D5C3B] hover:bg-[#F2F8F4] transition-colors"
              >
                <CalendarClock className="h-4 w-4 text-[#236B45]" />
                <span className="text-xs font-bold">My Schedule &amp; Availability</span>
              </button>
              <button
                onClick={() => setActiveNav('assistant')}
                className="col-span-2 sm:col-span-1 xl:col-span-2 flex items-center justify-center gap-2 p-3 rounded-2xl bg-[#236B45] text-white hover:bg-[#1C5537] transition-colors shadow-sm"
              >
                <Sparkles className="h-4 w-4" />
                <span className="text-xs font-bold">Ask AI Coordinator</span>
              </button>
            </div>
          </section>
        </div>
      </div>

      <QuickEventModal open={eventModalOpen} onClose={() => setEventModalOpen(false)} />
      <QuickTaskModal open={taskModalOpen} onClose={() => setTaskModalOpen(false)} />
      <QuickGroceryModal open={groceryModalOpen} onClose={() => setGroceryModalOpen(false)} />
    </div>
  );
};
