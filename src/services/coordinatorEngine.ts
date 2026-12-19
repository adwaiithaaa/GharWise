import {
  BillDocument,
  BusyCommitmentItem,
  CalendarEvent,
  ConflictInfo,
  CoordinatorActionResponse,
  DeclaredAvailabilityWindow,
  FestivePlan,
  HouseholdAvailabilityOverview,
  HouseholdMember,
  MemberAvailabilityOverview,
  MemberAvailabilityStatus,
  PersonalScheduleEntry,
  WeekdayCode,
} from '../types';

export const WEEKDAYS: WeekdayCode[] = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];

export function toMinutes(hhmm: string): number {
  const [h, m] = hhmm.split(':').map((n) => parseInt(n, 10) || 0);
  return h * 60 + m;
}

export function toHHMM(mins: number): string {
  const clamped = Math.max(0, Math.min(23 * 60 + 59, mins));
  const h = Math.floor(clamped / 60);
  const m = clamped % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
}

export function formatTime12h(hhmm: string): string {
  const [hStr, mStr] = hhmm.split(':');
  const h = parseInt(hStr, 10) || 0;
  const m = parseInt(mStr, 10) || 0;
  const suffix = h < 12 ? 'AM' : 'PM';
  const h12 = h % 12 || 12;
  return `${h12}:${String(m).padStart(2, '0')} ${suffix}`;
}

export function getWeekdayCode(dateISO: string): WeekdayCode {
  const [y, m, d] = dateISO.split('-').map(Number);
  const dt = new Date(y, m - 1, d);
  return WEEKDAYS[(dt.getDay() + 6) % 7];
}

export function scheduleOccursOnDate(entry: PersonalScheduleEntry, targetDate: string): boolean {
  if (!entry.isRecurring) {
    const anchor = entry.date || entry.startDate || '';
    return Boolean(anchor && targetDate === anchor);
  }
  const startDate = entry.startDate || entry.date || '';
  if (!startDate || targetDate < startDate) return false;
  if (entry.endDate && targetDate > entry.endDate) return false;
  const days = (entry.weekdays || []).map((w) => w.toLowerCase() as WeekdayCode);
  if (days.length === 0) return false;
  return days.includes(getWeekdayCode(targetDate));
}

export function eventOccursOnDate(ev: CalendarEvent, targetDate: string): boolean {
  if (!ev.date) return false;
  const rec = ev.recurrence || 'none';
  if (rec === 'none') return targetDate === ev.date;
  if (targetDate < ev.date) return false;
  if (targetDate === ev.date) return true;
  if (rec === 'daily') return true;
  const targetCode = getWeekdayCode(targetDate);
  if (rec === 'weekdays') return ['mon', 'tue', 'wed', 'thu', 'fri'].includes(targetCode);
  if (rec === 'weekly') return targetCode === getWeekdayCode(ev.date);
  if (rec === 'monthly') return parseInt(targetDate.slice(8, 10), 10) === parseInt(ev.date.slice(8, 10), 10);
  return targetDate === ev.date;
}

interface ActiveInterval {
  start: number;
  end: number;
  isOvernight: boolean;
}

export function getScheduleIntervalsOnDate(
  entry: PersonalScheduleEntry,
  targetDate: string
): ActiveInterval[] {
  const startMins = toMinutes(entry.startTime);
  const endMins = toMinutes(entry.endTime);
  const intervals: ActiveInterval[] = [];

  if (endMins > startMins) {
    if (scheduleOccursOnDate(entry, targetDate)) {
      intervals.push({ start: startMins, end: endMins, isOvernight: false });
    }
  } else {
    if (scheduleOccursOnDate(entry, targetDate)) {
      intervals.push({ start: startMins, end: 1440, isOvernight: true });
    }
    const prevDate = addDaysISO(targetDate, -1);
    if (scheduleOccursOnDate(entry, prevDate) && endMins > 0) {
      intervals.push({ start: 0, end: endMins, isOvernight: true });
    }
  }
  return intervals;
}

export function getEventIntervalsOnDate(ev: CalendarEvent, targetDate: string): ActiveInterval[] {
  const startMins = toMinutes(ev.startTime);
  const endMins = toMinutes(ev.endTime);
  const intervals: ActiveInterval[] = [];

  if (endMins > startMins) {
    if (eventOccursOnDate(ev, targetDate)) {
      intervals.push({ start: startMins, end: endMins, isOvernight: false });
    }
  } else {
    if (eventOccursOnDate(ev, targetDate)) {
      intervals.push({ start: startMins, end: 1440, isOvernight: true });
    }
    const prevDate = addDaysISO(targetDate, -1);
    if (eventOccursOnDate(ev, prevDate) && endMins > 0) {
      intervals.push({ start: 0, end: endMins, isOvernight: true });
    }
  }
  return intervals;
}

