import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  Clock,
  Edit3,
  Lock,
  Moon,
  Plus,
  Repeat,
  Search,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { getTodayISO } from '../../data/demoData';
import {
  addDaysISO,
  buildHouseholdAvailabilityOverview,
  detectConflicts,
  getMemberAvailabilityStatus,
  toHHMM,
  toMinutes,
  WEEKDAYS,
} from '../../services/coordinatorEngine';
import {
  HouseholdAvailabilityOverview,
  PersonalScheduleCategory,
  PersonalScheduleEntry,
  ScheduleEntryType,
  ScheduleVisibility,
  WeekdayCode,
} from '../../types';
import { MemberAvatar } from '../common/Illustrations';
import { StatusBadge } from '../common/StatusBadge';
import { formatDateForPreference, formatTimeForPreference } from '../../utils/userPreferences';

const CATEGORIES: PersonalScheduleCategory[] = ['College', 'Work', 'Classes', 'Personal', 'Other'];

const WEEKDAY_LABELS: Record<WeekdayCode, string> = {
  mon: 'Mon',
  tue: 'Tue',
  wed: 'Wed',
  thu: 'Thu',
  fri: 'Fri',
  sat: 'Sat',
  sun: 'Sun',
};

const CATEGORY_COLORS: Record<PersonalScheduleCategory, string> = {
  College: 'bg-[#E3EFF9] text-[#2F6894]',
  Work: 'bg-[#EFEAF8] text-[#5D4B8A]',
  Classes: 'bg-[#FCF3D2] text-[#8F6408]',
  Personal: 'bg-[#E6F2EA] text-[#236B45]',
  Other: 'bg-[#F1ECE0] text-[#56635B]',
};

