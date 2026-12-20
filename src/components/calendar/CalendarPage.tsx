import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  Bell,
  Calendar as CalendarIcon,
  CalendarClock,
  ChevronLeft,
  ChevronRight,
  Clock,
  Lock,
  MapPin,
  Plus,
  Repeat,
  Trash2,
} from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { getTodayISO } from '../../data/demoData';
import { CalendarEvent } from '../../types';
import {
  addDaysISO,
  detectConflicts,
  eventOccursOnDate,
  toMinutes,
} from '../../services/coordinatorEngine';
import { MemberAvatar } from '../common/Illustrations';
import { StatusBadge } from '../common/StatusBadge';
import { QuickEventModal } from '../dashboard/QuickModals';
import { MyScheduleSection } from './MyScheduleSection';
import { formatDateForPreference, formatTimeForPreference } from '../../utils/userPreferences';
import { TaraCompanion } from '../tara/TaraExperience';

export const CalendarPage: React.FC = () => {
  const {
    visibleEvents,
    allHouseholdEvents,
    allHouseholdSchedules,
    myPersonalSchedules,
    calendarSection,
    setCalendarSection,
    members,
    accountPreferences,
    deleteEvent,
    can,
  } = useGharWise();
  const [viewMode, setViewMode] = useState<'day' | 'week' | 'month'>('week');
  const [selectedDate, setSelectedDate] = useState<string>(getTodayISO());
  const [filterMemberId, setFilterMemberId] = useState<string>('all');
  const [createOpen, setCreateOpen] = useState(false);
  const formatTime12h = (value: string) => formatTimeForPreference(value, accountPreferences.timeFormat);
  const nextEvent = visibleEvents.filter((event) => event.date >= getTodayISO()).sort((a, b) => `${a.date}${a.startTime}`.localeCompare(`${b.date}${b.startTime}`))[0];

  const filteredEvents = useMemo(() => {
    return visibleEvents.filter(
      (ev) =>
        filterMemberId === 'all' ||
        ev.memberId === filterMemberId ||
        ev.assignedToId === filterMemberId
    );
  }, [visibleEvents, filterMemberId]);

  const weekDates = useMemo(() => {
    const [y, m, d] = selectedDate.split('-').map(Number);
    const base = new Date(y, m - 1, d);
    const mondayOffset = (base.getDay() + 6) % 7;
    const monday = addDaysISO(selectedDate, -mondayOffset);
    return Array.from({ length: 7 }, (_, i) => addDaysISO(monday, i));
  }, [selectedDate]);

  const monthGrid = useMemo(() => {
    const [y, m] = selectedDate.split('-').map(Number);
    const first = new Date(y, m - 1, 1);
    const startOffset = (first.getDay() + 6) % 7;
    const daysInMonth = new Date(y, m, 0).getDate();
    const cells: Array<{ date: string | null; dayNum: number | null }> = [];
    for (let i = 0; i < startOffset; i++) cells.push({ date: null, dayNum: null });
    for (let d = 1; d <= daysInMonth; d++) {
      const iso = `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
      cells.push({ date: iso, dayNum: d });
    }
    return cells;
  }, [selectedDate]);

  const stepDate = (dir: -1 | 1) => {
    if (viewMode === 'day') setSelectedDate((d) => addDaysISO(d, dir));
    else if (viewMode === 'week') setSelectedDate((d) => addDaysISO(d, dir * 7));
    else {
      const [y, m] = selectedDate.split('-').map(Number);
      const next = new Date(y, m - 1 + dir, 1);
      setSelectedDate(
        `${next.getFullYear()}-${String(next.getMonth() + 1).padStart(2, '0')}-01`
      );
    }
  };

  const renderEventCard = (ev: CalendarEvent, occurrenceDate: string = ev.date) => {
    const owner = members.find((m) => m.id === ev.memberId);
    const assignee = members.find((m) => m.id === ev.assignedToId);
    const conflicts = detectConflicts(
      allHouseholdEvents,
      ev.memberId,
      occurrenceDate,
      ev.startTime,
      ev.endTime,
      10,
      ev.id,
      allHouseholdSchedules
    );

    return (
      <div
        key={ev.id}
        className="p-3 rounded-2xl bg-white border border-[#EAE3D2] shadow-sm hover:border-[#236B45]/40 transition-all"
        style={{ borderLeftWidth: '4px', borderLeftColor: owner?.color || '#236B45' }}
      >
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5 mb-1">
              <span className="text-[11px] font-bold text-[#5E6E64] flex items-center gap-1">
                <Clock className="h-3 w-3" />
                {formatTime12h(ev.startTime)} – {formatTime12h(ev.endTime)}
              </span>
              {ev.recurrence !== 'none' && (
                <span className="inline-flex items-center gap-0.5 text-[10px] font-semibold px-1.5 py-0.5 rounded bg-[#E6F2EA] text-[#236B45]">
                  <Repeat className="h-2.5 w-2.5" />
                  {ev.recurrence}
                </span>
              )}
              {ev.isRedacted && (
                <span className="inline-flex items-center gap-0.5 text-[10px] font-semibold px-1.5 py-0.5 rounded bg-[#F1ECE0] text-[#56635B]">
                  <Lock className="h-2.5 w-2.5" />
                  Busy only
                </span>
              )}
            </div>
            <p className="text-sm font-bold text-[#1E2B24]">{ev.title}</p>
            <div className="flex flex-wrap items-center gap-3 mt-1.5 text-[11px] text-[#6A7970]">
              {ev.location && (
                <span className="inline-flex items-center gap-1">
                  <MapPin className="h-3 w-3" />
                  {ev.location}
                </span>
              )}
              {ev.reminderMinutes > 0 && (
                <span className="inline-flex items-center gap-1 text-[#236B45]">
                  <Bell className="h-3 w-3" />
                  {ev.reminderMinutes}m prior
                </span>
              )}
              {assignee && (
                <span>
                  Assigned: <strong className="text-[#1E2B24]">{assignee.name}</strong>
                </span>
              )}
            </div>
            {conflicts.length > 0 && (
              <p className="mt-1.5 inline-flex items-center gap-1 text-[11px] font-semibold text-[#B2432F]">
                <AlertTriangle className="h-3 w-3" />
                {conflicts[0].reason}
              </p>
            )}
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <StatusBadge
              label={ev.status}
              tone={ev.status === 'Needs Driver' ? 'amber' : ev.status === 'Confirmed' ? 'green' : 'blue'}
            />
            {can('edit_any_event') && (
              <button
                onClick={() => deleteEvent(ev.id)}
                className="p-1.5 rounded-lg text-[#8D9991] hover:text-[#B2432F] hover:bg-[#FCEBE7]"
                aria-label="Delete event"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>
      </div>
    );
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold text-[#1E2B24]">Shared Family Calendar</h1>
          <p className="text-xs sm:text-sm text-[#5E6E64]">
            Member-colour coded schedules with conflict detection, recurring activities &amp; privacy controls.
          </p>
        </div>

        <TaraCompanion
          expression="curious"
          message={nextEvent ? `Coming up: ${nextEvent.title} on ${formatDateForPreference(nextEvent.date, accountPreferences.dateFormat)}.` : 'There are no upcoming visible events on your calendar.'}
          prompt={nextEvent ? `Help me plan around ${nextEvent.title}` : 'Help me plan a family event'}
          actionLabel="Plan with Tara"
        />

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-xl bg-[#F3EDE0] p-1">
            <button
              type="button"
              onClick={() => setCalendarSection('household')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-colors ${
                calendarSection === 'household'
                  ? 'bg-white text-[#236B45] shadow-sm'
                  : 'text-[#5E6E64]'
              }`}
            >
              <CalendarIcon className="h-3.5 w-3.5" />
              Household Calendar
            </button>
            <button
              type="button"
              onClick={() => setCalendarSection('my-schedule')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-colors ${
                calendarSection === 'my-schedule'
                  ? 'bg-white text-[#236B45] shadow-sm'
                  : 'text-[#5E6E64]'
              }`}
            >
              <CalendarClock className="h-3.5 w-3.5" />
              My Schedule
              <span className="px-1.5 py-0.5 rounded-full bg-[#E6F2EA] text-[#1D5C3B] text-[10px]">
                {myPersonalSchedules.length}
              </span>
            </button>
          </div>
          {calendarSection === 'household' && can('create_event') && (
            <button
              onClick={() => setCreateOpen(true)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537] shadow-sm"
            >
              <Plus className="h-4 w-4" />
              Add Event
            </button>
          )}
        </div>
      </div>

      {calendarSection === 'my-schedule' ? (
        <MyScheduleSection />
      ) : (
        <>

      {/* Controls Bar */}
      <div className="rounded-2xl bg-white border border-[#EAE3D2] p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-4 shadow-card">
        {/* View Switcher & Date Navigation */}
        <div className="flex flex-wrap items-center gap-3">
          <div className="inline-flex rounded-xl bg-[#F3EDE0] p-1">
            {(['day', 'week', 'month'] as const).map((v) => (
              <button
                key={v}
                onClick={() => setViewMode(v)}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold capitalize transition-colors ${
                  viewMode === v ? 'bg-white text-[#236B45] shadow-sm' : 'text-[#5E6E64]'
                }`}
              >
                {v}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-1.5">
            <button
              onClick={() => stepDate(-1)}
              className="p-1.5 rounded-lg border border-[#E5DEC9] hover:bg-[#FAF7EF]"
              aria-label="Previous"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
            <button
              onClick={() => setSelectedDate(getTodayISO())}
              className="px-3 py-1.5 rounded-lg border border-[#E5DEC9] text-xs font-semibold hover:bg-[#FAF7EF]"
            >
              Today
            </button>
            <button
              onClick={() => stepDate(1)}
              className="p-1.5 rounded-lg border border-[#E5DEC9] hover:bg-[#FAF7EF]"
              aria-label="Next"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
            <span className="ml-2 text-sm font-bold text-[#1E2B24]">{formatDateForPreference(selectedDate, accountPreferences.dateFormat)}</span>
          </div>
        </div>

        {/* Filter by Family Member */}
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setFilterMemberId('all')}
            className={`px-3 py-1.5 rounded-full text-xs font-semibold border transition-colors ${
              filterMemberId === 'all'
                ? 'bg-[#236B45] text-white border-[#236B45]'
                : 'bg-[#FAF7EF] text-[#4B5A51] border-[#E5DEC9]'
            }`}
          >
            All Members
          </button>
          {members.map((m) => (
            <button
              key={m.id}
              onClick={() => setFilterMemberId(m.id)}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold border transition-colors ${
                filterMemberId === m.id
                  ? 'bg-[#E6F2EA] text-[#1D5C3B] border-[#236B45]'
                  : 'bg-white text-[#4B5A51] border-[#E5DEC9]'
              }`}
            >
              <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: m.color }} />
              {m.name}
            </button>
          ))}
        </div>
      </div>

      {/* Day View */}
      {viewMode === 'day' && (
        <div className="space-y-3">
          {filteredEvents
            .filter((e) => eventOccursOnDate(e, selectedDate))
            .sort((a, b) => toMinutes(a.startTime) - toMinutes(b.startTime))
            .map((ev) => renderEventCard(ev, selectedDate))}
          {filteredEvents.filter((e) => eventOccursOnDate(e, selectedDate)).length === 0 && (
            <div className="rounded-3xl bg-white border border-[#EAE3D2] p-10 text-center text-sm text-[#6A7970]">
              <CalendarIcon className="h-8 w-8 mx-auto mb-2 text-[#85C09D]" />
              No events scheduled on {formatDateForPreference(selectedDate, accountPreferences.dateFormat)}.
            </div>
          )}
        </div>
      )}

      {/* Week View */}
      {viewMode === 'week' && (
        <div className="grid grid-cols-1 md:grid-cols-7 gap-3">
          {weekDates.map((d) => {
            const dayEvents = filteredEvents
              .filter((e) => eventOccursOnDate(e, d))
              .sort((a, b) => toMinutes(a.startTime) - toMinutes(b.startTime));
            const isToday = d === getTodayISO();
            const dt = new Date(`${d}T00:00:00`);

            return (
              <div
                key={d}
                className={`rounded-2xl border p-3 min-h-[240px] flex flex-col gap-2 ${
                  isToday ? 'bg-[#F2F8F4] border-[#236B45]/40' : 'bg-white border-[#EAE3D2]'
                }`}
              >
                <div className="flex items-center justify-between pb-2 border-b border-[#EFE9D8]">
                  <span className="text-xs font-bold text-[#5E6E64]">
                    {dt.toLocaleDateString('en-IN', { weekday: 'short' })}
                  </span>
                  <span
                    className={`h-6 w-6 rounded-full text-xs font-bold flex items-center justify-center ${
                      isToday ? 'bg-[#236B45] text-white' : 'text-[#1E2B24]'
                    }`}
                  >
                    {dt.getDate()}
                  </span>
                </div>

                {dayEvents.length === 0 ? (
                  <p className="text-[11px] text-[#98A39C] mt-4 text-center">Open</p>
                ) : (
                  dayEvents.map((ev) => {
                    const owner = members.find((m) => m.id === ev.memberId);
                    return (
                      <div
                        key={ev.id}
                        onClick={() => {
                          setSelectedDate(d);
                          setViewMode('day');
                        }}
                        className="cursor-pointer p-2 rounded-xl bg-[#FAF7EF] border border-[#E6DEC8] hover:border-[#236B45]/50 transition-colors"
                        style={{ borderLeftWidth: '3px', borderLeftColor: owner?.color || '#236B45' }}
                      >
                        <p className="text-[10px] font-bold text-[#5E6E64]">
                          {formatTime12h(ev.startTime)}
                        </p>
                        <p className="text-xs font-bold text-[#1E2B24] line-clamp-2">{ev.title}</p>
                        {ev.status === 'Needs Driver' && (
                          <span className="mt-1 inline-block text-[9px] font-bold text-[#C06232]">
                            Needs Driver
                          </span>
                        )}
                      </div>
                    );
                  })
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Month View */}
      {viewMode === 'month' && (
        <div className="rounded-3xl bg-white border border-[#EAE3D2] p-4 shadow-card overflow-x-auto">
          <div className="min-w-[640px]">
            <div className="grid grid-cols-7 gap-2 mb-2 text-center text-xs font-bold text-[#6A7970]">
              {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => (
                <div key={d}>{d}</div>
              ))}
            </div>
            <div className="grid grid-cols-7 gap-2">
              {monthGrid.map((cell, idx) => {
                if (!cell.date) {
                  return <div key={idx} className="h-24 rounded-xl bg-[#FAF7EF]/40" />;
                }
                const cellEvents = filteredEvents.filter((e) => eventOccursOnDate(e, cell.date!));
                const isToday = cell.date === getTodayISO();
                return (
                  <button
                    key={cell.date}
                    onClick={() => {
                      setSelectedDate(cell.date!);
                      setViewMode('day');
                    }}
                    className={`h-24 p-2 rounded-xl border text-left flex flex-col justify-between transition-colors ${
                      isToday
                        ? 'bg-[#E6F2EA]/50 border-[#236B45]'
                        : 'bg-[#FAF7EF]/50 border-[#EFE9D8] hover:border-[#236B45]/40'
                    }`}
                  >
                    <span className="text-xs font-bold text-[#1E2B24]">{cell.dayNum}</span>
                    <div className="space-y-1 w-full overflow-hidden">
                      {cellEvents.slice(0, 2).map((ev) => {
                        const owner = members.find((m) => m.id === ev.memberId);
                        return (
                          <div
                            key={ev.id}
                            className="px-1.5 py-0.5 rounded text-[10px] font-semibold truncate text-white"
                            style={{ backgroundColor: owner?.color || '#236B45' }}
                          >
                            {ev.title}
                          </div>
                        );
                      })}
                      {cellEvents.length > 2 && (
                        <span className="text-[10px] font-bold text-[#236B45]">
                          +{cellEvents.length - 2} more
                        </span>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {/* Member Legend */}
      <div className="flex flex-wrap items-center gap-4 text-xs text-[#5E6E64]">
        {members.map((m) => (
          <div key={m.id} className="flex items-center gap-2">
            <MemberAvatar member={m} size="sm" />
            <span className="font-semibold text-[#1E2B24]">{m.displayName}</span>
            <span className="text-[11px] opacity-75">({m.scheduleVisibility})</span>
          </div>
        ))}
      </div>

      <QuickEventModal open={createOpen} onClose={() => setCreateOpen(false)} />
        </>
      )}
    </div>
  );
};