function normalizeRequestSegments(
  date: string,
  startTime: string,
  endTime: string,
  bufferMins = 0
): Array<{ segDate: string; start: number; end: number }> {
  const s = toMinutes(startTime);
  let e = toMinutes(endTime);
  if (e <= s) e += 1440;
  const ws = s - bufferMins;
  const we = e + bufferMins;

  const segments: Array<{ segDate: string; start: number; end: number }> = [];
  for (const dayOffset of [-1, 0, 1, 2]) {
    const dayStart = dayOffset * 1440;
    const dayEnd = (dayOffset + 1) * 1440;
    const lo = Math.max(ws, dayStart);
    const hi = Math.min(we, dayEnd);
    if (lo < hi) {
      segments.push({
        segDate: addDaysISO(date, dayOffset),
        start: lo - dayStart,
        end: hi - dayStart,
      });
    }
  }
  return segments;
}

export function detectConflicts(
  events: CalendarEvent[],
  memberId: string,
  date: string,
  startTime: string,
  endTime: string,
  travelBufferMins = 15,
  excludeEventId?: string,
  personalSchedules: PersonalScheduleEntry[] = [],
  excludeScheduleId?: string
): ConflictInfo[] {
  const segments = normalizeRequestSegments(date, startTime, endTime, travelBufferMins);
  const conflicts: ConflictInfo[] = [];
  const seen = new Set<string>();

  for (const { segDate, start: reqStart, end: reqEnd } of segments) {
    for (const ev of events) {
      if (excludeEventId && ev.id === excludeEventId) continue;
      if (ev.memberId !== memberId && ev.assignedToId !== memberId) continue;
      for (const iv of getEventIntervalsOnDate(ev, segDate)) {
        if (reqStart < iv.end && reqEnd > iv.start) {
          const key = `event:${ev.id}`;
          if (seen.has(key)) continue;
          seen.add(key);
          const overnightNote = iv.isOvernight ? ' (overnight)' : '';
          conflicts.push({
            eventId: ev.id,
            title: ev.title,
            startTime: ev.startTime,
            endTime: ev.endTime,
            reason: `Overlaps with "${ev.title}" (${formatTime12h(ev.startTime)} – ${formatTime12h(ev.endTime)}${overnightNote}) including ${travelBufferMins}m travel buffer.`,
          });
        }
      }
    }

    for (const sched of personalSchedules) {
      if (excludeScheduleId && sched.id === excludeScheduleId) continue;
      if (sched.memberId !== memberId) continue;
      if (sched.entryType === 'available') continue;
      for (const iv of getScheduleIntervalsOnDate(sched, segDate)) {
        if (reqStart < iv.end && reqEnd > iv.start) {
          const key = `schedule:${sched.id}`;
          if (seen.has(key)) continue;
          seen.add(key);
          const overnightNote = iv.isOvernight ? ' (overnight)' : '';
          const vis = sched.visibility || 'full';
          const isRedacted = Boolean(sched.isRedacted) || vis === 'private' || vis === 'busy_only';
          const displayTitle =
            vis === 'private'
              ? 'Private schedule commitment'
              : isRedacted
              ? 'Busy commitment'
              : sched.title;
          conflicts.push({
            eventId: sched.id,
            title: displayTitle,
            startTime: sched.startTime,
            endTime: sched.endTime,
            reason: `Overlaps with personal schedule "${displayTitle}" (${formatTime12h(sched.startTime)} – ${formatTime12h(sched.endTime)}${overnightNote})${
              travelBufferMins > 0 ? ` including ${travelBufferMins}m travel buffer` : ''
            }.`,
          });
        }
      }
    }
  }

  return conflicts;
}

export function hasDeclaredAvailability(
  personalSchedules: PersonalScheduleEntry[],
  memberId: string,
  date: string,
  startTime: string,
  endTime: string
): boolean {
  const coreSegments = normalizeRequestSegments(date, startTime, endTime, 0);
  if (coreSegments.length === 0) return false;

  const availEntries = personalSchedules.filter(
    (s) => s.memberId === memberId && s.entryType === 'available'
  );
  if (availEntries.length === 0) return false;

  for (const { segDate, start: reqStart, end: reqEnd } of coreSegments) {
    const intervals: Array<{ start: number; end: number }> = [];
    for (const entry of availEntries) {
      for (const iv of getScheduleIntervalsOnDate(entry, segDate)) {
        intervals.push({ start: iv.start, end: iv.end });
      }
    }
    if (intervals.length === 0) return false;

    intervals.sort((a, b) => a.start - b.start);
    const merged: Array<{ start: number; end: number }> = [];
    for (const iv of intervals) {
      const last = merged[merged.length - 1];
      if (last && iv.start <= last.end) {
        last.end = Math.max(last.end, iv.end);
      } else {
        merged.push({ ...iv });
      }
    }

    if (!merged.some((m) => m.start <= reqStart && m.end >= reqEnd)) {
      return false;
    }
  }

  return true;
}

