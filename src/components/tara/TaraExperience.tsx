import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useGharWise } from '../../context/GharWiseContext';
import { normalizePreferredNickname } from '../../utils/userPreferences';
import { Tara } from './Tara';
import { TaraAnimation, TaraExpression } from './taraTypes';

export const TARA_INTRO_STORAGE_KEY = (userId: string, householdId: string) =>
  `gharwise.tara.introduction.v1:${encodeURIComponent(householdId)}:${encodeURIComponent(userId)}`;
export type TaraFrequency = 'quiet' | 'friendly' | 'chatty';
export interface TaraPreferences { frequency: TaraFrequency; animationsEnabled: boolean; popInsEnabled: boolean }
export const DEFAULT_TARA_PREFERENCES: TaraPreferences = { frequency: 'friendly', animationsEnabled: true, popInsEnabled: true };
export const TARA_PREFERENCES_STORAGE_KEY = (userId: string, householdId: string) =>
  `gharwise.tara.preferences.v1:${encodeURIComponent(householdId)}:${encodeURIComponent(userId)}`;

export function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false;
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  });
  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const onChange = () => setReduced(mq.matches);
    mq.addEventListener?.('change', onChange);
    return () => mq.removeEventListener?.('change', onChange);
  }, []);
  return reduced;
}

export function useTaraHeroChoreography(options: {
  animated: boolean;
  heroKey: string;
}): {
  expression: TaraExpression;
  animation: TaraAnimation;
  triggerBounce: () => void;
  triggerCelebrate: () => void;
} {
  const { animated, heroKey } = options;
  const reducedMotion = usePrefersReducedMotion();
  const motionActive = animated && !reducedMotion;

  const [phase, setPhase] = useState<'enter' | 'wave' | 'idle' | 'walk' | 'bounce' | 'celebrate'>(
    motionActive ? 'enter' : 'idle'
  );
  const [visible, setVisible] = useState(() =>
    typeof document === 'undefined' ? true : document.visibilityState !== 'hidden'
  );
  const activeKeyRef = useRef<string>('');
  const transientTimerRef = useRef<number | null>(null);

  useEffect(() => {
    if (typeof document === 'undefined') return;
    const onVis = () => setVisible(document.visibilityState !== 'hidden');
    document.addEventListener('visibilitychange', onVis);
    return () => document.removeEventListener('visibilitychange', onVis);
  }, []);

  // Run waddling entrance -> welcoming wave -> idle ONCE per heroKey (never resets on unrelated rerenders)
  useEffect(() => {
    if (!motionActive) {
      setPhase('idle');
      return;
    }
    if (activeKeyRef.current === heroKey) return;
    activeKeyRef.current = heroKey;
    setPhase('enter');
    const waveTimer = window.setTimeout(() => {
      setPhase((curr) => (curr === 'enter' ? 'wave' : curr));
    }, 1150);
    const idleTimer = window.setTimeout(() => {
      setPhase((curr) => (curr === 'wave' || curr === 'enter' ? 'idle' : curr));
    }, 2850);
    return () => {
      window.clearTimeout(waveTimer);
      window.clearTimeout(idleTimer);
    };
  }, [motionActive, heroKey]);

  // Occasional short-distance movement inside the hero when visible & not reduced-motion
  useEffect(() => {
    if (!motionActive || !visible) return;
    const interval = window.setInterval(() => {
      setPhase((curr) => (curr === 'idle' ? 'walk' : curr));
      if (transientTimerRef.current) window.clearTimeout(transientTimerRef.current);
      transientTimerRef.current = window.setTimeout(() => {
        setPhase((curr) => (curr === 'walk' ? 'idle' : curr));
      }, 2700);
    }, 11500);
    return () => {
      window.clearInterval(interval);
      if (transientTimerRef.current) window.clearTimeout(transientTimerRef.current);
    };
  }, [motionActive, visible]);

  const triggerBounce = useCallback(() => {
    if (!motionActive) return;
    if (transientTimerRef.current) window.clearTimeout(transientTimerRef.current);
    setPhase('bounce');
    transientTimerRef.current = window.setTimeout(() => {
      setPhase((curr) => (curr === 'bounce' ? 'idle' : curr));
    }, 950);
  }, [motionActive]);

  const triggerCelebrate = useCallback(() => {
    if (!motionActive) return;
    if (transientTimerRef.current) window.clearTimeout(transientTimerRef.current);
    setPhase('celebrate');
    transientTimerRef.current = window.setTimeout(() => {
      setPhase((curr) => (curr === 'celebrate' ? 'idle' : curr));
    }, 2300);
  }, [motionActive]);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    const onCelebrate = () => triggerCelebrate();
    window.addEventListener('gharwise:tara-celebrate', onCelebrate);
    return () => window.removeEventListener('gharwise:tara-celebrate', onCelebrate);
  }, [triggerCelebrate]);

  if (!motionActive) {
    return { expression: 'happy', animation: 'idle', triggerBounce, triggerCelebrate };
  }

  const expression: TaraExpression =
    phase === 'celebrate' ? 'celebrating' : phase === 'wave' ? 'goodbye' : 'happy';

  return {
    expression,
    animation: phase,
    triggerBounce,
    triggerCelebrate,
  };
}

