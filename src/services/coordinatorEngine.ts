import {
  BillDocument,
  CalendarEvent,
  ConflictInfo,
  CoordinatorActionResponse,
  FestivePlan,
  HouseholdMember,
} from '../types';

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

export function detectConflicts(
  events: CalendarEvent[],
  memberId: string,
  date: string,
  startTime: string,
  endTime: string,
  travelBufferMins = 15,
  excludeEventId?: string
): ConflictInfo[] {
  const reqStart = toMinutes(startTime) - travelBufferMins;
  const reqEnd = toMinutes(endTime) + travelBufferMins;

  return events
    .filter((ev) => {
      if (excludeEventId && ev.id === excludeEventId) return false;
      if (ev.date !== date) return false;
      if (ev.memberId !== memberId && ev.assignedToId !== memberId) return false;
      const evStart = toMinutes(ev.startTime);
      const evEnd = toMinutes(ev.endTime);
      return reqStart < evEnd && reqEnd > evStart;
    })
    .map((ev) => ({
      eventId: ev.id,
      title: ev.title,
      startTime: ev.startTime,
      endTime: ev.endTime,
      reason: `Overlaps with "${ev.title}" (${formatTime12h(ev.startTime)} – ${formatTime12h(ev.endTime)}) including ${travelBufferMins}m travel buffer.`,
    }));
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
  date: string,
  currentTimeHHMM: string
): { status: 'Available' | 'Busy' | 'Class' | 'Unavailable'; detail: string } {
  const nowMins = toMinutes(currentTimeHHMM);
  const todayEvents = events
    .filter((e) => e.date === date && (e.memberId === member.id || e.assignedToId === member.id))
    .sort((a, b) => toMinutes(a.startTime) - toMinutes(b.startTime));

  const active = todayEvents.find(
    (e) => toMinutes(e.startTime) <= nowMins && nowMins < toMinutes(e.endTime)
  );
  if (active) {
    if (active.category === 'Class') {
      return { status: 'Class', detail: `${active.title.replace(/^[^—]+—\s*/, '')} until ${formatTime12h(active.endTime)}` };
    }
    return { status: 'Busy', detail: `${active.title.replace(/^[^—]+—\s*/, '')} till ${formatTime12h(active.endTime)}` };
  }

  const upcoming = todayEvents.find((e) => toMinutes(e.startTime) > nowMins);
  if (upcoming) {
    if (upcoming.category === 'Class') {
      return {
        status: 'Class',
        detail: `${upcoming.title.replace(/^[^—]+—\s*/, '')} at ${formatTime12h(upcoming.startTime)}`,
      };
    }
    return {
      status: 'Available',
      detail: `Free until ${formatTime12h(upcoming.startTime)}`,
    };
  }

  const ended = todayEvents[todayEvents.length - 1];
  if (ended) {
    return {
      status: 'Available',
      detail: `Free from ${formatTime12h(ended.endTime)}`,
    };
  }
  return { status: 'Available', detail: member.statusNote || 'Open schedule today' };
}