function parseTimeToken(token: string): string | null {
  const match = token.toLowerCase().match(/(\d{1,2})(?::(\d{2}))?\s*(am|pm)?/);
  if (!match) return null;
  let hour = parseInt(match[1], 10);
  const minute = parseInt(match[2] || '0', 10);
  const meridiem = match[3];
  if (meridiem === 'pm' && hour < 12) hour += 12;
  else if (meridiem === 'am' && hour === 12) hour = 0;
  else if (!meridiem && hour >= 1 && hour <= 7) hour += 12;
  if (hour > 23 || minute > 59) return null;
  return `${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}`;
}

export function addDaysISO(baseISO: string, days: number): string {
  const [y, m, d] = baseISO.split('-').map(Number);
  const dt = new Date(y, m - 1, d);
  dt.setDate(dt.getDate() + days);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
}

function resolveDateFromText(text: string, refDate: string): { date: string; label: string } {
  const lower = text.toLowerCase();
  const [y, m, d] = refDate.split('-').map(Number);
  const base = new Date(y, m - 1, d);

  if (lower.includes('tomorrow')) {
    return { date: addDaysISO(refDate, 1), label: 'tomorrow' };
  }
  if (lower.includes('sunday')) {
    const diff = (6 - ((base.getDay() + 6) % 7)) % 7 || 7;
    return { date: addDaysISO(refDate, diff), label: 'Sunday' };
  }
  if (lower.includes('tuesday')) {
    const diff = (1 - ((base.getDay() + 6) % 7)) % 7 || 7;
    return { date: addDaysISO(refDate, diff), label: 'every Tuesday' };
  }
  return { date: refDate, label: 'today' };
}

export function getMemberAvailabilityStatus(
  member: HouseholdMember,
  events: CalendarEvent[],
  personalSchedules: PersonalScheduleEntry[],
  date: string,
  currentTimeHHMM: string
): MemberAvailabilityStatus {
  const nowMins = toMinutes(currentTimeHHMM);

  interface BusySlice {
    start: number;
    end: number;
    endTimeLabel: string;
    title: string;
    source: 'personal_schedule' | 'calendar_event';
  }

  const busySlices: BusySlice[] = [];

  for (const sched of personalSchedules) {
    if (sched.memberId !== member.id || sched.entryType === 'available') continue;
    for (const iv of getScheduleIntervalsOnDate(sched, date)) {
      busySlices.push({
        start: iv.start,
        end: iv.end,
        endTimeLabel: formatTime12h(sched.endTime),
        title: sched.isRedacted
          ? `${sched.category} schedule`
          : `${sched.category}: ${sched.title}`,
        source: 'personal_schedule',
      });
    }
  }

  for (const ev of events) {
    if (ev.memberId !== member.id && ev.assignedToId !== member.id) continue;
    for (const iv of getEventIntervalsOnDate(ev, date)) {
      busySlices.push({
        start: iv.start,
        end: iv.end,
        endTimeLabel: formatTime12h(ev.endTime),
        title: ev.title.replace(/^[^—]+—\s*/, ''),
        source: 'calendar_event',
      });
    }
  }

  busySlices.sort((a, b) => a.start - b.start);

  const activeBusy = busySlices.find((b) => b.start <= nowMins && nowMins < b.end);

  const availIntervals: Array<{ start: number; end: number; endTimeLabel: string }> = [];
  const allDeclaredAvail = personalSchedules.filter(
    (s) => s.memberId === member.id && s.entryType === 'available'
  );
  for (const sched of allDeclaredAvail) {
    for (const iv of getScheduleIntervalsOnDate(sched, date)) {
      availIntervals.push({
        start: iv.start,
        end: iv.end,
        endTimeLabel: formatTime12h(sched.endTime),
      });
    }
  }
  availIntervals.sort((a, b) => a.start - b.start);

  const activeAvail = availIntervals.find((a) => a.start <= nowMins && nowMins < a.end);

  if (activeBusy) {
    const overlapSuffix = activeAvail ? ' (overlaps declared availability)' : '';
    return {
      status: 'Busy',
      detail: `${activeBusy.title} until ${activeBusy.endTimeLabel}${overlapSuffix}`,
      source: activeBusy.source,
    };
  }

  const upcomingBusy = busySlices.find((b) => b.start > nowMins);

  if (activeAvail) {
    const effectiveEnd =
      upcomingBusy && upcomingBusy.start < activeAvail.end
        ? formatTime12h(toHHMM(upcomingBusy.start))
        : activeAvail.end === 1440
        ? '12:00 AM'
        : activeAvail.endTimeLabel;
    return {
      status: 'Available',
      detail: `Available until ${effectiveEnd}`,
      source: 'personal_schedule',
    };
  }

  const nextAvailToday = availIntervals.find((a) => a.start > nowMins);
  if (nextAvailToday) {
    return {
      status: 'Unknown',
      detail: `Unknown now • Available ${formatTime12h(toHHMM(nextAvailToday.start))} – ${
        nextAvailToday.end === 1440 ? '12:00 AM' : nextAvailToday.endTimeLabel
      }`,
      source: 'none',
    };
  }

  if (allDeclaredAvail.length > 0) {
    const first = allDeclaredAvail[0];
    const windowSummary = `${formatTime12h(first.startTime)} – ${formatTime12h(first.endTime)}`;
    return {
      status: 'Unknown',
      detail: upcomingBusy
        ? `Unknown now • ${allDeclaredAvail.length} declared window(s) • Next busy: ${upcomingBusy.title}`
        : `Unknown now • ${allDeclaredAvail.length} declared window(s) (${windowSummary})`,
      source: 'none',
    };
  }

  if (upcomingBusy) {
    return {
      status: 'Unknown',
      detail: `No availability declared • Next: ${upcomingBusy.title} at ${formatTime12h(toHHMM(upcomingBusy.start))}`,
      source: 'none',
    };
  }

  return {
    status: 'Unknown',
    detail: 'No availability declared',
    source: 'none',
  };
}

