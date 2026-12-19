import { describe, expect, it } from 'vitest';
import { createInitialDemoState, getTodayISO } from '../../data/demoData';
import {
  buildHouseholdAvailabilityOverview,
  detectConflicts,
  getMemberAvailabilityStatus,
  runDeterministicCoordinator,
} from '../coordinatorEngine';
import { filterVisibleEvents, filterVisibleSchedules, hasPermission } from '../permissions';
import { HouseholdMember, PersonalScheduleEntry } from '../../types';

describe('GharWise Coordinator & Permissions', () => {
  it('recommends Dad for Aarav swimming when Mom is working until 8 PM', () => {
    const state = createInitialDemoState();
    const today = getTodayISO();
    const members = state.members.filter((m) => m.householdId === 'hh-sharma');
    const events = state.events.filter((e) => e.householdId === 'hh-sharma');
    const bills = state.bills.filter((b) => b.householdId === 'hh-sharma');

    const res = runDeterministicCoordinator(
      'Mom has work until 8 PM. Aarav has swimming at 5:30 PM. Dad is free after 5.',
      members,
      events,
      bills,
      today
    );

    expect(res.requiresConfirmation).toBe(true);
    expect(res.recommendedMemberName).toBe('Dad');
    expect(res.confirmationPrompt).toContain('Dad');
    expect(res.proposedAction?.type).toBe('assign_responsibility');
  });

  it('detects schedule overlap including 15m travel buffer', () => {
    const conflicts = detectConflicts(
      [
        {
          id: 'e1',
          householdId: 'hh-sharma',
          title: 'Office Call',
          memberId: 'mem-rohan',
          date: '2026-12-17',
          startTime: '17:00',
          endTime: '17:30',
          category: 'Work',
          recurrence: 'none',
          reminderMinutes: 15,
          visibility: 'full',
          status: 'Confirmed',
        },
      ],
      'mem-rohan',
      '2026-12-17',
      '17:40',
      '18:30',
      15
    );
    expect(conflicts).toHaveLength(1);
  });

  it('enforces RBAC and busy_only schedule visibility', () => {
    expect(hasPermission('Child', 'manage_bills')).toBe(false);
    expect(hasPermission('Admin', 'manage_bills')).toBe(true);

    const state = createInitialDemoState();
    const members = state.members.filter((m) => m.householdId === 'hh-sharma');
    const aarav = members.find((m) => m.id === 'mem-aarav')!;
    const filtered = filterVisibleEvents(state.events, aarav, members);
    const dadHealth = filtered.find((e) => e.id === 'evt-7');
    expect(dadHealth?.isRedacted).toBe(true);
    expect(dadHealth?.title).toContain('Busy');
  });

  it('never defaults missing schedules to Available and resolves Busy / Available / Unknown accurately', () => {
    const mom: HouseholdMember = {
      id: 'mem-1',
      householdId: 'hh-1',
      name: 'Mom',
      displayName: 'Mom',
      email: 'mom@example.com',
      role: 'Admin',
      color: '#236B45',
      avatarBg: '#E6F2EA',
      scheduleVisibility: 'full',
      statusNote: '',
    };

    // No schedules and no events -> Unknown (never Available)
    const missingStatus = getMemberAvailabilityStatus(mom, [], [], '2026-12-21', '14:00');
    expect(missingStatus.status).toBe('Unknown');

    const schedules: PersonalScheduleEntry[] = [
      {
        id: 's-night',
        householdId: 'hh-1',
        memberId: 'mem-1',
        title: 'Overnight On-Call',
        category: 'Work',
        entryType: 'busy',
        date: '2026-12-21',
        startTime: '22:00',
        endTime: '06:00',
        isRecurring: true,
        weekdays: ['mon'],
        startDate: '2026-12-21',
        endDate: '2026-12-31',
      },
      {
        id: 's-avail',
        householdId: 'hh-1',
        memberId: 'mem-1',
        title: 'Morning Available',
        category: 'Personal',
        entryType: 'available',
        date: '2026-12-22',
        startTime: '08:00',
        endTime: '12:00',
        isRecurring: false,
        weekdays: [],
        startDate: '2026-12-22',
      },
    ];

    // Next morning 02:30 overlaps Monday's 22:00-06:00 overnight shift -> Busy
    expect(getMemberAvailabilityStatus(mom, [], schedules, '2026-12-22', '02:30').status).toBe('Busy');

    // 07:00 before declared available window -> Unknown
    expect(getMemberAvailabilityStatus(mom, [], schedules, '2026-12-22', '07:00').status).toBe('Unknown');

    // 09:30 inside declared available window -> Available
    expect(getMemberAvailabilityStatus(mom, [], schedules, '2026-12-22', '09:30').status).toBe('Available');

    // Overnight conflict check via detectConflicts on recurring overnight entry
    const overnightConflicts = detectConflicts(
      [],
      'mem-1',
      '2026-12-22',
      '05:30',
      '06:30',
      0,
      undefined,
      schedules
    );
    expect(overnightConflicts).toHaveLength(1);
    expect(overnightConflicts[0].title).toContain('Overnight On-Call');
  });

  it('prevents AI coordinator from assigning tasks when availability is unknown and respects visibility', () => {
    const members: HouseholdMember[] = [
      {
        id: 'mem-parent',
        householdId: 'hh-1',
        name: 'Rohan',
        displayName: 'Rohan',
        email: 'rohan@example.com',
        role: 'Parent',
        color: '#236B45',
        avatarBg: '#E6F2EA',
        scheduleVisibility: 'full',
        statusNote: '',
      },
      {
        id: 'mem-child',
        householdId: 'hh-1',
        name: 'Aarav',
        displayName: 'Aarav',
        email: 'aarav@example.com',
        role: 'Child',
        color: '#4A8BB8',
        avatarBg: '#E3EFF9',
        scheduleVisibility: 'full',
        statusNote: '',
      },
    ];

    const unknownRes = runDeterministicCoordinator(
      'Who can pick up Aarav at 5:30 PM?',
      members,
      [],
      [],
      '2026-12-22',
      []
    );
    expect(unknownRes.intent).toBe('availability_unknown');
    expect(unknownRes.proposedAction).toBeUndefined();
    expect(unknownRes.recommendedMemberId).toBeUndefined();

    const declaredAvail: PersonalScheduleEntry[] = [
      {
        id: 's-avail-1',
        householdId: 'hh-1',
        memberId: 'mem-parent',
        title: 'Free for pickups',
        category: 'Personal',
        entryType: 'available',
        date: '2026-12-22',
        startTime: '17:00',
        endTime: '19:00',
        isRecurring: false,
        weekdays: [],
        startDate: '2026-12-22',
        visibility: 'busy_only',
      },
    ];

    const availRes = runDeterministicCoordinator(
      'Who can pick up Aarav at 5:30 PM?',
      members,
      [],
      [],
      '2026-12-22',
      declaredAvail
    );
    expect(availRes.intent).toBe('coordinate_assignment');
    expect(availRes.recommendedMemberId).toBe('mem-parent');

    const redacted = filterVisibleSchedules(declaredAvail, members[1], members);
    expect(redacted[0].isRedacted).toBe(true);
    expect(redacted[0].title).toContain('Available');
  });

  it('builds Household Availability Overview with declared windows, separate busy items, conflict flags, and non-Unknown status', () => {
    const mom: HouseholdMember = {
      id: 'mem-mom',
      householdId: 'hh-1',
      name: 'Mom',
      displayName: 'Mom',
      email: 'mom@example.com',
      role: 'Admin',
      color: '#7C6BA8',
      avatarBg: '#EFEAF8',
      scheduleVisibility: 'full',
      statusNote: '',
    };
    const dad: HouseholdMember = {
      id: 'mem-dad',
      householdId: 'hh-1',
      name: 'Dad',
      displayName: 'Dad',
      email: 'dad@example.com',
      role: 'Parent',
      color: '#236B45',
      avatarBg: '#E6F2EA',
      scheduleVisibility: 'full',
      statusNote: '',
    };
    const child: HouseholdMember = {
      id: 'mem-child',
      householdId: 'hh-1',
      name: 'Aarav',
      displayName: 'Aarav',
      email: 'aarav@example.com',
      role: 'Child',
      color: '#4A8BB8',
      avatarBg: '#E3EFF9',
      scheduleVisibility: 'full',
      statusNote: '',
    };

    const schedules: PersonalScheduleEntry[] = [
      {
        id: 'avail-mom-1',
        householdId: 'hh-1',
        memberId: 'mem-mom',
        title: 'Declared Free for Pickups',
        category: 'Personal',
        entryType: 'available',
        date: '2026-12-21',
        startTime: '17:00',
        endTime: '21:00',
        isRecurring: true,
        weekdays: ['mon', 'wed'],
        startDate: '2026-12-21',
        endDate: null,
        visibility: 'full',
      },
      {
        id: 'busy-mom-1',
        householdId: 'hh-1',
        memberId: 'mem-mom',
        title: 'Quick Client Sync',
        category: 'Work',
        entryType: 'busy',
        date: '2026-12-21',
        startTime: '18:00',
        endTime: '19:00',
        isRecurring: false,
        weekdays: [],
        startDate: '2026-12-21',
        visibility: 'full',
      },
      {
        id: 'avail-dad-parents',
        householdId: 'hh-1',
        memberId: 'mem-dad',
        title: 'Parents-only Evening Slot',
        category: 'Personal',
        entryType: 'available',
        date: '2026-12-21',
        startTime: '19:00',
        endTime: '21:00',
        isRecurring: false,
        weekdays: [],
        startDate: '2026-12-21',
        visibility: 'parents_only',
      },
    ];

    // Even at 14:00 on Saturday (outside the Mon/Wed window), status detail reflects declared windows rather than "No availability declared"
    const rightNowSat = getMemberAvailabilityStatus(mom, [], schedules, '2026-12-19', '14:00');
    expect(rightNowSat.status).toBe('Unknown');
    expect(rightNowSat.detail).toContain('declared window');

    // Query Mon 19:30-20:30 as Admin -> Mom Available (even though 17:00-21:00 overlaps 18:00-19:00 busy sync!)
    const overviewAdmin = buildHouseholdAvailabilityOverview(
      [mom, dad, child],
      [],
      filterVisibleSchedules(schedules, mom, [mom, dad, child]),
      '2026-12-21',
      '19:30',
      '20:30'
    );
    const momOv = overviewAdmin.members.find((m) => m.memberId === 'mem-mom')!;
    const dadOv = overviewAdmin.members.find((m) => m.memberId === 'mem-dad')!;
    const childOv = overviewAdmin.members.find((m) => m.memberId === 'mem-child')!;

    expect(momOv.status).toBe('Available');
    expect(momOv.availableWindows).toHaveLength(1);
    expect(momOv.availableWindows[0].hasConflict).toBe(true);
    expect(momOv.availableWindows[0].overlappingConflicts[0].title).toBe('Quick Client Sync');
    expect(momOv.busyCommitments).toHaveLength(1);
    expect(dadOv.status).toBe('Available');
    expect(childOv.status).toBe('Unknown');

    // Query Mon 18:15-18:45 -> Mom is Busy, available window STILL displayed with conflict flagged
    const busyWindowOv = buildHouseholdAvailabilityOverview(
      [mom],
      [],
      schedules,
      '2026-12-21',
      '18:15',
      '18:45'
    );
    expect(busyWindowOv.members[0].status).toBe('Busy');
    expect(busyWindowOv.members[0].availableWindows).toHaveLength(1);
    expect(busyWindowOv.members[0].availableWindows[0].hasConflict).toBe(true);

    // Child viewer cannot see Dad's parents_only available window -> Unknown for Child
    const overviewChild = buildHouseholdAvailabilityOverview(
      [mom, dad, child],
      [],
      filterVisibleSchedules(schedules, child, [mom, dad, child]),
      '2026-12-21',
      '19:30',
      '20:30'
    );
    const dadForChild = overviewChild.members.find((m) => m.memberId === 'mem-dad')!;
    expect(dadForChild.status).toBe('Unknown');
    expect(dadForChild.availableWindows).toHaveLength(0);
  });
});
