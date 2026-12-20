import { describe, expect, it } from 'vitest';
import { buildTaraDailyBriefing, getTaraGreeting, parseTaraPreferences, TARA_INTRO_STORAGE_KEY, TARA_PREFERENCES_STORAGE_KEY } from '../TaraExperience';
import { getPreferredNickname, normalizePreferredNickname } from '../../../utils/userPreferences';

describe('Tara introduction identity', () => {
  it('stores completion independently for each user and household', () => {
    const aliceHome = TARA_INTRO_STORAGE_KEY('alice', 'home-1');
    expect(aliceHome).not.toBe(TARA_INTRO_STORAGE_KEY('bob', 'home-1'));
    expect(aliceHome).not.toBe(TARA_INTRO_STORAGE_KEY('alice', 'home-2'));
    expect(aliceHome).toContain('home-1');
    expect(aliceHome).toContain('alice');
  });

  it('scopes personality choices to the active user and household', () => {
    expect(TARA_PREFERENCES_STORAGE_KEY('alice', 'home-1')).not.toBe(TARA_PREFERENCES_STORAGE_KEY('alice', 'home-2'));
    expect(TARA_PREFERENCES_STORAGE_KEY('alice', 'home-1')).not.toBe(TARA_PREFERENCES_STORAGE_KEY('bob', 'home-1'));
  });

  it('uses the requested timezone and handles a missing profile name', () => {
    const morning = new Date('2026-12-20T02:00:00.000Z');
    expect(getTaraGreeting('Adwaitha', 'Asia/Kolkata', morning)).toBe('Good morning, Adwaitha!');
    expect(getTaraGreeting('', 'Asia/Kolkata', morning)).toBe('Good morning, there!');
  });

  it('honours quiet companion settings and uses only the supplied permitted briefing facts', () => {
    const base = { name: 'Mira', timeZone: 'Asia/Kolkata', now: new Date('2026-12-20T02:00:00.000Z'), dueTaskCount: 0, pendingDecisionCount: 0, conflictCount: 0 };
    expect(buildTaraDailyBriefing({ ...base, frequency: 'quiet' })).toBeNull();
    expect(buildTaraDailyBriefing({ ...base, dueTaskCount: 2, frequency: 'quiet' })).toContain('2 tasks due today or overdue');
    expect(buildTaraDailyBriefing({ ...base, upcomingEventTitle: 'Family lunch', frequency: 'friendly' })).toContain('Family lunch');
    expect(parseTaraPreferences('{"frequency":"quiet","animationsEnabled":false}')).toMatchObject({ frequency: 'quiet', animationsEnabled: false, popInsEnabled: true });
  });

  it('resolves each user nickname independently and falls back cleanly without overwriting profile names', () => {
    const admin = {
      name: 'Adwaitha Sivaraj',
      displayName: 'Adwaitha Sivaraj',
      preferences: {
        dateFormat: 'DD/MM/YYYY' as const,
        timeFormat: '12h' as const,
        notifications: { taskAssignments: true, calendarUpdates: true, reminders: true },
        preferredNickname: 'Addy',
      },
    };
    const memberWithoutNickname = {
      name: 'Rohan Sivaraj',
      displayName: 'Rohan Sivaraj',
      preferences: {
        dateFormat: 'DD/MM/YYYY' as const,
        timeFormat: '12h' as const,
        notifications: { taskAssignments: true, calendarUpdates: true, reminders: true },
      },
    };
    expect(getPreferredNickname(admin)).toBe('Addy');
    expect(getPreferredNickname(memberWithoutNickname)).toBe('Rohan');
    expect(getPreferredNickname(null)).toBe('there');
    expect(normalizePreferredNickname('   ')).toBe('');
    expect(normalizePreferredNickname('  Buddy  ')).toBe('Buddy');
    expect(normalizePreferredNickname('a'.repeat(60))).toHaveLength(40);
  });
});