export function useTaraPreferences(userId: string, householdId: string) {
  const key = TARA_PREFERENCES_STORAGE_KEY(userId, householdId);
  const [preferences, setPreferences] = useState<TaraPreferences>(DEFAULT_TARA_PREFERENCES);
  const [preferencesKey, setPreferencesKey] = useState(key);
  useEffect(() => {
    setPreferences(parseTaraPreferences(window.localStorage.getItem(key)));
    setPreferencesKey(key);
    const sync = (event: Event) => {
      const detail = (event as CustomEvent<{ key: string; preferences: TaraPreferences }>).detail;
      if (detail?.key === key) { setPreferences(detail.preferences); setPreferencesKey(key); }
    };
    window.addEventListener('gharwise:tara-preferences', sync);
    return () => window.removeEventListener('gharwise:tara-preferences', sync);
  }, [key]);
  const savePreferences = (next: TaraPreferences) => {
    setPreferences(next);
    setPreferencesKey(key);
    try { window.localStorage.setItem(key, JSON.stringify(next)); } catch { /* use in-memory preference for this session */ }
    window.dispatchEvent(new CustomEvent('gharwise:tara-preferences', { detail: { key, preferences: next } }));
  };
  return { preferences: preferencesKey === key ? preferences : DEFAULT_TARA_PREFERENCES, savePreferences };
}