export function buildHouseholdAvailabilityOverview(
  members: HouseholdMember[],
  events: CalendarEvent[],
  personalSchedules: PersonalScheduleEntry[],
  date: string,
  startTime: string,
  endTime: string,
  travelBufferMins = 0
): HouseholdAvailabilityOverview {
  const memberOverviews: MemberAvailabilityOverview[] = members.map((m) => {
    const memberScheds = personalSchedules.filter((s) => s.memberId === m.id);
    const rawAvail = memberScheds.filter((s) => s.entryType === 'available');
    const rawBusyScheds = memberScheds.filter((s) => s.entryType !== 'available');
    const rawEvents = events.filter((e) => e.memberId === m.id || e.assignedToId === m.id);

    const queriedConflicts = detectConflicts(
      events,
      m.id,
      date,
      startTime,
      endTime,
      travelBufferMins,
      undefined,
      personalSchedules
    );
    const explicitlyAvailable = hasDeclaredAvailability(
      personalSchedules,
      m.id,
      date,
      startTime,
      endTime
    );

    const status: 'Available' | 'Busy' | 'Unknown' =
      queriedConflicts.length > 0 ? 'Busy' : explicitlyAvailable ? 'Available' : 'Unknown';

    const availableWindows: DeclaredAvailabilityWindow[] = rawAvail.map((s) => {
      const matchesDate = getScheduleIntervalsOnDate(s, date).length > 0;
      const coversWindow =
        matchesDate && hasDeclaredAvailability([s], m.id, date, startTime, endTime);
      const checkDate = matchesDate ? date : s.date || s.startDate || date;
      const overlappingConflicts =
        getScheduleIntervalsOnDate(s, checkDate).length > 0
          ? detectConflicts(
              events,
              m.id,
              checkDate,
              s.startTime,
              s.endTime,
              0,
              undefined,
              personalSchedules,
              s.id
            )
          : [];

      return {
        id: s.id,
        memberId: m.id,
        title: s.title,
        category: s.category,
        date: s.date || s.startDate || '',
        startTime: s.startTime,
        endTime: s.endTime,
        isRecurring: Boolean(s.isRecurring),
        weekdays: s.weekdays || [],
        startDate: s.startDate || s.date || '',
        endDate: s.endDate ?? null,
        visibility: s.visibility,
        isRedacted: s.isRedacted,
        matchesQueriedDate: matchesDate,
        coversQueriedWindow: coversWindow,
        hasConflict: overlappingConflicts.length > 0,
        overlappingConflicts,
      };
    });

    const busyCommitments: BusyCommitmentItem[] = [
      ...rawBusyScheds.map((s) => ({
        id: s.id,
        source: 'personal_schedule' as const,
        memberId: m.id,
        title: s.title,
        category: s.category,
        date: s.date || s.startDate || '',
        startTime: s.startTime,
        endTime: s.endTime,
        isRecurring: Boolean(s.isRecurring),
        weekdays: s.weekdays || [],
        startDate: s.startDate || s.date || '',
        endDate: s.endDate ?? null,
        visibility: s.visibility,
        isRedacted: s.isRedacted,
        overlapsQueriedWindow: queriedConflicts.some((c) => c.eventId === s.id),
      })),
      ...rawEvents.map((ev) => ({
        id: ev.id,
        source: 'calendar_event' as const,
        memberId: m.id,
        title: ev.title,
        category: ev.category,
        date: ev.date,
        startTime: ev.startTime,
        endTime: ev.endTime,
        isRecurring: ev.recurrence !== 'none',
        recurrence: ev.recurrence,
        weekdays: [] as WeekdayCode[],
        startDate: ev.date,
        endDate: null,
        visibility: ev.visibility,
        isRedacted: ev.isRedacted,
        overlapsQueriedWindow: queriedConflicts.some((c) => c.eventId === ev.id),
      })),
    ];

    let detail: string;
    if (status === 'Busy') {
      detail = queriedConflicts[0].reason;
    } else if (status === 'Available') {
      detail = `Available for ${formatTime12h(startTime)} – ${formatTime12h(endTime)} on ${date}`;
    } else if (availableWindows.length > 0) {
      detail = `Unknown for ${formatTime12h(startTime)} – ${formatTime12h(endTime)} on ${date} (${availableWindows.length} declared window(s) at other times)`;
    } else {
      detail = 'No availability declared';
    }

    return {
      memberId: m.id,
      name: m.name,
      displayName: m.displayName,
      role: m.role,
      status,
      detail,
      availableWindows,
      busyCommitments,
      queriedConflicts,
      hasWindowOverlapConflict: availableWindows.some((w) => w.hasConflict),
    };
  });

  return {
    date,
    startTime,
    endTime,
    members: memberOverviews,
  };
}

