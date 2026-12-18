import React, { useState } from 'react';
import {
  ArrowRight,
  Bell,
  CalendarPlus,
  Check,
  CheckSquare,
  ChevronRight,
  FileUp,
  Link2,
  Mail,
  MessageCircle,
  PartyPopper,
  Plus,
  ShoppingBasket,
  Sparkles,
} from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { getTodayISO } from '../../data/demoData';
import { formatTime12h, getMemberAvailabilityStatus, toMinutes } from '../../services/coordinatorEngine';
import { MemberAvatar, WarmHomeBannerIllustration } from '../common/Illustrations';
import { StatusBadge } from '../common/StatusBadge';
import { AICoordinatorCard } from './AICoordinatorCard';
import { QuickEventModal, QuickGroceryModal, QuickTaskModal } from './QuickModals';

export const DashboardPage: React.FC = () => {
  const {
    currentUser,
    currentHousehold,
    visibleEvents,
    tasks,
    members,
    groceries,
    festivePlans,
    gmailStatus,
    whatsappStatus,
    toggleTaskStatus,
    setActiveNav,
    can,
  } = useGharWise();

  const [eventModalOpen, setEventModalOpen] = useState(false);
  const [taskModalOpen, setTaskModalOpen] = useState(false);
  const [groceryModalOpen, setGroceryModalOpen] = useState(false);

  const today = getTodayISO();
  const now = new Date();
  const hour = now.getHours();
  const greeting = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
  const currentHHMM = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
  const formattedDate = now.toLocaleDateString('en-IN', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  });

  const todayEvents = visibleEvents
    .filter((e) => e.date === today)
    .sort((a, b) => toMinutes(a.startTime) - toMinutes(b.startTime));

  const upcomingEvents = visibleEvents
    .filter((e) => e.date > today)
    .sort((a, b) => a.date.localeCompare(b.date))
    .slice(0, 3);

  const displayTasks = tasks.slice(0, 5);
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
      {/* Greeting Header */}
      <div className="flex items-center justify-between gap-4 rounded-3xl bg-[#FAF7EF] pt-1">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-[#236B45]">
            {currentHousehold.name} • {now.toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}
          </p>
          <h1 className="text-2xl sm:text-3xl font-extrabold text-[#1E2B24] tracking-tight mt-1">
            {greeting}, {currentUser?.name}!
          </h1>
          <p className="text-sm text-[#5D6C63] mt-0.5">
            Here&apos;s what&apos;s happening at home today.
          </p>
        </div>
        <WarmHomeBannerIllustration />
      </div>

      {/* Main 12-Column Responsive Grid */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        {/* Left/Center Primary Column */}
        <div className="xl:col-span-8 space-y-6">
          {/* AI Family Coordinator Hero */}
          <AICoordinatorCard />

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

            {/* My Tasks */}
            <section className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-4">
                  <h3 className="text-base font-bold text-[#1E2B24]">My Tasks</h3>
                  <button
                    onClick={() => setActiveNav('tasks')}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-[#236B45] hover:underline"
                  >
                    View All <ArrowRight className="h-3 w-3" />
                  </button>
                </div>

                <div className="space-y-2.5">
                  {displayTasks.map((task) => {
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

          {/* Upcoming Events & Grocery List Preview */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* Upcoming Events */}
            <section className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5">
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-2">
                  <PartyPopper className="h-4 w-4 text-[#D97B48]" />
                  <h3 className="text-base font-bold text-[#1E2B24]">Upcoming Events</h3>
                </div>
                <button
                  onClick={() => setActiveNav('events')}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-[#236B45] hover:underline"
                >
                  View All <ArrowRight className="h-3 w-3" />
                </button>
              </div>
              <div className="space-y-2.5">
                {festivePlans.slice(0, 1).map((plan) => (
                  <button
                    key={plan.id}
                    onClick={() => setActiveNav('events')}
                    className="w-full text-left flex items-center justify-between p-3 rounded-2xl bg-[#FEFBF0] border border-[#F2E6BE] hover:border-[#D6A128] transition-colors"
                  >
                    <div>
                      <p className="text-xs font-bold text-[#1E2B24]">{plan.title}</p>
                      <p className="text-[11px] text-[#6A7970]">
                        {plan.date} • {plan.guests} guests
                      </p>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <StatusBadge
                        label={`${plan.checklist.filter((c) => c.completed).length}/${plan.checklist.length} prep`}
                        tone="amber"
                      />
                      <ChevronRight className="h-4 w-4 text-[#78877D]" />
                    </div>
                  </button>
                ))}
                {upcomingEvents.map((ev) => (
                  <div
                    key={ev.id}
                    className="flex items-center justify-between p-3 rounded-2xl bg-[#FAF7EF] border border-[#EFE9D8]"
                  >
                    <div>
                      <p className="text-xs font-bold text-[#1E2B24]">{ev.title}</p>
                      <p className="text-[11px] text-[#6A7970]">
                        {ev.date} • {formatTime12h(ev.startTime)}
                      </p>
                    </div>
                    <StatusBadge label={ev.category} tone="blue" />
                  </div>
                ))}
              </div>
            </section>

            {/* Grocery List Preview */}
            <section className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5">
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-2">
                  <ShoppingBasket className="h-4 w-4 text-[#236B45]" />
                  <h3 className="text-base font-bold text-[#1E2B24]">Grocery List</h3>
                </div>
                <button
                  onClick={() => setActiveNav('groceries')}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-[#236B45] hover:underline"
                >
                  View List <ArrowRight className="h-3 w-3" />
                </button>
              </div>
              <div className="flex flex-wrap gap-2">
                {pendingGroceries.slice(0, 4).map((item) => (
                  <button
                    key={item.id}
                    onClick={() => setActiveNav('groceries')}
                    className="px-3 py-2 rounded-2xl bg-[#FAF7EF] border border-[#EAE3D2] text-left hover:border-[#236B45]/40 transition-colors"
                  >
                    <span className="block text-xs font-bold text-[#1E2B24]">{item.name}</span>
                    <span className="block text-[10px] text-[#6A7970]">{item.quantity}</span>
                  </button>
                ))}
                {pendingGroceries.length > 4 && (
                  <button
                    onClick={() => setActiveNav('groceries')}
                    className="px-3 py-2 rounded-2xl bg-[#E6F2EA] text-[#236B45] text-xs font-bold"
                  >
                    +{pendingGroceries.length - 4} more
                  </button>
                )}
              </div>
            </section>
          </div>
        </div>

        {/* Right Secondary Column */}
        <div className="xl:col-span-4 space-y-6">
          {/* Family Availability */}
          <section className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-base font-bold text-[#1E2B24]">Our Family</h3>
              <button
                onClick={() => setActiveNav('family')}
                className="inline-flex items-center gap-1 text-xs font-semibold text-[#236B45] hover:underline"
              >
                View All <ArrowRight className="h-3 w-3" />
              </button>
            </div>
            <div className="space-y-3">
              {members.map((m) => {
                const avail = getMemberAvailabilityStatus(m, visibleEvents, today, currentHHMM);
                const tone =
                  avail.status === 'Available'
                    ? 'green'
                    : avail.status === 'Busy'
                    ? 'rose'
                    : avail.status === 'Class'
                    ? 'blue'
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
                    <StatusBadge label={avail.status} tone={tone} />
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
                onClick={() => setActiveNav('assistant')}
                className="col-span-2 sm:col-span-1 xl:col-span-2 flex items-center justify-center gap-2 p-3 rounded-2xl bg-[#E6F2EA] text-[#1D5C3B] hover:bg-[#D8EBE0] transition-colors"
              >
                <Sparkles className="h-4 w-4" />
                <span className="text-xs font-bold">Ask AI Assistant</span>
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
