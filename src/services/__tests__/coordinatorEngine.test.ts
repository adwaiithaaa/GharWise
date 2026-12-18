import { describe, expect, it } from 'vitest';
import { createInitialDemoState, getTodayISO } from '../../data/demoData';
import { detectConflicts, runDeterministicCoordinator } from '../coordinatorEngine';
import { filterVisibleEvents, hasPermission } from '../permissions';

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
});