export function evaluateMemberAvailability(
  members: HouseholdMember[],
  events: CalendarEvent[],
  personalSchedules: PersonalScheduleEntry[],
  date: string,
  startTime: string,
  endTime: string,
  requireAdult = true,
  travelBufferMins = 15
) {
  const candidates = members
    .filter((m) => !(requireAdult && m.role === 'Child'))
    .map((m) => {
      const conflicts = detectConflicts(
        events,
        m.id,
        date,
        startTime,
        endTime,
        travelBufferMins,
        undefined,
        personalSchedules
      );
      const explicitlyAvailable = hasDeclaredAvailability(
        personalSchedules,
        m.id,
        date,
        startTime,
        endTime
      );
      const availabilityState: 'Available' | 'Busy' | 'Unknown' =
        conflicts.length > 0 ? 'Busy' : explicitlyAvailable ? 'Available' : 'Unknown';

      const loadCount =
        events.filter(
          (e) =>
            (e.memberId === m.id || e.assignedToId === m.id) &&
            getEventIntervalsOnDate(e, date).length > 0
        ).length +
        personalSchedules.filter(
          (s) =>
            s.memberId === m.id &&
            s.entryType !== 'available' &&
            getScheduleIntervalsOnDate(s, date).length > 0
        ).length;

      const score =
        (availabilityState === 'Available' ? 100 : availabilityState === 'Unknown' ? 0 : -100) -
        loadCount * 5;

      return {
        member: m,
        availabilityState,
        available: availabilityState === 'Available',
        conflicts,
        dayLoadCount: loadCount,
        score,
      };
    });

  candidates.sort((a, b) => b.score - a.score);
  return candidates;
}