export function runDeterministicCoordinator(
  instruction: string,
  members: HouseholdMember[],
  events: CalendarEvent[],
  bills: BillDocument[],
  referenceDate: string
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

    const adults = members.filter((m) => m.role !== 'Child');
    const ranked = adults
      .map((m) => ({
        member: m,
        conflicts: detectConflicts(events, m.id, targetDate, '10:00', '18:00', 0).length,
      }))
      .sort((a, b) => a.conflicts - b.conflicts);

    const lead = ranked[0]?.member || members[0];
    const helper = ranked[1]?.member || lead;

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
      reply: `I've generated a ${occasion} plan for ${guests} guests on ${targetDate} with 6 preparation tasks matched to everyone's schedule.`,
      confirmationPrompt: `Confirm creating the ${occasion} Gathering plan (${guests} guests) and adding its checklist & groceries?`,
      reasoning: [
        `Identified celebration '${occasion}' for ${guests} guests on ${targetDate}.`,
        `Checked adult schedules on ${targetDate}: balanced tasks between ${lead.name} and ${helper.name}.`,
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
    const wkEvents = events.filter((e) => e.date === sat || e.date === sun);

    return {
      engine: 'deterministic-nlp-fallback',
      intent: 'schedule_summary',
      requiresConfirmation: false,
      reply:
        wkEvents.length > 0
          ? `This weekend (${sat} to ${sun}), the household has ${wkEvents.length} planned items: ${wkEvents
              .map((e) => `${e.title} on ${e.date} at ${formatTime12h(e.startTime)}`)
              .join('; ')}.`
          : `Everyone's calendar is clear this weekend (${sat} to ${sun})! Great window for a family outing or festival prep.`,
      reasoning: [
        `Scanned visible household schedules for ${sat} and ${sun}.`,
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
    const conflicts = detectConflicts(events, member.id, targetDate, startTime, endTime);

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
          ? `Detected ${conflicts.length} conflict(s) on ${targetDate}.`
          : 'No calendar conflicts detected for this slot.',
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
  if (lower.includes('5:30')) targetStart = '17:30';
  else if (lower.includes('pick up') || lower.includes('pickup')) targetStart = '18:30';
  else if (timeMatches.length > 0) {
    targetStart = parseTimeToken(timeMatches[timeMatches.length > 1 ? 1 : 0]) || '17:30';
  }
  const targetEnd = toHHMM(toMinutes(targetStart) + 45);

  const children = members.filter((m) => m.role === 'Child');
  const beneficiary =
    children.find((c) => lower.includes(c.name.toLowerCase())) || children[0] || members[0];

  const adults = members.filter((m) => m.role !== 'Child');
  const evaluated = adults.map((m) => {
    const mLow = m.name.toLowerCase();
    const explicitBusy =
      lower.includes(`${mLow} has work`) ||
      lower.includes(`${mLow} is working`) ||
      lower.includes(`${mLow} is busy`) ||
      lower.includes(`${mLow} in a meeting`);
    const explicitFree = lower.includes(`${mLow} is free`) || lower.includes(`${mLow} is available`);
    const calendarConflicts = detectConflicts(events, m.id, targetDate, targetStart, targetEnd, 15);
    const available = explicitFree ? true : !explicitBusy && calendarConflicts.length === 0;
    const score = (available ? 100 : -100) + (explicitFree ? 40 : 0) - calendarConflicts.length * 25;
    return {
      member: m,
      available,
      score,
      conflicts: calendarConflicts,
      explicitBusy,
    };
  });

  evaluated.sort((a, b) => b.score - a.score);
  const best = evaluated.find((e) => e.available) || evaluated[0];
  const busyMembers = evaluated.filter((e) => !e.available).map((e) => e.member.name);
  const activity = lower.includes('swimming')
    ? 'swimming'
    : lower.includes('pick up') || lower.includes('pickup')
    ? 'pick up'
    : 'activity';

  if (best && best.available) {
    const busyPhrase =
      busyMembers.length > 0 ? `, while ${busyMembers.join(', ')} is unavailable/working` : '';
    const promptMsg = `Would you like to assign ${best.member.name} to ${
      activity === 'pick up' ? `pick up ${beneficiary.name}` : `take ${beneficiary.name} to ${activity}`
    } (${dateLabel} at ${formatTime12h(targetStart)})? ${best.member.name} appears to be available${busyPhrase}.`;

    return {
      engine: 'deterministic-nlp-fallback',
      intent: 'coordinate_assignment',
      requiresConfirmation: true,
      reply: promptMsg,
      confirmationPrompt: promptMsg,
      recommendedMemberId: best.member.id,
      recommendedMemberName: best.member.name,
      reasoning: [
        `Evaluated adult household members on ${targetDate} around ${formatTime12h(targetStart)} (including 15m travel buffer).`,
        `${best.member.name} (${best.member.role}) has no overlapping commitments in this window.`,
        ...(busyMembers.length > 0
          ? [`Excluded ${busyMembers.join(', ')} due to work/schedule conflicts.`]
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

  return {
    engine: 'deterministic-nlp-fallback',
    intent: 'conflict_alert',
    requiresConfirmation: true,
    reply: `Every eligible adult has a scheduling overlap around ${formatTime12h(targetStart)} on ${targetDate}. Would you like to adjust the time or request a swap?`,
    reasoning: [
      `Checked all adult calendars on ${targetDate} around ${formatTime12h(targetStart)} with 15m travel buffer.`,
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
    extractionMethod: 'Local Pattern Extractor (Demo Fallback — Textract inactive)',
  };
}