export function getTaraLocalDate(date: Date, timeZone: string): string {
  let parts: Intl.DateTimeFormatPart[];
  try { parts = new Intl.DateTimeFormat('en-CA', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(date); }
  catch { parts = new Intl.DateTimeFormat('en-CA', { year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(date); }
  const part = (type: string) => parts.find((item) => item.type === type)?.value || '';
  return `${part('year')}-${part('month')}-${part('day')}`;
}

export function getTaraGreeting(name: string, timeZone: string, date = new Date()): string {
  const safeName = name.trim() || 'there';
  let hour = date.getHours();
  try { hour = Number(new Intl.DateTimeFormat('en-US', { timeZone, hour: '2-digit', hourCycle: 'h23' }).format(date)); } catch { /* use local time */ }
  return `${hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'}, ${safeName}!`;
}

export function parseTaraPreferences(value: string | null): TaraPreferences {
  try { return { ...DEFAULT_TARA_PREFERENCES, ...JSON.parse(value || '{}') }; }
  catch { return DEFAULT_TARA_PREFERENCES; }
}

export function buildTaraDailyBriefing(input: { name: string; timeZone: string; now: Date; dueTaskCount: number; upcomingEventTitle?: string; pendingDecisionCount: number; unreadUpdateCount?: number; conflictCount: number; frequency: TaraFrequency }): string | null {
  const greeting = getTaraGreeting(input.name, input.timeZone, input.now);
  if (input.conflictCount > 0) return `${greeting} I've spotted ${input.conflictCount} scheduling conflict${input.conflictCount === 1 ? '' : 's'} in the events you can see. Want to sort it out?`;
  if (input.dueTaskCount > 0) return `${greeting} You have ${input.dueTaskCount} task${input.dueTaskCount === 1 ? '' : 's'} due today or overdue.`;
  if (input.pendingDecisionCount > 0) return `${greeting} ${input.pendingDecisionCount} coordination item${input.pendingDecisionCount === 1 ? ' is' : 's are'} waiting for your review.`;
  if (input.unreadUpdateCount) return `${greeting} You have ${input.unreadUpdateCount} unread household update${input.unreadUpdateCount === 1 ? '' : 's'}.`;
  if (input.frequency === 'quiet') return null;
  if (input.upcomingEventTitle) return `${greeting} Coming up: ${input.upcomingEventTitle}.`;
  return input.frequency === 'chatty' ? `${greeting} All looks peaceful from here. Anything you'd like to plan?` : `${greeting} I'm here if you'd like a hand with today's plans.`;
}

export const TaraIntroduction: React.FC<{ userId: string; householdId: string }> = ({ userId, householdId }) => {
  const { currentUser, accountPreferences, updateAccountPreferences, workspaceLoading } = useGharWise();
  const { preferences } = useTaraPreferences(userId, householdId);
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState<'ask' | 'confirmed'>('ask');
  const [nicknameInput, setNicknameInput] = useState('');
  const [savedNickname, setSavedNickname] = useState('');
  const [saving, setSaving] = useState(false);
  const storageKey = TARA_INTRO_STORAGE_KEY(userId, householdId);

  useEffect(() => {
    if (!userId || workspaceLoading) {
      setOpen(false);
      return;
    }
    const persistedIntro =
      Boolean(accountPreferences.taraIntroDone) ||
      Boolean(normalizePreferredNickname(accountPreferences.preferredNickname));
    if (persistedIntro) {
      try { window.localStorage.setItem(storageKey, 'complete'); } catch { /* ignore */ }
      setOpen(false);
      return;
    }
    try {
      const done = window.localStorage.getItem(storageKey) === 'complete';
      setOpen(!done);
      if (!done) {
        setStep('ask');
        setNicknameInput('');
        setSavedNickname('');
      }
    } catch {
      setOpen(true);
    }
  }, [storageKey, userId, workspaceLoading, accountPreferences.taraIntroDone, accountPreferences.preferredNickname]);

  const markLocalComplete = () => {
    try { window.localStorage.setItem(storageKey, 'complete'); } catch { /* storage can be disabled */ }
  };

  const handleSaveNickname = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = normalizePreferredNickname(nicknameInput);
    if (!cleaned || saving) return;
    setSaving(true);
    try {
      const ok = await updateAccountPreferences({
        ...accountPreferences,
        preferredNickname: cleaned,
        taraIntroDone: true,
      });
      if (ok) {
        markLocalComplete();
        setSavedNickname(cleaned);
        setStep('confirmed');
      }
    } finally {
      setSaving(false);
    }
  };

  const handleSkip = async () => {
    if (saving) return;
    setSaving(true);
    try {
      await updateAccountPreferences({
        ...accountPreferences,
        taraIntroDone: true,
      });
    } finally {
      markLocalComplete();
      setSaving(false);
      setOpen(false);
    }
  };

  const finishOnboarding = () => {
    markLocalComplete();
    setOpen(false);
  };

  if (!open) return null;

  const fallbackFirst = (currentUser?.displayName || currentUser?.name || '').trim().split(/\s+/)[0];

  return (
    <div className="tara-intro-backdrop" role="presentation">
      <section className="tara-intro" role="dialog" aria-modal="true" aria-label="Meet Tara">
        <div className="tara-intro-art">
          <Tara
            expression={step === 'confirmed' ? 'celebrating' : 'goodbye'}
            animation={step === 'confirmed' ? 'celebrate' : 'wave'}
            size="large"
            animated={preferences.animationsEnabled}
            label="Tara, your GharWise companion"
          />
        </div>
        <div className="tara-intro-copy">
          <p className="tara-intro-eyebrow">Hey there! I&apos;m Tara ✨</p>
          {step === 'ask' ? (
            <>
              <div className="tara-intro-bubble">
                <h2 className="tara-intro-heading">
                  Before we become household buddies, what should I call you?
                </h2>
                <p className="tara-intro-support">
                  I&apos;ll use this nickname in our daily greetings and chats. Your account name and email stay unchanged.
                </p>
              </div>
              <form onSubmit={handleSaveNickname} className="tara-intro-form">
                <input
                  type="text"
                  value={nicknameInput}
                  maxLength={40}
                  autoFocus
                  onChange={(e) => setNicknameInput(e.target.value)}
                  placeholder={fallbackFirst ? `Enter your nickname (e.g. ${fallbackFirst})` : 'Enter your preferred nickname'}
                  aria-label="Preferred nickname"
                  className="tara-intro-input"
                />
                <div className="tara-intro-actions">
                  <button
                    type="submit"
                    disabled={saving || !normalizePreferredNickname(nicknameInput)}
                    className="tara-intro-continue"
                  >
                    {saving ? 'Saving...' : 'Save nickname'}
                  </button>
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() => void handleSkip()}
                    className="tara-intro-skip"
                  >
                    Skip for now
                  </button>
                </div>
                <p className="tara-intro-note">You can update your nickname anytime in Settings.</p>
              </form>
            </>
          ) : (
            <div className="tara-intro-form">
              <div className="tara-intro-bubble">
                <h2 className="tara-intro-heading">
                  Perfect! I&apos;ll call you {savedNickname} from now on!
                </h2>
                <p className="tara-intro-support">
                  Schedules, responsibilities, reminders and family plans? Don&apos;t worry, we&apos;ve got this!
                </p>
              </div>
              <div className="tara-intro-actions">
                <button type="button" onClick={finishOnboarding} autoFocus className="tara-intro-continue">
                  Let&apos;s get started
                </button>
              </div>
            </div>
          )}
        </div>
      </section>
    </div>
  );
};

export const TaraCompanion: React.FC<{
  expression?: TaraExpression;
  animation?: TaraAnimation;
  message: string;
  prompt?: string;
  actionLabel?: string;
  onClick?: () => void;
  onInteract?: () => void;
  size?: 'small' | 'medium';
  className?: string;
}> = ({ expression = 'happy', animation = 'idle', message, prompt, actionLabel = 'Ask Tara', onClick, onInteract, size = 'small', className = '' }) => {
  const { currentUser, currentHousehold } = useGharWise();
  const { preferences } = useTaraPreferences(currentUser.id, currentHousehold.id);
  const navigate = useNavigate();
  const location = useLocation();
  const openPrompt = () => navigate('/coordinator', { state: { taraPrompt: prompt }, replace: location.pathname === '/coordinator' });
  const [messageVisible, setMessageVisible] = useState(true);
  const [interacting, setInteracting] = useState(false);
  useEffect(() => setMessageVisible(true), [message]);
  useEffect(() => {
    if (!interacting) return;
    const timer = window.setTimeout(() => setInteracting(false), 950);
    return () => window.clearTimeout(timer);
  }, [interacting]);
  return <aside className={`tara-companion ${className}`.trim()} aria-label="Tara companion">
    <Tara expression={expression} animation={interacting ? 'bounce' : animation} animated={preferences.animationsEnabled} size={size} message={messageVisible && (preferences.frequency !== 'quiet' || expression === 'alert' || expression === 'concerned') ? message : undefined} interactive label={`Tara: ${actionLabel}`} onInteract={() => { setMessageVisible(true); setInteracting(true); (onClick || onInteract || openPrompt)(); }} />
    {messageVisible && <button type="button" className="tara-dismiss" aria-label="Dismiss Tara's message" onClick={() => setMessageVisible(false)}>×</button>}
    {prompt && <button type="button" className="tara-suggestion" onClick={openPrompt}>{actionLabel}: {prompt}</button>}
  </aside>;
};

export const TaraFloatingCompanion: React.FC<{
  message: string | null;
  prompt: string;
  frequency: TaraFrequency;
  userId: string;
  householdId: string;
  hidden?: boolean;
}> = ({ message, prompt, frequency, userId, householdId, hidden = false }) => {
  const navigate = useNavigate();
  const location = useLocation();
  const { preferences } = useTaraPreferences(userId, householdId);
  const [open, setOpen] = useState(false);
  const [walk, setWalk] = useState(false);
  const [popInVisible, setPopInVisible] = useState(false);
  const briefingDate = getTaraLocalDate(new Date(), Intl.DateTimeFormat().resolvedOptions().timeZone);
  const popInKey = `gharwise.tara.popin.v1:${encodeURIComponent(householdId)}:${encodeURIComponent(userId)}:${briefingDate}`;
  const panelMessage = message || (frequency === 'quiet' ? 'I’m here if you need help.' : 'Want help planning something for your household?');
  useEffect(() => {
    setWalk(true);
    const timer = window.setTimeout(() => setWalk(false), 700);
    return () => window.clearTimeout(timer);
  }, [location.pathname]);
  useEffect(() => {
    if (hidden) {
      setOpen(false);
      setPopInVisible(false);
      return;
    }
    if (!preferences.popInsEnabled || !message || frequency === 'quiet') return;
    try {
      if (window.sessionStorage.getItem(popInKey)) return;
      window.sessionStorage.setItem(popInKey, 'shown');
      setPopInVisible(true);
      const timer = window.setTimeout(() => setPopInVisible(false), 6500);
      return () => window.clearTimeout(timer);
    } catch { /* optional pop-ins stay disabled when session storage is unavailable */ }
  }, [hidden, preferences.popInsEnabled, message, frequency, popInKey]);
  if (hidden) return null;
  return <div className={`tara-floating ${open ? 'is-open' : ''}`}>
    {popInVisible && !open && <div className="tara-popin" role="status"><span>{message}</span><button type="button" aria-label="Dismiss Tara update" onClick={() => setPopInVisible(false)}>×</button></div>}
    {open && <section className="tara-floating-panel" aria-label="Tara household briefing">
      <button type="button" className="tara-floating-close" aria-label="Close Tara companion" onClick={() => setOpen(false)}>×</button>
      <Tara expression="happy" animation={preferences.animationsEnabled ? 'peek' : 'idle'} animated={preferences.animationsEnabled} size="small" message={panelMessage} />
      <p className="tara-floating-caption">Your household companion</p>
      <button type="button" className="tara-floating-action" onClick={() => navigate('/coordinator', { state: { taraPrompt: prompt }, replace: location.pathname === '/coordinator' })}>Ask Tara about this</button>
    </section>}
    <button type="button" className="tara-floating-launcher" aria-label={open ? 'Close Tara companion' : 'Open Tara companion'} aria-expanded={open} onClick={() => setOpen((value) => !value)}>
      <Tara expression="happy" animation={preferences.animationsEnabled ? (walk ? 'walk' : 'idle') : 'idle'} animated={preferences.animationsEnabled} size="small" />
    </button>
  </div>;
};
