import { CalendarEvent, HouseholdMember, HouseholdRole } from '../types';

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
  | 'confirm_ai_suggestion';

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
  ]),
  Member: new Set([
    'create_event',
    'create_task',
    'complete_task',
    'manage_groceries',
    'manage_festivals',
    'use_ai_coordinator',
    'confirm_ai_suggestion',
  ]),
  Child: new Set(['complete_task', 'manage_groceries', 'use_ai_coordinator']),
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