export const MyScheduleSection: React.FC = () => {
  const {
    isApiMode,
    currentUser,
    accountPreferences,
    members,
    allHouseholdEvents,
    visibleEvents,
    allHouseholdSchedules,
    visiblePersonalSchedules,
    myPersonalSchedules,
    addPersonalSchedule,
    updatePersonalSchedule,
    deletePersonalSchedule,
    queryAvailabilityOverview,
  } = useGharWise();

  const today = getTodayISO();
  const formatTime12h = (value: string) => formatTimeForPreference(value, accountPreferences.timeFormat);
  const now = new Date();
  const currentHHMM = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
  const defaultQueryEnd =
    toMinutes(currentHHMM) + 60 >= 1440 ? '23:59' : toHHMM(toMinutes(currentHHMM) + 60);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [title, setTitle] = useState('');
  const [category, setCategory] = useState<PersonalScheduleCategory>('Work');
  const [entryType, setEntryType] = useState<ScheduleEntryType>('busy');
  const [date, setDate] = useState(today);
  const [startTime, setStartTime] = useState('09:00');
  const [endTime, setEndTime] = useState('17:00');
  const [isRecurring, setIsRecurring] = useState(false);
  const [weekdays, setWeekdays] = useState<WeekdayCode[]>(['mon', 'tue', 'wed', 'thu', 'fri']);
  const [startDate, setStartDate] = useState(today);
  const [endDate, setEndDate] = useState('');
  const [visibility, setVisibility] = useState<ScheduleVisibility>('full');
  const [notes, setNotes] = useState('');
  const [filterType, setFilterType] = useState<'all' | 'busy' | 'available'>('all');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  // Queried Time Window state for Household Availability Overview
  const [queryDate, setQueryDate] = useState(today);
  const [queryStartTime, setQueryStartTime] = useState(currentHHMM);
  const [queryEndTime, setQueryEndTime] = useState(
    defaultQueryEnd === currentHHMM ? '23:59' : defaultQueryEnd
  );
  const [apiOverview, setApiOverview] = useState<HouseholdAvailabilityOverview | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(false);

  const isQueryValid = Boolean(queryDate && queryStartTime && queryEndTime && queryStartTime !== queryEndTime);

  const localOverview = useMemo(() => {
    if (!isQueryValid) return null;
    return buildHouseholdAvailabilityOverview(
      members,
      visibleEvents,
      visiblePersonalSchedules,
      queryDate,
      queryStartTime,
      queryEndTime,
      0
    );
  }, [
    isQueryValid,
    members,
    queryDate,
    queryEndTime,
    queryStartTime,
    visibleEvents,
    visiblePersonalSchedules,
  ]);

  useEffect(() => {
    if (!isApiMode || !isQueryValid) {
      setApiOverview(null);
      return;
    }
    let cancelled = false;
    setOverviewLoading(true);
    queryAvailabilityOverview(queryDate, queryStartTime, queryEndTime)
      .then((res) => {
        if (!cancelled && res) setApiOverview(res);
      })
      .finally(() => {
        if (!cancelled) setOverviewLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [
    isApiMode,
    isQueryValid,
    queryAvailabilityOverview,
    queryDate,
    queryEndTime,
    queryStartTime,
    visiblePersonalSchedules,
    visibleEvents,
  ]);

  const overview = (isApiMode && apiOverview) ? apiOverview : localOverview;

  const isOvernight = Boolean(startTime && endTime && endTime < startTime);

  const liveConflicts = useMemo(() => {
    if (!currentUser?.id || !startTime || !endTime || startTime === endTime) return [];
    const checkDate = isRecurring ? startDate || today : date || today;
    return detectConflicts(
      allHouseholdEvents,
      currentUser.id,
      checkDate,
      startTime,
      endTime,
      0,
      undefined,
      allHouseholdSchedules,
      editingId || undefined
    );
  }, [
    allHouseholdEvents,
    allHouseholdSchedules,
    currentUser?.id,
    date,
    editingId,
    endTime,
    isRecurring,
    startDate,
    startTime,
    today,
  ]);

  const resetForm = () => {
    setEditingId(null);
    setTitle('');
    setCategory('Work');
    setEntryType('busy');
    setDate(today);
    setStartTime('09:00');
    setEndTime('17:00');
    setIsRecurring(false);
    setWeekdays(['mon', 'tue', 'wed', 'thu', 'fri']);
    setStartDate(today);
    setEndDate('');
    setVisibility('full');
    setNotes('');
    setError('');
  };

  const startEdit = (entry: PersonalScheduleEntry) => {
    setEditingId(entry.id);
    setTitle(entry.title);
    setCategory(entry.category);
    setEntryType(entry.entryType);
    setDate(entry.date || entry.startDate || today);
    setStartTime(entry.startTime);
    setEndTime(entry.endTime);
    setIsRecurring(Boolean(entry.isRecurring));
    setWeekdays(
      entry.weekdays?.length ? entry.weekdays : ['mon', 'tue', 'wed', 'thu', 'fri']
    );
    setStartDate(entry.startDate || entry.date || today);
    setEndDate(entry.endDate || '');
    setVisibility(entry.visibility || 'full');
    setNotes(entry.notes || '');
    setError('');
  };

  const toggleWeekday = (day: WeekdayCode) => {
    setWeekdays((prev) =>
      prev.includes(day) ? prev.filter((d) => d !== day) : [...prev, day]
    );
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');

    if (!title.trim()) {
      setError('Schedule title is required.');
      return;
    }
    if (!startTime || !endTime) {
      setError('Start and end times are required.');
      return;
    }
    if (startTime === endTime) {
      setError('Start time and end time cannot be the same.');
      return;
    }
    if (isRecurring) {
      if (!startDate) {
        setError('Start date is required for recurring schedules.');
        return;
      }
      if (weekdays.length === 0) {
        setError('Select at least one weekday for a recurring schedule.');
        return;
      }
      if (endDate && endDate < startDate) {
        setError('End date cannot be earlier than start date.');
        return;
      }
    } else if (!date) {
      setError('Date is required for a one-time entry.');
      return;
    }

    setSubmitting(true);
    try {
      const payload = {
        title: title.trim(),
        category,
        entryType,
        date: isRecurring ? startDate : date,
        startTime,
        endTime,
        isRecurring,
        weekdays: isRecurring ? weekdays : [],
        startDate: isRecurring ? startDate : date,
        endDate: isRecurring && endDate ? endDate : null,
        visibility,
        notes: notes.trim() || undefined,
      };

      const res = editingId
        ? await updatePersonalSchedule(editingId, payload)
        : await addPersonalSchedule(payload);

      if (!res.ok) {
        setError(res.error || 'Unable to save schedule entry.');
        return;
      }
      resetForm();
    } finally {
      setSubmitting(false);
    }
  };

  const filteredMySchedules = useMemo(() => {
    return myPersonalSchedules.filter((s) =>
      filterType === 'all' ? true : s.entryType === filterType
    );
  }, [myPersonalSchedules, filterType]);

  const myStatus = getMemberAvailabilityStatus(
    currentUser,
    visibleEvents,
    visiblePersonalSchedules,
    today,
    currentHHMM
  );

  return (
    <div className="space-y-6">
      {/* Banner summarizing current availability status */}
      <div className="rounded-3xl bg-[#E7F2EA] border border-[#C6DFCD] p-5 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="flex items-start gap-3">
          <div className="h-10 w-10 rounded-2xl bg-[#236B45] text-white flex items-center justify-center shrink-0">
            <CalendarClock className="h-5 w-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base sm:text-lg font-bold text-[#143B26]">
                My Schedule &amp; Declared Availability
              </h2>
              <StatusBadge
                label={`Right now: ${myStatus.status}`}
                tone={
                  myStatus.status === 'Available'
                    ? 'green'
                    : myStatus.status === 'Busy'
                    ? 'rose'
                    : 'neutral'
                }
                dot
              />
            </div>
            <p className="text-xs text-[#3C5C49] mt-1">
              Add your busy commitments (College, Work, Classes) and explicitly declare when you are
              available. GharWise never assumes you are free when your schedule is missing.
            </p>
          </div>
        </div>
        <div className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-[#1D5C3B] bg-white/80 border border-[#C6DFCD] px-3 py-1.5 rounded-xl shrink-0">
          <ShieldCheck className="h-3.5 w-3.5" />
          Only you can edit or delete your entries
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Create / Edit Form */}
        <form
          onSubmit={handleSubmit}
          className="lg:col-span-5 rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-4"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-base font-bold text-[#1E2B24]">
              {editingId ? 'Edit Schedule Entry' : 'Add Personal Schedule Entry'}
            </h3>
            {editingId && (
              <button
                type="button"
                onClick={resetForm}
                className="inline-flex items-center gap-1 text-xs font-semibold text-[#5E6E64] hover:text-[#1E2B24]"
              >
                <X className="h-3.5 w-3.5" />
                Cancel Edit
              </button>
            )}
          </div>

          {error && (
            <p className="text-xs font-semibold text-[#B2432F] bg-[#FCEBE7] border border-[#F4CBC3] px-3 py-2 rounded-xl">
              {error}
            </p>
          )}

          {liveConflicts.length > 0 && (
            <div className="p-3 rounded-xl bg-[#FCF3D2] border border-[#EFE0A5] flex items-start gap-2 text-xs text-[#7D5706]">
              <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
              <div>
                <p className="font-bold">Schedule Overlap Detected</p>
                <p>{liveConflicts[0].reason}</p>
              </div>
            </div>
          )}

          {/* Entry Type Toggle: Busy Commitment vs Explicitly Available */}
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1.5">
              Entry Type
            </label>
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => setEntryType('busy')}
                className={`px-3 py-2 rounded-xl text-xs font-bold border transition-colors text-left ${
                  entryType === 'busy'
                    ? 'bg-[#FCEBE7] border-[#D97B48] text-[#B2432F]'
                    : 'bg-[#FAF7EF] border-[#E5DEC9] text-[#4B5A51]'
                }`}
              >
                Busy Commitment
                <span className="block text-[10px] font-normal opacity-80">
                  Marks you as Busy
                </span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setEntryType('available');
                  if (!title.trim()) setTitle('Available for family & errands');
                  if (category === 'Work') setCategory('Personal');
                }}
                className={`px-3 py-2 rounded-xl text-xs font-bold border transition-colors text-left ${
                  entryType === 'available'
                    ? 'bg-[#E6F2EA] border-[#236B45] text-[#1D5C3B]'
                    : 'bg-[#FAF7EF] border-[#E5DEC9] text-[#4B5A51]'
                }`}
              >
                Declare Available
                <span className="block text-[10px] font-normal opacity-80">
                  Enables coordination
                </span>
              </button>
            </div>
          </div>

          {/* Title */}
          <div>
            <label htmlFor="sched-title" className="block text-xs font-semibold text-[#415047] mb-1">
              Event Title
            </label>
            <input
              id="sched-title"
              type="text"
              placeholder={
                entryType === 'available'
                  ? 'e.g. Available for pickups & chores'
                  : 'e.g. Morning College Lectures / Office Shift'
              }
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            />
          </div>

          {/* Category + Visibility */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label
                htmlFor="sched-category"
                className="block text-xs font-semibold text-[#415047] mb-1"
              >
                Category
              </label>
              <select
                id="sched-category"
                value={category}
                onChange={(e) => setCategory(e.target.value as PersonalScheduleCategory)}
                className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
              >
                {CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="sched-visibility"
                className="block text-xs font-semibold text-[#415047] mb-1"
              >
                Household Visibility
              </label>
              <select
                id="sched-visibility"
                value={visibility}
                onChange={(e) => setVisibility(e.target.value as ScheduleVisibility)}
                className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
              >
                <option value="full">Full Details</option>
                <option value="busy_only">Busy / Available Only</option>
                <option value="parents_only">Parents &amp; Admins</option>
                <option value="private">Private</option>
              </select>
            </div>
          </div>

          {/* Start & End Time */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label
                htmlFor="sched-start-time"
                className="block text-xs font-semibold text-[#415047] mb-1"
              >
                Start Time
              </label>
              <input
                id="sched-start-time"
                type="time"
                value={startTime}
                onChange={(e) => setStartTime(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
              />
            </div>
            <div>
              <label
                htmlFor="sched-end-time"
                className="block text-xs font-semibold text-[#415047] mb-1"
              >
                End Time
              </label>
              <input
                id="sched-end-time"
                type="time"
                value={endTime}
                onChange={(e) => setEndTime(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
              />
            </div>
          </div>

          {isOvernight && (
            <p className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-[#5D4B8A] bg-[#EFEAF8] px-3 py-1.5 rounded-xl">
              <Moon className="h-3.5 w-3.5" />
              Overnight schedule: ends at {formatTime12h(endTime)} on the next day.
            </p>
          )}

          {/* Recurring Switch */}
          <div className="rounded-2xl bg-[#FAF7EF] border border-[#EAE3D2] p-3.5 space-y-3">
            <label className="flex items-center justify-between cursor-pointer">
              <span className="flex items-center gap-2 text-xs font-bold text-[#1E2B24]">
                <Repeat className="h-3.5 w-3.5 text-[#236B45]" />
                Recurring Weekly Schedule
              </span>
              <input
                type="checkbox"
                checked={isRecurring}
                onChange={(e) => setIsRecurring(e.target.checked)}
                className="h-4 w-4 accent-[#236B45]"
              />
            </label>

            {!isRecurring ? (
              <div>
                <label
                  htmlFor="sched-date"
                  className="block text-xs font-semibold text-[#415047] mb-1"
                >
                  Date
                </label>
                <input
                  id="sched-date"
                  type="date"
                  value={date}
                  onChange={(e) => setDate(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
                />
              </div>
            ) : (
              <div className="space-y-3">
                <div>
                  <span className="block text-xs font-semibold text-[#415047] mb-1.5">
                    Select Weekdays
                  </span>
                  <div className="flex flex-wrap gap-1.5">
                    {WEEKDAYS.map((day) => {
                      const active = weekdays.includes(day);
                      return (
                        <button
                          key={day}
                          type="button"
                          onClick={() => toggleWeekday(day)}
                          className={`px-2.5 py-1 rounded-lg text-xs font-bold border transition-colors ${
                            active
                              ? 'bg-[#236B45] text-white border-[#236B45]'
                              : 'bg-white text-[#4B5A51] border-[#DDD5C2]'
                          }`}
                        >
                          {WEEKDAY_LABELS[day]}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label
                      htmlFor="sched-start-date"
                      className="block text-xs font-semibold text-[#415047] mb-1"
                    >
                      Start Date
                    </label>
                    <input
                      id="sched-start-date"
                      type="date"
                      value={startDate}
                      onChange={(e) => setStartDate(e.target.value)}
                      className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="sched-end-date"
                      className="block text-xs font-semibold text-[#415047] mb-1"
                    >
                      End Date (Optional)
                    </label>
                    <input
                      id="sched-end-date"
                      type="date"
                      value={endDate}
                      onChange={(e) => setEndDate(e.target.value)}
                      className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
                    />
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Optional Notes */}
          <div>
            <label htmlFor="sched-notes" className="block text-xs font-semibold text-[#415047] mb-1">
              Notes (Optional)
            </label>
            <input
              id="sched-notes"
              type="text"
              placeholder="e.g. Lab on campus or flexible after 6 PM"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537] disabled:opacity-50 transition-colors shadow-sm"
          >
            <Plus className="h-4 w-4" />
            {submitting
              ? 'Saving...'
              : editingId
              ? 'Update Schedule Entry'
              : 'Save to My Schedule'}
          </button>
        </form>

        {/* Right Column: User's Personal Entries + Household Coordination Visibility */}
        <div className="lg:col-span-7 space-y-6">
          {/* My Schedule Entries */}
          <section className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-base font-bold text-[#1E2B24]">
                  {currentUser?.name}&apos;s Schedule Entries ({myPersonalSchedules.length})
                </h3>
                <p className="text-xs text-[#6A7970]">
                  Your personal busy commitments and declared available hours.
                </p>
              </div>
              <div className="inline-flex rounded-xl bg-[#F3EDE0] p-1">
                {(['all', 'busy', 'available'] as const).map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() => setFilterType(t)}
                    className={`px-3 py-1 rounded-lg text-xs font-bold capitalize transition-colors ${
                      filterType === t
                        ? 'bg-white text-[#236B45] shadow-sm'
                        : 'text-[#5E6E64]'
                    }`}
                  >
                    {t === 'all' ? 'All' : t === 'busy' ? 'Busy' : 'Available'}
                  </button>
                ))}
              </div>
            </div>

            {filteredMySchedules.length === 0 ? (
              <div className="rounded-2xl bg-[#FAF7EF] border border-dashed border-[#D3CAB5] p-8 text-center">
                <p className="text-sm font-bold text-[#1E2B24]">No personal schedule entries yet</p>
                <p className="text-xs text-[#6A7970] mt-1">
                  Your availability is currently marked as <strong>Unknown</strong>. Add your
                  classes, work hours, or available windows on the left so the family &amp; AI
                  Coordinator know when you are free.
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {filteredMySchedules.map((entry) => {
                  const overnight = entry.endTime <= entry.startTime;
                  return (
                    <div
                      key={entry.id}
                      className="p-3.5 rounded-2xl bg-[#FAF7EF]/80 border border-[#EAE3D2] flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                    >
                      <div className="space-y-1 min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <StatusBadge
                            label={entry.entryType === 'available' ? 'Available' : 'Busy'}
                            tone={entry.entryType === 'available' ? 'green' : 'rose'}
                            dot
                          />
                          <span
                            className={`px-2 py-0.5 rounded-lg text-[10px] font-bold ${
                              CATEGORY_COLORS[entry.category]
                            }`}
                          >
                            {entry.category}
                          </span>
                          <span className="inline-flex items-center gap-1 text-xs font-bold text-[#415047]">
                            <Clock className="h-3 w-3 text-[#236B45]" />
                            {formatTime12h(entry.startTime)} – {formatTime12h(entry.endTime)}
                            {overnight && (
                              <span className="text-[10px] font-bold text-[#5D4B8A]">(+1d)</span>
                            )}
                          </span>
                        </div>

                        <p className="text-sm font-bold text-[#1E2B24] truncate">{entry.title}</p>

                        <div className="flex flex-wrap items-center gap-2 text-[11px] text-[#6A7970]">
                          {entry.isRecurring ? (
                            <span className="inline-flex items-center gap-1 font-semibold text-[#236B45]">
                              <Repeat className="h-3 w-3" />
                              {entry.weekdays.map((d) => WEEKDAY_LABELS[d]).join(', ')} • From{' '}
                              {entry.startDate}
                              {entry.endDate ? ` to ${entry.endDate}` : ' (ongoing)'}
                            </span>
                          ) : (
                            <span>Date: {formatDateForPreference(entry.date, accountPreferences.dateFormat)}</span>
                          )}
                          {entry.visibility && entry.visibility !== 'full' && (
                            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-[#F1ECE0] text-[#56635B] text-[10px] font-semibold">
                              <Lock className="h-2.5 w-2.5" />
                              {entry.visibility.replace('_', ' ')}
                            </span>
                          )}
                        </div>
                        {entry.notes && (
                          <p className="text-[11px] text-[#5E6E64] italic">{entry.notes}</p>
                        )}
                      </div>

                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          onClick={() => startEdit(entry)}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-white border border-[#DDD5C2] text-xs font-semibold text-[#1E2B24] hover:border-[#236B45]"
                          aria-label={`Edit ${entry.title}`}
                        >
                          <Edit3 className="h-3.5 w-3.5" />
                          Edit
                        </button>
                        <button
                          type="button"
                          onClick={() => deletePersonalSchedule(entry.id)}
                          className="p-1.5 rounded-xl bg-white border border-[#DDD5C2] text-[#7A877F] hover:text-[#B2432F] hover:bg-[#FCEBE7]"
                          aria-label={`Delete ${entry.title}`}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Read-Only Household Coordination Visibility */}
          <section className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-base font-bold text-[#1E2B24]">
                  Household Availability Overview
                </h3>
                <p className="text-xs text-[#6A7970]">
                  Check member availability for a specific window, review all declared available
                  windows separately from busy commitments, and see overlap conflicts.
                </p>
              </div>
              <CheckCircle2 className="h-4 w-4 text-[#236B45] shrink-0" />
            </div>

            {/* Queried Time Window Controls */}
            <div className="rounded-2xl bg-[#FAF7EF] border border-[#EAE3D2] p-3.5 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-xs font-bold text-[#1E2B24]">
                  <Search className="h-3.5 w-3.5 text-[#236B45]" />
                  Query Availability Window
                </span>
                <div className="flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    onClick={() => {
                      setQueryDate(today);
                      setQueryStartTime(currentHHMM);
                      setQueryEndTime(defaultQueryEnd === currentHHMM ? '23:59' : defaultQueryEnd);
                    }}
                    className="px-2 py-1 rounded-lg bg-white border border-[#DDD5C2] text-[10px] font-semibold text-[#236B45] hover:bg-[#E6F2EA]"
                  >
                    Now (+1h)
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setQueryDate(today);
                      setQueryStartTime('17:30');
                      setQueryEndTime('19:00');
                    }}
                    className="px-2 py-1 rounded-lg bg-white border border-[#DDD5C2] text-[10px] font-semibold text-[#236B45] hover:bg-[#E6F2EA]"
                  >
                    Today 5:30–7:00 PM
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setQueryDate(addDaysISO(today, 1));
                      setQueryStartTime('10:00');
                      setQueryEndTime('12:00');
                    }}
                    className="px-2 py-1 rounded-lg bg-white border border-[#DDD5C2] text-[10px] font-semibold text-[#236B45] hover:bg-[#E6F2EA]"
                  >
                    Tomorrow 10–12 AM
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <div>
                  <label
                    htmlFor="overview-query-date"
                    className="block text-[10px] font-bold uppercase text-[#5E6E64] mb-1"
                  >
                    Date
                  </label>
                  <input
                    id="overview-query-date"
                    type="date"
                    value={queryDate}
                    onChange={(e) => setQueryDate(e.target.value)}
                    className="w-full px-2.5 py-1.5 rounded-xl border border-[#DDD5C2] bg-white text-xs"
                  />
                </div>
                <div>
                  <label
                    htmlFor="overview-query-start"
                    className="block text-[10px] font-bold uppercase text-[#5E6E64] mb-1"
                  >
                    Start Time
                  </label>
                  <input
                    id="overview-query-start"
                    type="time"
                    value={queryStartTime}
                    onChange={(e) => setQueryStartTime(e.target.value)}
                    className="w-full px-2.5 py-1.5 rounded-xl border border-[#DDD5C2] bg-white text-xs"
                  />
                </div>
                <div>
                  <label
                    htmlFor="overview-query-end"
                    className="block text-[10px] font-bold uppercase text-[#5E6E64] mb-1"
                  >
                    End Time
                  </label>
                  <input
                    id="overview-query-end"
                    type="time"
                    value={queryEndTime}
                    onChange={(e) => setQueryEndTime(e.target.value)}
                    className="w-full px-2.5 py-1.5 rounded-xl border border-[#DDD5C2] bg-white text-xs"
                  />
                </div>
              </div>

              {!isQueryValid && (
                <p className="text-[11px] font-semibold text-[#B2432F]">
                  Select a date and two distinct start/end times to evaluate availability.
                </p>
              )}
              {overviewLoading && (
                <p className="text-[11px] font-semibold text-[#236B45]">
                  Checking live household availability...
                </p>
              )}
            </div>

            {/* Per-member Overview Cards */}
            {overview && (
              <div className="space-y-3.5">
                {overview.members.map((mOverview) => {
                  const memberObj = members.find((m) => m.id === mOverview.memberId);
                  const tone =
                    mOverview.status === 'Available'
                      ? 'green'
                      : mOverview.status === 'Busy'
                      ? 'rose'
                      : 'neutral';

                  return (
                    <div
                      key={mOverview.memberId}
                      className="rounded-2xl bg-[#FAF7EF]/70 border border-[#EAE3D2] p-4 space-y-3"
                    >
                      {/* Member Header & Queried Window Status */}
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2.5 min-w-0">
                          <MemberAvatar member={memberObj} size="sm" />
                          <div className="min-w-0">
                            <div className="flex items-center gap-2">
                              <p className="text-xs sm:text-sm font-bold text-[#1E2B24] truncate">
                                {mOverview.displayName || mOverview.name}
                              </p>
                              <span className="text-[10px] font-semibold text-[#6A7970]">
                                ({mOverview.role})
                              </span>
                            </div>
                            <p className="text-[11px] text-[#5E6E64] truncate">
                              {mOverview.detail}
                            </p>
                          </div>
                        </div>

                        <div className="flex items-center gap-1.5 shrink-0">
                          {mOverview.hasWindowOverlapConflict && (
                            <StatusBadge label="Overlap Conflict" tone="amber" />
                          )}
                          <StatusBadge label={mOverview.status} tone={tone} dot />
                        </div>
                      </div>

                      {/* Declared Availability Windows (Always Shown Separately) */}
                      <div className="space-y-1.5">
                        <p className="text-[10px] font-bold uppercase tracking-wider text-[#236B45]">
                          Declared Availability Windows ({mOverview.availableWindows.length})
                        </p>
                        {mOverview.availableWindows.length === 0 ? (
                          <p className="text-[11px] text-[#6A7970] italic">
                            No availability windows declared yet (unknown times remain Unknown).
                          </p>
                        ) : (
                          <div className="space-y-1.5">
                            {mOverview.availableWindows.map((w) => (
                              <div
                                key={w.id}
                                className={`rounded-xl border px-3 py-2 text-xs space-y-1 ${
                                  w.hasConflict
                                    ? 'bg-[#FEFBF0] border-[#EFE0A5]'
                                    : w.coversQueriedWindow
                                    ? 'bg-[#E7F2EA]/70 border-[#C6DFCD]'
                                    : 'bg-white border-[#EAE3D2]'
                                }`}
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="min-w-0">
                                    <span className="font-bold text-[#1E2B24]">{w.title}</span>
                                    <span className="ml-2 text-[11px] font-semibold text-[#236B45]">
                                      {formatTime12h(w.startTime)} – {formatTime12h(w.endTime)}
                                      {w.endTime <= w.startTime ? ' (+1d)' : ''}
                                    </span>
                                  </div>
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    {w.coversQueriedWindow && !w.hasConflict && (
                                      <StatusBadge label="Covers Window" tone="green" />
                                    )}
                                    {w.hasConflict && (
                                      <StatusBadge label="Conflict Flagged" tone="amber" />
                                    )}
                                  </div>
                                </div>
                                <div className="flex flex-wrap items-center gap-2 text-[10px] text-[#5E6E64]">
                                  {w.isRecurring ? (
                                    <span className="inline-flex items-center gap-1 font-semibold text-[#236B45]">
                                      <Repeat className="h-3 w-3" />
                                      {w.weekdays.map((d) => WEEKDAY_LABELS[d]).join(', ')} •{' '}
                                      {w.startDate}
                                      {w.endDate ? ` to ${w.endDate}` : ' (ongoing)'}
                                    </span>
                                  ) : (
                                    <span>Date: {formatDateForPreference(w.date, accountPreferences.dateFormat)}</span>
                                  )}
                                  {w.isRedacted && (
                                    <span className="inline-flex items-center gap-1 text-[#56635B]">
                                      <Lock className="h-2.5 w-2.5" />
                                      Details hidden
                                    </span>
                                  )}
                                </div>
                                {w.hasConflict && w.overlappingConflicts.length > 0 && (
                                  <div className="pt-1 flex items-start gap-1.5 text-[11px] font-semibold text-[#8F6408]">
                                    <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                                    <span>{w.overlappingConflicts[0].reason}</span>
                                  </div>
                                )}
                              </div>
                            ))}
                          </div>
                        )}
                      </div>

                      {/* Busy Commitments (Displayed Separately) */}
                      <div className="space-y-1.5 pt-2 border-t border-[#EFE9D8]">
                        <p className="text-[10px] font-bold uppercase tracking-wider text-[#B2432F]">
                          Busy Commitments ({mOverview.busyCommitments.length})
                        </p>
                        {mOverview.busyCommitments.length === 0 ? (
                          <p className="text-[11px] text-[#6A7970] italic">
                            No busy commitments listed.
                          </p>
                        ) : (
                          <div className="space-y-1">
                            {mOverview.busyCommitments.map((b) => (
                              <div
                                key={`${b.source}-${b.id}`}
                                className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3 py-1.5 text-xs ${
                                  b.overlapsQueriedWindow
                                    ? 'bg-[#FCEBE7] border-[#F4CBC3]'
                                    : 'bg-white border-[#EAE3D2]'
                                }`}
                              >
                                <div className="min-w-0">
                                  <span className="font-semibold text-[#1E2B24]">{b.title}</span>
                                  <span className="ml-2 text-[10px] text-[#6A7970]">
                                    {formatTime12h(b.startTime)} – {formatTime12h(b.endTime)}
                                    {b.endTime <= b.startTime ? ' (+1d)' : ''} •{' '}
                                    {b.isRecurring && b.weekdays.length > 0
                                      ? `${b.weekdays.map((d) => WEEKDAY_LABELS[d]).join(', ')} (${b.startDate}${
                                          b.endDate ? ` to ${b.endDate}` : '+'
                                        })`
                                      : b.isRecurring && b.recurrence
                                      ? `${b.recurrence} from ${formatDateForPreference(b.date, accountPreferences.dateFormat)}`
                                      : formatDateForPreference(b.date, accountPreferences.dateFormat)}
                                  </span>
                                </div>
                                <div className="flex items-center gap-1.5">
                                  <span className="px-1.5 py-0.5 rounded bg-[#F1ECE0] text-[#56635B] text-[10px] font-semibold">
                                    {b.source === 'calendar_event' ? 'Calendar' : b.category}
                                  </span>
                                  {b.overlapsQueriedWindow && (
                                    <StatusBadge label="Busy in Window" tone="rose" />
                                  )}
                                </div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
};