export function runDeterministicCoordinator(
  instruction: string,
  members: HouseholdMember[],
  events: CalendarEvent[],
  bills: BillDocument[],
  referenceDate: string,
  personalSchedules: PersonalScheduleEntry[] = []
): CoordinatorActionResponse {
  const lower = instruction.toLowerCase();
  const { date: targetDate, label: dateLabel } = resolveDateFromText(instruction, referenceDate);

  // 1. Bill queries
  if (lower.includes('bill') || lower.includes('electricity') || lower.includes('due')) {
    const match =
      bills.find((b) => lower.includes('electricity') && b.category === 'Electricity') ||
      bills.find((b) => b.status !== 'Paid') ||
      bills[0];

    if (match) {
      return {
        engine: 'deterministic-nlp-fallback',
        intent: 'bill_lookup',
        requiresConfirmation: true,
        reply: `Your ${match.title} of ₹${match.amount.toLocaleString('en-IN')} is due on ${match.dueDate} (${match.status}).`,
        confirmationPrompt: `Would you like to add a high-priority payment task for ${match.title}?`,
        reasoning: [
          `Looked up '${match.title}' in your household Bills & Documents.`,
          `Amount: ₹${match.amount.toLocaleString('en-IN')} • Due: ${match.dueDate}.`,
        ],
        proposedAction: {
          type: 'create_task',
          title: `Pay ${match.title} (₹${match.amount.toLocaleString('en-IN')})`,
          dueDate: match.dueDate,
          priority: 'High',
          category: 'Bills',
        },
      };
    }
  }

  // 2. Festive / Gathering planner
  if (
    ['diwali', 'lohri', 'christmas', 'eid', 'birthday', 'anniversary', 'gathering', 'guests'].some((w) =>
      lower.includes(w)
    )
  ) {
    const guestMatch = lower.match(/(\d+)\s*guests?/);
    const guests = guestMatch ? parseInt(guestMatch[1], 10) : 15;
    const occasion: FestivePlan['occasion'] = lower.includes('diwali')
      ? 'Diwali'
      : lower.includes('lohri')
      ? 'Lohri'
      : lower.includes('christmas')
      ? 'Christmas'
      : lower.includes('eid')
      ? 'Eid'
      : lower.includes('birthday')
      ? 'Birthday'
      : 'Family Gathering';

    const ranked = evaluateMemberAvailability(
      members,
      events,
      personalSchedules,
      targetDate,
      '18:00',
      '20:00',
      true,
      0
    );
    const availableRanked = ranked.filter((r) => r.available);
    if (availableRanked.length === 0) {
      const busyNames = ranked.filter((r) => r.availabilityState === 'Busy').map((r) => r.member.name);
      const unknownNames = ranked.filter((r) => r.availabilityState === 'Unknown').map((r) => r.member.name);
      return {
        engine: 'deterministic-nlp-fallback',
        intent: 'availability_unknown',
        requiresConfirmation: false,
        reply: `I cannot assign ${occasion} gathering tasks on ${targetDate} yet because no adult has confirmed availability for that window. Please declare available times in My Schedule first.`,
        reasoning: [
          `Checked personal schedules & household events on ${targetDate} (6:00 PM – 8:00 PM).`,
          ...(busyNames.length > 0 ? [`Busy: ${busyNames.join(', ')}.`] : []),
          ...(unknownNames.length > 0
            ? [`Unknown availability (never assumed free): ${unknownNames.join(', ')}.`]
            : []),
        ],
      };
    }

    const lead = availableRanked[0].member;
    const helper = availableRanked[1]?.member || lead;

    const tasks = [
      { title: `Buy ${occasion} sweets & dry fruits for ${guests} guests`, suggestedAssigneeId: lead.id, suggestedAssigneeName: lead.name, category: 'Shopping' },
      { title: 'Buy festive groceries & fresh produce', suggestedAssigneeId: helper.id, suggestedAssigneeName: helper.name, category: 'Groceries' },
      { title: 'Clean & prepare guest rooms', suggestedAssigneeId: lead.id, suggestedAssigneeName: lead.name, category: 'Home' },
      { title: 'Prepare decorations, lights & diyas', suggestedAssigneeId: helper.id, suggestedAssigneeName: helper.name, category: 'Decor' },
      { title: `Plan menu for ${guests} guests`, suggestedAssigneeId: lead.id, suggestedAssigneeName: lead.name, category: 'Hosting' },
      { title: 'Arrange seating & dining setup', suggestedAssigneeId: helper.id, suggestedAssigneeName: helper.name, category: 'Hosting' },
    ];

    return {
      engine: 'deterministic-nlp-fallback',
      intent: 'festive_plan',
      requiresConfirmation: true,
      reply: `I've generated a ${occasion} plan for ${guests} guests on ${targetDate} with 6 preparation tasks assigned only to members with confirmed availability.`,
      confirmationPrompt: `Confirm creating the ${occasion} Gathering plan (${guests} guests) and adding its checklist & groceries?`,
      reasoning: [
        `Identified celebration '${occasion}' for ${guests} guests on ${targetDate}.`,
        `Checked personal schedules & calendar events on ${targetDate}: ${lead.name} has confirmed availability.`,
        'Skipped any member whose availability is Busy or Unknown.',
        'Confirmation required before committing tasks to household members.',
      ],
      proposedAction: {
        type: 'create_festive_plan',
        title: `${occasion} Gathering`,
        occasion,
        date: targetDate,
        guests,
        tasks,
        groceries: [
          'Fresh milk (4L)',
          'Paneer & Khoya',
          'Mixed dry fruits (500g)',
          `${occasion} sweets gift boxes`,
          'Marigold garlands & tea-light diyas',
        ],
      },
    };
  }

  // 3. Weekend schedule query
  if (lower.includes('weekend') || lower.includes('planned')) {
    const [y, m, d] = referenceDate.split('-').map(Number);
    const base = new Date(y, m - 1, d);
    const satOffset = (6 - base.getDay() + 7) % 7 || 7;
    const sat = addDaysISO(referenceDate, satOffset);
    const sun = addDaysISO(referenceDate, satOffset + 1);
    const wkEvents = events.filter(
      (e) => getEventIntervalsOnDate(e, sat).length > 0 || getEventIntervalsOnDate(e, sun).length > 0
    );
    const wkScheds = personalSchedules.filter(
      (s) =>
        s.entryType !== 'available' &&
        (getScheduleIntervalsOnDate(s, sat).length > 0 || getScheduleIntervalsOnDate(s, sun).length > 0)
    );

    return {
      engine: 'deterministic-nlp-fallback',
      intent: 'schedule_summary',
      requiresConfirmation: false,
      reply:
        wkEvents.length > 0 || wkScheds.length > 0
          ? `This weekend (${sat} to ${sun}), the household has ${wkEvents.length} events and ${wkScheds.length} personal schedule commitments${
              wkEvents.length > 0
                ? `: ${wkEvents.map((e) => `${e.title} at ${formatTime12h(e.startTime)}`).join('; ')}.`
                : '.'
            }`
          : `No events or personal schedules are listed this weekend (${sat} to ${sun}). Members must declare availability in My Schedule before auto-assigning tasks.`,
      reasoning: [
        `Scanned visible household events and personal schedules for ${sat} and ${sun}.`,
        'Respected individual schedule privacy preferences.',
      ],
    };
  }

  // 4. Recurring / direct event addition ("Add swimming class every Tuesday at 5:30 PM")
  if (lower.includes('every ') || lower.startsWith('add ')) {
    const timeMatch = lower.match(/(\d{1,2}(?::\d{2})?\s*(?:am|pm))/);
    const startTime = (timeMatch && parseTimeToken(timeMatch[1])) || '17:30';
    const endTime = toHHMM(toMinutes(startTime) + 60);
    const member =
      members.find((m) => lower.includes(m.name.toLowerCase())) ||
      members.find((m) => m.role === 'Child') ||
      members[0];
    const cleanedTitle =
      instruction
        .replace(/^(add|schedule|create)\s+/i, '')
        .replace(/\s+(every|at|on)\s+.*$/i, '')
        .trim() || 'Family Activity';
    const title = `${member.name} — ${cleanedTitle.charAt(0).toUpperCase() + cleanedTitle.slice(1)}`;
    const conflicts = detectConflicts(
      events,
      member.id,
      targetDate,
      startTime,
      endTime,
      15,
      undefined,
      personalSchedules
    );

    return {
      engine: 'deterministic-nlp-fallback',
      intent: 'schedule_event',
      requiresConfirmation: true,
      reply: `Ready to schedule "${title}" on ${targetDate} at ${formatTime12h(startTime)} (${lower.includes('every') ? 'Weekly recurring' : 'One-time'}).`,
      confirmationPrompt: `Would you like to add "${title}" (${formatTime12h(startTime)} – ${formatTime12h(endTime)}) to the shared calendar?`,
      conflictsDetected: conflicts,
      reasoning: [
        `Extracted member: ${member.name}, time: ${formatTime12h(startTime)}, recurrence: ${lower.includes('every') ? 'weekly' : 'none'}.`,
        conflicts.length > 0
          ? `Detected ${conflicts.length} conflict(s) on ${targetDate} across calendar events and personal schedules.`
          : 'No calendar or personal schedule conflicts detected for this slot.',
      ],
      proposedAction: {
        type: 'create_event',
        title,
        memberId: member.id,
        date: targetDate,
        startTime,
        endTime,
        recurrence: lower.includes('every') ? 'weekly' : 'none',
        category: lower.includes('class') || lower.includes('swimming') ? 'Class' : 'Family',
      },
    };
  }

  // 5. Core Coordination & Pickup / Drop-off matching
  const timeMatches = [...lower.matchAll(/(\d{1,2}(?::\d{2})?\s*(?:am|pm))/g)].map((m) => m[1]);
  let targetStart = '17:30';
  if (timeMatches.length > 0) {
    targetStart = parseTimeToken(timeMatches[timeMatches.length > 1 ? 1 : 0]) || '17:30';
  } else if (lower.includes('5:30')) {
    targetStart = '17:30';
  } else if (lower.includes('pick up') || lower.includes('pickup')) {
    targetStart = '18:30';
  }
  const targetEnd = toHHMM(toMinutes(targetStart) + 45);

  const children = members.filter((m) => m.role === 'Child');
  const beneficiary =
    children.find((c) => lower.includes(c.name.toLowerCase())) || children[0] || members[0];

  const evaluated = evaluateMemberAvailability(
    members,
    events,
    personalSchedules,
    targetDate,
    targetStart,
    targetEnd,
    true,
    15
  ).map((item) => {
    const mLow = item.member.name.toLowerCase();
    const explicitBusy =
      lower.includes(`${mLow} has work`) ||
      lower.includes(`${mLow} is working`) ||
      lower.includes(`${mLow} is busy`) ||
      lower.includes(`${mLow} in a meeting`);
    const explicitFree = lower.includes(`${mLow} is free`) || lower.includes(`${mLow} is available`);

    if (explicitBusy) {
      return {
        ...item,
        availabilityState: 'Busy' as const,
        available: false,
        score: item.score - 200,
      };
    }
    if (explicitFree && item.conflicts.length === 0) {
      return {
        ...item,
        availabilityState: 'Available' as const,
        available: true,
        score: item.score + 150,
      };
    }
    return item;
  });

  evaluated.sort((a, b) => b.score - a.score);
  const best = evaluated.find((e) => e.available);
  const busyMembers = evaluated.filter((e) => e.availabilityState === 'Busy').map((e) => e.member.name);
  const unknownMembers = evaluated
    .filter((e) => e.availabilityState === 'Unknown')
    .map((e) => e.member.name);
  const activity = lower.includes('swimming')
    ? 'swimming'
    : lower.includes('pick up') || lower.includes('pickup')
    ? 'pick up'
    : 'activity';

  if (best && best.available) {
    const excludedNotes: string[] = [];
    if (busyMembers.length > 0) excludedNotes.push(`${busyMembers.join(', ')} is busy`);
    if (unknownMembers.length > 0)
      excludedNotes.push(`${unknownMembers.join(', ')} has unknown availability`);
    const statusPhrase = excludedNotes.length > 0 ? `, while ${excludedNotes.join(' and ')}` : '';
    const promptMsg = `Would you like to assign ${best.member.name} to ${
      activity === 'pick up' ? `pick up ${beneficiary.name}` : `take ${beneficiary.name} to ${activity}`
    } (${dateLabel} at ${formatTime12h(targetStart)})? ${best.member.name} has confirmed availability${statusPhrase}.`;

    return {
      engine: 'deterministic-nlp-fallback',
      intent: 'coordinate_assignment',
      requiresConfirmation: true,
      reply: promptMsg,
      confirmationPrompt: promptMsg,
      recommendedMemberId: best.member.id,
      recommendedMemberName: best.member.name,
      reasoning: [
        `Evaluated personal schedules and household calendar events on ${targetDate} around ${formatTime12h(targetStart)} (including 15m travel buffer).`,
        `${best.member.name} (${best.member.role}) has confirmed availability with no overlapping commitments.`,
        ...(busyMembers.length > 0
          ? [`Excluded ${busyMembers.join(', ')} due to work/schedule conflicts.`]
          : []),
        ...(unknownMembers.length > 0
          ? [`Did not consider ${unknownMembers.join(', ')} because their availability is Unknown.`]
          : []),
        'Confirmation required: GharWise never assumes availability means willingness.',
      ],
      proposedAction: {
        type: 'assign_responsibility',
        title:
          activity === 'pick up'
            ? `Pick up ${beneficiary.name} from swimming`
            : `Take ${beneficiary.name} to ${activity}`,
        assignedToId: best.member.id,
        beneficiaryId: beneficiary.id,
        date: targetDate,
        startTime: targetStart,
        endTime: targetEnd,
        priority: 'High',
        category: 'Coordination',
      },
    };
  }

  if (unknownMembers.length > 0) {
    return {
      engine: 'deterministic-nlp-fallback',
      intent: 'availability_unknown',
      requiresConfirmation: false,
      reply: `Cannot recommend an assignment for ${beneficiary.name}'s ${activity} on ${targetDate} at ${formatTime12h(targetStart)} because no eligible adult has confirmed availability.${
        busyMembers.length > 0 ? ` Busy: ${busyMembers.join(', ')}.` : ''
      } Unknown availability: ${unknownMembers.join(', ')} — ask them to update My Schedule.`,
      reasoning: [
        `Checked personal schedules & household events on ${targetDate} around ${formatTime12h(targetStart)} with 15m travel buffer.`,
        ...(busyMembers.length > 0 ? [`Busy (conflict detected): ${busyMembers.join(', ')}.`] : []),
        `Unknown (no declared availability — never assumed free): ${unknownMembers.join(', ')}.`,
        'GharWise never assigns tasks when availability is unknown.',
      ],
    };
  }

  return {
    engine: 'deterministic-nlp-fallback',
    intent: 'conflict_alert',
    requiresConfirmation: false,
    reply: `Every eligible adult has a scheduling overlap around ${formatTime12h(targetStart)} on ${targetDate}. Would you like to adjust the time or request a swap?`,
    reasoning: [
      `Checked all adult personal schedules and household events on ${targetDate} around ${formatTime12h(targetStart)} with 15m travel buffer.`,
      'No completely conflict-free window found.',
    ],
  };
}

