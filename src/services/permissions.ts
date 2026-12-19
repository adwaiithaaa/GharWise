import { CalendarEvent, HouseholdMember, HouseholdRole, PersonalScheduleEntry } from '../types';

export type Permission =
  | 'manage_household'
  | 'invite_members'
  | 'manage_roles'
  | 'manage_integrations'
  | 'create_event'
  | 'edit_any_event'
  | 'create_task'
  | 'assign_any_task'
  | 'complete_task'
  | 'manage_groceries'
  | 'manage_bills'
  | 'manage_festivals'
  | 'use_ai_coordinator'
  | 'confirm_ai_suggestion'
  | 'manage_own_schedule';

const ROLE_MATRIX: Record<HouseholdRole, Set<Permission>> = {
  Admin: new Set([
    'manage_household',
    'invite_members',
    'manage_roles',
    'manage_integrations',
    'create_event',
    'edit_any_event',
    'create_task',
    'assign_any_task',
    'complete_task',
    'manage_groceries',
    'manage_bills',
    'manage_festivals',
    'use_ai_coordinator',
    'confirm_ai_suggestion',
    'manage_own_schedule',
  ]),
  Parent: new Set([
    'invite_members',
    'create_event',
    'edit_any_event',
    'create_task',
    'assign_any_task',
    'complete_task',
    'manage_groceries',
    'manage_bills',
    'manage_festivals',
    'use_ai_coordinator',
    'confirm_ai_suggestion',
    'manage_own_schedule',
  ]),
  Member: new Set([
    'create_event',
    'create_task',
    'complete_task',
    'manage_groceries',
    'manage_festivals',
    'use_ai_coordinator',
    'confirm_ai_suggestion',
    'manage_own_schedule',
  ]),
  Child: new Set(['complete_task', 'manage_groceries', 'use_ai_coordinator', 'manage_own_schedule']),
};

export function hasPermission(role: HouseholdRole | undefined, permission: Permission): boolean {
  if (!role) return false;
  return ROLE_MATRIX[role]?.has(permission) ?? false;
}

export function filterVisibleEvents(
  events: CalendarEvent[],
  viewer: HouseholdMember | undefined,
  members: HouseholdMember[]
): CalendarEvent[] {
  if (!viewer) return [];
  const membersMap = new Map(members.map((m) => [m.id, m]));
  const isParentOrAdmin = viewer.role === 'Admin' || viewer.role === 'Parent';

  return events
    .filter((ev) => ev.householdId === viewer.householdId)
    .map((ev) => {
      if (ev.memberId === viewer.id || ev.assignedToId === viewer.id) {
        return ev;
      }
      const owner = membersMap.get(ev.memberId);
      const visibility = ev.visibility || owner?.scheduleVisibility || 'full';

      if (visibility === 'private') return null;
      if (visibility === 'parents_only') return isParentOrAdmin ? ev : null;
      if (visibility === 'busy_only') {
        return {
          ...ev,
          title: `${owner?.name || 'Member'} — Busy`,
          location: undefined,
          notes: 'Hidden by individual schedule visibility preference',
          isRedacted: true,
        };
      }
      return ev;
    })
    .filter((ev): ev is CalendarEvent => ev !== null);
}

export function filterVisibleSchedules(
  schedules: PersonalScheduleEntry[],
  viewer: HouseholdMember | undefined,
  members: HouseholdMember[]
): PersonalScheduleEntry[] {
  if (!viewer) return [];
  const membersMap = new Map(members.map((m) => [m.id, m]));
  const isParentOrAdmin = viewer.role === 'Admin' || viewer.role === 'Parent';

  return schedules
    .filter((s) => s.householdId === viewer.householdId)
    .map((s) => {
      if (s.memberId === viewer.id) {
        return s;
      }
      const owner = membersMap.get(s.memberId);
      const visibility = s.visibility || owner?.scheduleVisibility || 'full';

      if (visibility === 'private') return null;
      if (visibility === 'parents_only' && !isParentOrAdmin) return null;
      if (visibility === 'busy_only') {
        return {
          ...s,
          title: `${owner?.name || 'Member'} — ${s.entryType === 'available' ? 'Available' : 'Busy'}`,
          notes: 'Hidden by individual schedule visibility preference',
          isRedacted: true,
        };
      }
      return s;
    })
    .filter((s): s is PersonalScheduleEntry => s !== null);
}
