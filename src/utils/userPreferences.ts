import { AccountPreferences, HouseholdMember } from '../types';

export const DEFAULT_ACCOUNT_PREFERENCES: AccountPreferences = {
  dateFormat: 'DD/MM/YYYY',
  timeFormat: '12h',
  notifications: { taskAssignments: true, calendarUpdates: true, reminders: true },
};

export function normalizePreferredNickname(value?: string | null): string {
  return (value || '').trim().slice(0, 40);
}

/** Resolve the active user's personal Tara nickname without leaking another household member's nickname. */
export function getPreferredNickname(
  member?: Pick<HouseholdMember, 'preferences' | 'displayName' | 'name'> | null,
  fallbackName?: string
): string {
  const custom = normalizePreferredNickname(member?.preferences?.preferredNickname);
  if (custom) return custom;
  const full = (member?.displayName || member?.name || fallbackName || '').trim();
  if (!full) return 'there';
  return full.split(/\s+/)[0] || full;
}

export function formatTimeForPreference(value: string, preference: AccountPreferences['timeFormat']): string {
  const match = /^(\d{2}):(\d{2})$/.exec(value);
  if (!match) return value;
  const hour = Number(match[1]);
  const minute = match[2];
  if (preference === '24h') return `${match[1]}:${minute}`;
  return `${hour % 12 || 12}:${minute} ${hour >= 12 ? 'PM' : 'AM'}`;
}

export function formatDateForPreference(value: string, preference: AccountPreferences['dateFormat']): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) return value;
  const [, year, month, day] = match;
  if (preference === 'YYYY-MM-DD') return value;
  return preference === 'MM/DD/YYYY' ? `${month}/${day}/${year}` : `${day}/${month}/${year}`;
}