export function extractBillLocally(filename: string, rawText: string): {
  category: BillDocument['category'];
  amount: number;
  dueDate: string;
  extractionMethod: string;
} {
  const combined = `${filename} ${rawText}`.toLowerCase();
  let category: BillDocument['category'] = 'Utilities';
  if (combined.includes('electric') || combined.includes('power') || combined.includes('tata')) {
    category = 'Electricity';
  } else if (combined.includes('internet') || combined.includes('broadband') || combined.includes('fiber')) {
    category = 'Internet';
  } else if (combined.includes('water')) {
    category = 'Water';
  } else if (combined.includes('school') || combined.includes('tuition')) {
    category = 'Education';
  }

  const amtMatch = rawText.match(/(?:₹|rs\.?|inr|\$)?\s*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?)/i);
  const amount = amtMatch ? parseFloat(amtMatch[1].replace(/,/g, '')) : 2150;

  const dateMatch = rawText.match(/(\d{4}-\d{2}-\d{2})/);
  const today = new Date();
  const fallbackDue = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 5)
    .toISOString()
    .slice(0, 10);

  return {
    category,
    amount: Number.isFinite(amount) ? amount : 2150,
    dueDate: dateMatch ? dateMatch[1] : fallbackDue,
    extractionMethod: 'Local Pattern Extractor (Demo Fallback — AWS OCR inactive)',
  };
}
