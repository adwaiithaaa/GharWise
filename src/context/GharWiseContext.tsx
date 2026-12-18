import React, { createContext, useContext, useEffect, useMemo, useState } from 'react';
import { createInitialDemoState, DemoStoreState, getTodayISO } from '../data/demoData';
import {
  AISuggestion,
  AppNotification,
  BillDocument,
  CalendarEvent,
  ConnectedAccount,
  CoordinatorActionResponse,
  FestivePlan,
  GmailConnectionStatus,
  GroceryItem,
  Household,
  HouseholdMember,
  HouseholdRole,
  HouseholdTask,
  NavSection,
  ReviewQueueItem,
  ScheduleVisibility,
  WhatsAppConnectionStatus,
} from '../types';
import { filterVisibleEvents, hasPermission, Permission } from '../services/permissions';
import {
  addDaysISO,
  detectConflicts,
  extractBillLocally,
  runDeterministicCoordinator,
} from '../services/coordinatorEngine';

interface ToastMessage {
  id: string;
  title: string;
  tone: 'success' | 'info' | 'warning';
}

interface GharWiseContextValue {
  // Auth & Navigation
  isAuthenticated: boolean;
  activeNav: NavSection;
  setActiveNav: (nav: NavSection) => void;
  backendMode: 'local-demo' | 'python-api-demo' | 'aws-connected';
  currentUser: HouseholdMember;
  currentHousehold: Household;
  households: Household[];
  // Household-scoped isolated data
  members: HouseholdMember[];
  visibleEvents: CalendarEvent[];
  allHouseholdEvents: CalendarEvent[];
  tasks: HouseholdTask[];
  suggestions: AISuggestion[];
  groceries: GroceryItem[];
  bills: BillDocument[];
  festivePlans: FestivePlan[];
  notifications: AppNotification[];
  integrations: ConnectedAccount[];
  reviewQueue: ReviewQueueItem[];
  unreadCount: number;
  toasts: ToastMessage[];
  dismissToast: (id: string) => void;
  can: (permission: Permission) => boolean;

  // Auth & Household lifecycle
  signInDemo: (memberId?: string) => void;
  signOut: () => void;
  switchMember: (memberId: string) => void;
  switchHousehold: (householdId: string) => void;
  createHousehold: (householdName: string, founderName: string, email: string) => void;
  joinHouseholdByCode: (inviteCode: string, memberName: string, email: string, role: HouseholdRole) => { ok: boolean; error?: string };

  // Family & Privacy
  inviteMember: (name: string, email: string, role: HouseholdRole) => void;
  updateMemberRole: (memberId: string, role: HouseholdRole) => void;
  updateMemberVisibility: (memberId: string, visibility: ScheduleVisibility) => void;

  // AI Coordinator & Suggestions
  respondToSuggestion: (suggestionId: string, decision: 'accept' | 'modify' | 'reject', overrideMemberId?: string) => void;
  askCoordinator: (instruction: string) => Promise<CoordinatorActionResponse>;
  commitCoordinatorAction: (action: NonNullable<CoordinatorActionResponse['proposedAction']>) => void;

  // Calendar
  addEvent: (event: Omit<CalendarEvent, 'id' | 'householdId'>) => { conflicts: ReturnType<typeof detectConflicts> };
  updateEvent: (event: CalendarEvent) => void;
  deleteEvent: (eventId: string) => void;

  // Tasks
  addTask: (task: Omit<HouseholdTask, 'id' | 'householdId' | 'createdById'>) => void;
  toggleTaskStatus: (taskId: string) => void;
  acceptTaskAssignment: (taskId: string) => void;
  deleteTask: (taskId: string) => void;

  // Groceries
  addGroceryItem: (item: Omit<GroceryItem, 'id' | 'householdId' | 'addedById'>) => { duplicateMerged: boolean };
  toggleGroceryPurchased: (itemId: string) => void;
  deleteGroceryItem: (itemId: string) => void;

  // Bills & Documents
  uploadBillDocument: (title: string, filename: string, rawText: string, recurring: boolean) => BillDocument;
  markBillPaid: (billId: string) => void;

  // Festive Planner
  createFestivePlan: (
    title: string,
    occasion: FestivePlan['occasion'],
    date: string,
    guests: number,
    budget: number
  ) => FestivePlan;
  toggleFestiveChecklistItem: (planId: string, itemId: string) => void;
  assignFestiveChecklistItem: (planId: string, itemId: string, assigneeId: string) => void;

  // Integrations & Notifications
  gmailStatus: GmailConnectionStatus;
  whatsappStatus: WhatsAppConnectionStatus;
  syncingGmail: boolean;
  connectGmail: () => Promise<void>;
  syncGmail: () => Promise<void>;
  disconnectGmail: () => Promise<void>;
  linkWhatsAppPhone: (memberId: string, phone: string) => Promise<void>;
  refreshIntegrations: () => Promise<void>;
  confirmInboxItem: (
    itemId: string,
    action: 'add_to_calendar' | 'create_task' | 'edit' | 'reject' | 'mark_reviewed',
    overrides?: {
      title?: string;
      date?: string;
      startTime?: string;
      endTime?: string;
      location?: string;
      memberId?: string;
      description?: string;
    }
  ) => Promise<void>;
  toggleIntegration: (integrationId: string) => void;
  resolveReviewItem: (itemId: string, approve: boolean) => void;
  addSimulatedWhatsAppForward: (sender: string, text: string) => void;
  markAllNotificationsRead: () => void;
  resetDemoData: () => void;
}

const STORAGE_KEY = 'gharwise_demo_state_v1';
const API_BASE = (import.meta as unknown as { env?: Record<string, string> }).env?.VITE_API_BASE_URL || '';

const GharWiseContext = createContext<GharWiseContextValue | null>(null);

export const GharWiseProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [store, setStore] = useState<DemoStoreState>(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved) return JSON.parse(saved);
    } catch {
      // ignore storage errors
    }
    return createInitialDemoState();
  });

  const [isAuthenticated, setIsAuthenticated] = useState<boolean>(true);
  const [activeNav, setActiveNav] = useState<NavSection>('home');
  const [currentUserId, setCurrentUserId] = useState<string>('mem-adwaitha');
  const [currentHouseholdId, setCurrentHouseholdId] = useState<string>('hh-sharma');
  const [backendMode, setBackendMode] = useState<'local-demo' | 'python-api-demo' | 'aws-connected'>('local-demo');
  const [toasts, setToasts] = useState<ToastMessage[]>([]);
  const [syncingGmail, setSyncingGmail] = useState<boolean>(false);
  const [gmailStatus, setGmailStatus] = useState<GmailConnectionStatus>({
    provider: 'Gmail',
    oauthConfigured: false,
    connectionState: 'disconnected',
    accountEmail: null,
    scope: 'https://www.googleapis.com/auth/gmail.readonly',
  });
  const [whatsappStatus, setWhatsappStatus] = useState<WhatsAppConnectionStatus>({
    provider: 'WhatsApp Business',
    configured: false,
    signatureVerificationEnabled: false,
    connectionState: 'disconnected',
    phoneNumberId: null,
    verifiedMemberPhones: [],
  });

  const pushToast = (title: string, tone: ToastMessage['tone'] = 'success') => {
    const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    setToasts((prev) => [...prev, { id, title, tone }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4200);
  };

  const dismissToast = (id: string) => setToasts((prev) => prev.filter((t) => t.id !== id));

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
    } catch {
      // ignore quota errors
    }
  }, [store]);

  const apiFetch = async (path: string, options: RequestInit = {}) => {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      'X-Household-Id': currentHouseholdId,
      'X-Demo-User-Id': currentUserId,
      ...((options.headers as Record<string, string>) || {}),
    };
    return fetch(`${API_BASE}${path}`, { ...options, headers });
  };

  const refreshIntegrations = async () => {
    try {
      const [healthRes, gmailRes, waRes, inboxRes] = await Promise.all([
        fetch(`${API_BASE}/api/health`),
        apiFetch('/api/integrations/gmail/status'),
        apiFetch('/api/integrations/whatsapp/status'),
        apiFetch('/api/inbox'),
      ]);
      if (healthRes.ok) {
        const h = await healthRes.json();
        setBackendMode(h.mode === 'aws' ? 'aws-connected' : 'python-api-demo');
      }
      if (gmailRes.ok) {
        setGmailStatus(await gmailRes.json());
      }
      if (waRes.ok) {
        setWhatsappStatus(await waRes.json());
      }
      if (inboxRes.ok) {
        const inboxData = await inboxRes.json();
        if (Array.isArray(inboxData.items)) {
          setStore((prev) => ({
            ...prev,
            reviewQueue: [
              ...prev.reviewQueue.filter((r) => r.householdId !== currentHouseholdId),
              ...inboxData.items,
            ],
          }));
        }
      }
    } catch {
      setBackendMode('local-demo');
    }
  };

  useEffect(() => {
    refreshIntegrations();
    const params = new URLSearchParams(window.location.search);
    const gmailParam = params.get('gmail');
    if (gmailParam === 'connected') {
      pushToast(`Gmail connected (${params.get('email') || 'OAuth verified'})`);
      setActiveNav('settings');
      window.history.replaceState({}, '', window.location.pathname);
    } else if (gmailParam === 'error') {
      pushToast(`Gmail connection cancelled or failed: ${params.get('reason') || 'error'}`, 'warning');
      setActiveNav('settings');
      window.history.replaceState({}, '', window.location.pathname);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentHouseholdId, currentUserId]);

  const currentHousehold = useMemo(
    () => store.households.find((h) => h.id === currentHouseholdId) || store.households[0],
    [store.households, currentHouseholdId]
  );

  // STRICT HOUSEHOLD DATA ISOLATION
  const members = useMemo(
    () => store.members.filter((m) => m.householdId === currentHousehold.id),
    [store.members, currentHousehold.id]
  );

  const currentUser = useMemo(
    () => members.find((m) => m.id === currentUserId) || members[0],
    [members, currentUserId]
  );

  const allHouseholdEvents = useMemo(
    () => store.events.filter((e) => e.householdId === currentHousehold.id),
    [store.events, currentHousehold.id]
  );

  const visibleEvents = useMemo(
    () => filterVisibleEvents(allHouseholdEvents, currentUser, members),
    [allHouseholdEvents, currentUser, members]
  );

  const tasks = useMemo(
    () => store.tasks.filter((t) => t.householdId === currentHousehold.id),
    [store.tasks, currentHousehold.id]
  );

  const suggestions = useMemo(
    () => store.suggestions.filter((s) => s.householdId === currentHousehold.id),
    [store.suggestions, currentHousehold.id]
  );

  const groceries = useMemo(
    () => store.groceries.filter((g) => g.householdId === currentHousehold.id),
    [store.groceries, currentHousehold.id]
  );

  const bills = useMemo(
    () => store.bills.filter((b) => b.householdId === currentHousehold.id),
    [store.bills, currentHousehold.id]
  );

  const festivePlans = useMemo(
    () => store.festivePlans.filter((f) => f.householdId === currentHousehold.id),
    [store.festivePlans, currentHousehold.id]
  );

  const notifications = useMemo(
    () => store.notifications.filter((n) => n.householdId === currentHousehold.id),
    [store.notifications, currentHousehold.id]
  );

  const integrations = useMemo(
    () => store.integrations.filter((i) => i.householdId === currentHousehold.id),
    [store.integrations, currentHousehold.id]
  );

  const reviewQueue = useMemo(
    () => store.reviewQueue.filter((r) => r.householdId === currentHousehold.id),
    [store.reviewQueue, currentHousehold.id]
  );

  const unreadCount = useMemo(
    () => notifications.filter((n) => !n.read).length,
    [notifications]
  );

  const can = (permission: Permission) => hasPermission(currentUser?.role, permission);

  const appendNotification = (
    householdId: string,
    title: string,
    message: string,
    type: AppNotification['type'],
    channel = 'In-App + SNS (Demo)'
  ) => {
    const newNotif: AppNotification = {
      id: `not-${Date.now()}-${Math.random().toString(36).slice(2, 5)}`,
      householdId,
      title,
      message,
      type,
      read: false,
      channel,
      createdAt: 'Just now',
    };
    setStore((prev) => ({
      ...prev,
      notifications: [newNotif, ...prev.notifications],
    }));
  };

  const signInDemo = (memberId?: string) => {
    if (memberId) {
      const m = store.members.find((x) => x.id === memberId);
      if (m) {
        setCurrentHouseholdId(m.householdId);
        setCurrentUserId(m.id);
      }
    }
    setIsAuthenticated(true);
    pushToast('Signed in to GharWise workspace');
  };

  const signOut = () => setIsAuthenticated(false);

  const switchMember = (memberId: string) => {
    const m = members.find((x) => x.id === memberId);
    if (!m) return;
    setCurrentUserId(m.id);
    pushToast(`Switched active view to ${m.displayName}`, 'info');
  };

  const switchHousehold = (householdId: string) => {
    const hh = store.households.find((h) => h.id === householdId);
    if (!hh) return;
    const firstMember = store.members.find((m) => m.householdId === householdId);
    setCurrentHouseholdId(householdId);
    if (firstMember) setCurrentUserId(firstMember.id);
    pushToast(`Switched workspace to ${hh.name}`, 'info');
  };

  const createHousehold = (householdName: string, founderName: string, email: string) => {
    const hhId = `hh-${Date.now().toString(36)}`;
    const code = `${householdName.replace(/[^A-Za-z]/g, '').slice(0, 6).toUpperCase() || 'HOME'}-${Math.floor(1000 + Math.random() * 9000)}`;
    const founderId = `mem-${Date.now().toString(36)}`;
    const newHH: Household = {
      id: hhId,
      name: householdName.trim(),
      inviteCode: code,
      timezone: 'Asia/Kolkata',
      currency: 'INR',
      createdAt: new Date().toISOString(),
    };
    const founder: HouseholdMember = {
      id: founderId,
      householdId: hhId,
      name: founderName.trim(),
      displayName: founderName.trim(),
      email: email.trim() || 'admin@gharwise.demo',
      role: 'Admin',
      color: '#236B45',
      avatarBg: '#E6F2EA',
      scheduleVisibility: 'full',
      statusNote: 'Available',
    };
    const defaultIntegrations: ConnectedAccount[] = [
      {
        id: `int-gmail-${hhId}`,
        householdId: hhId,
        provider: 'Gmail',
        status: 'Not Connected',
        accountLabel: 'Connect via Google OAuth',
        scope: 'gmail.readonly (Minimum metadata)',
        enabled: false,
      },
      {
        id: `int-wa-${hhId}`,
        householdId: hhId,
        provider: 'WhatsApp Business',
        status: 'Demo Webhook Ready',
        accountLabel: 'GharWise Forward Bot',
        scope: 'Forwarded messages only',
        enabled: false,
      },
    ];
    setStore((prev) => ({
      ...prev,
      households: [...prev.households, newHH],
      members: [...prev.members, founder],
      integrations: [...prev.integrations, ...defaultIntegrations],
    }));
    setCurrentHouseholdId(hhId);
    setCurrentUserId(founderId);
    setIsAuthenticated(true);
    pushToast(`Created ${newHH.name} (Invite Code: ${code})`);
  };

  const joinHouseholdByCode = (
    inviteCode: string,
    memberName: string,
    email: string,
    role: HouseholdRole
  ) => {
    const clean = inviteCode.trim().toUpperCase();
    const target = store.households.find((h) => h.inviteCode.toUpperCase() === clean);
    if (!target) {
      return { ok: false, error: 'No household matched that invitation code.' };
    }
    const palette = [
      { color: '#236B45', bg: '#E6F2EA' },
      { color: '#4A8BB8', bg: '#E3EFF9' },
      { color: '#D97B48', bg: '#FBECE2' },
      { color: '#7C6BA8', bg: '#EFEAF8' },
    ];
    const pick = palette[store.members.length % palette.length];
    const newMember: HouseholdMember = {
      id: `mem-${Date.now().toString(36)}`,
      householdId: target.id,
      name: memberName.trim(),
      displayName: memberName.trim(),
      email: email.trim() || `${memberName.toLowerCase().replace(/\s+/g, '')}@gharwise.demo`,
      role,
      color: pick.color,
      avatarBg: pick.bg,
      scheduleVisibility: 'full',
      statusNote: 'Recently joined',
    };
    setStore((prev) => ({
      ...prev,
      members: [...prev.members, newMember],
    }));
    setCurrentHouseholdId(target.id);
    setCurrentUserId(newMember.id);
    setIsAuthenticated(true);
    pushToast(`Welcome to ${target.name}, ${newMember.name}!`);
    return { ok: true };
  };

  const inviteMember = (name: string, email: string, role: HouseholdRole) => {
    if (!can('invite_members')) {
      pushToast('Only Admin or Parent members can invite family members.', 'warning');
      return;
    }
    const palette = [
      { color: '#236B45', bg: '#E6F2EA' },
      { color: '#4A8BB8', bg: '#E3EFF9' },
      { color: '#D97B48', bg: '#FBECE2' },
      { color: '#7C6BA8', bg: '#EFEAF8' },
    ];
    const pick = palette[members.length % palette.length];
    const member: HouseholdMember = {
      id: `mem-${Date.now().toString(36)}`,
      householdId: currentHousehold.id,
      name: name.trim(),
      displayName: name.trim(),
      email: email.trim(),
      role,
      color: pick.color,
      avatarBg: pick.bg,
      scheduleVisibility: 'full',
      statusNote: 'Invited to household',
    };
    setStore((prev) => ({ ...prev, members: [...prev.members, member] }));
    appendNotification(
      currentHousehold.id,
      'New Member Added',
      `${member.name} (${role}) joined ${currentHousehold.name}.`,
      'event'
    );
    pushToast(`Added ${member.name} as ${role}`);
  };

  const updateMemberRole = (memberId: string, role: HouseholdRole) => {
    if (!can('manage_roles')) {
      pushToast('Only Admins can change member roles.', 'warning');
      return;
    }
    setStore((prev) => ({
      ...prev,
      members: prev.members.map((m) => (m.id === memberId ? { ...m, role } : m)),
    }));
    pushToast('Updated household member role');
  };

  const updateMemberVisibility = (memberId: string, scheduleVisibility: ScheduleVisibility) => {
    if (memberId !== currentUser.id && !can('manage_roles')) {
      pushToast('You can only update your own schedule visibility.', 'warning');
      return;
    }
    setStore((prev) => ({
      ...prev,
      members: prev.members.map((m) =>
        m.id === memberId ? { ...m, scheduleVisibility } : m
      ),
    }));
    pushToast('Schedule visibility preference saved');
  };

  const respondToSuggestion = (
    suggestionId: string,
    decision: 'accept' | 'modify' | 'reject',
    overrideMemberId?: string
  ) => {
    const sug = suggestions.find((s) => s.id === suggestionId);
    if (!sug) return;

    const assigneeId = overrideMemberId || sug.recommendedMemberId;
    const assignee = members.find((m) => m.id === assigneeId) || currentUser;

    setStore((prev) => {
      const updatedSuggestions = prev.suggestions.map((s) =>
        s.id === suggestionId
          ? { ...s, status: decision === 'reject' ? ('rejected' as const) : ('accepted' as const) }
          : s
      );

      let updatedEvents = prev.events;
      let updatedTasks = prev.tasks;

      if (decision !== 'reject') {
        if (sug.relatedEventId) {
          updatedEvents = prev.events.map((ev) =>
            ev.id === sug.relatedEventId
              ? { ...ev, assignedToId: assignee.id, status: 'Confirmed' as const }
              : ev
          );
        }
        const newTask: HouseholdTask = {
          id: `tsk-${Date.now().toString(36)}`,
          householdId: currentHousehold.id,
          title: `Drop & pick up: ${sug.title.replace(/^Dad can /i, '')}`,
          assignedToId: assignee.id,
          createdById: currentUser.id,
          dueDate: sug.date,
          priority: 'High',
          category: 'Coordination',
          status: 'Pending',
          accepted: assignee.id === currentUser.id,
          notes: 'Created from AI Family Coordinator suggestion after family confirmation.',
        };
        updatedTasks = [newTask, ...prev.tasks];
      }

      return {
        ...prev,
        suggestions: updatedSuggestions,
        events: updatedEvents,
        tasks: updatedTasks,
      };
    });

    if (decision === 'reject') {
      pushToast('Suggestion dismissed — no changes made', 'info');
    } else {
      appendNotification(
        currentHousehold.id,
        'Responsibility Confirmed',
        `${assignee.name} is confirmed for "${sug.title}". EventBridge reminder scheduled 30 mins prior.`,
        'coordination',
        'EventBridge → SNS (Demo)'
      );
      pushToast(`Confirmed! Assigned to ${assignee.name} and notified household.`);
    }
  };

  const askCoordinator = async (instruction: string): Promise<CoordinatorActionResponse> => {
    const today = getTodayISO();
    if (API_BASE) {
      try {
        const res = await fetch(`${API_BASE}/api/ai/coordinate`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-Demo-User-Id': currentUser.id,
            'X-Household-Id': currentHousehold.id,
          },
          body: JSON.stringify({ instruction, referenceDate: today }),
        });
        if (res.ok) {
          return await res.json();
        }
      } catch {
        // Fallback to local deterministic coordinator engine
      }
    }
    return runDeterministicCoordinator(instruction, members, allHouseholdEvents, bills, today);
  };

  const commitCoordinatorAction = (
    action: NonNullable<CoordinatorActionResponse['proposedAction']>
  ) => {
    const today = getTodayISO();
    if (action.type === 'create_event') {
      addEvent({
        title: action.title,
        memberId: action.memberId || currentUser.id,
        assignedToId: action.assignedToId || action.memberId || currentUser.id,
        date: action.date || today,
        startTime: action.startTime || '17:30',
        endTime: action.endTime || '18:30',
        category: (action.category as CalendarEvent['category']) || 'Family',
        recurrence: action.recurrence || 'none',
        reminderMinutes: 30,
        visibility: 'full',
        status: 'Confirmed',
      });
      return;
    }

    if (action.type === 'assign_responsibility' || action.type === 'create_task') {
      const targetId = action.assignedToId || currentUser.id;
      const targetMember = members.find((m) => m.id === targetId);
      addTask({
        title: action.title,
        assignedToId: targetId,
        dueDate: action.dueDate || action.date || today,
        priority: action.priority || 'High',
        category: action.category || 'Coordination',
        status: 'Pending',
        accepted: targetId === currentUser.id,
      });
      appendNotification(
        currentHousehold.id,
        'AI Coordinator Action Confirmed',
        `Assigned "${action.title}" to ${targetMember?.name || 'member'}.`,
        'coordination'
      );
      return;
    }

    if (action.type === 'create_festive_plan') {
      const planDate = action.date || addDaysISO(today, 4);
      const newPlan: FestivePlan = {
        id: `fst-${Date.now().toString(36)}`,
        householdId: currentHousehold.id,
        title: action.title,
        occasion: action.occasion || 'Diwali',
        date: planDate,
        guests: action.guests || 15,
        budget: (action.guests || 15) * 900,
        checklist: (action.tasks || []).map((t, idx) => ({
          id: `fc-${Date.now()}-${idx}`,
          title: t.title,
          assigneeId: t.suggestedAssigneeId,
          completed: false,
          dueDate: planDate,
        })),
      };
      setStore((prev) => ({
        ...prev,
        festivePlans: [newPlan, ...prev.festivePlans],
        events: [
          ...prev.events,
          {
            id: `evt-${Date.now().toString(36)}`,
            householdId: currentHousehold.id,
            title: action.title,
            memberId: currentUser.id,
            assignedToId: currentUser.id,
            date: planDate,
            startTime: '18:00',
            endTime: '22:00',
            category: 'Festival',
            location: 'Home',
            recurrence: 'none',
            reminderMinutes: 120,
            visibility: 'full',
            status: 'Planning',
          },
        ],
      }));
      if (action.groceries?.length) {
        action.groceries.forEach((name) => {
          addGroceryItem({
            name,
            quantity: '1 pack',
            category: 'Festive',
            notes: `For ${action.title}`,
            purchased: false,
            recurring: false,
          });
        });
      }
      pushToast(`Created ${action.title} with checklist & groceries!`);
    }
  };

  const addEvent = (eventData: Omit<CalendarEvent, 'id' | 'householdId'>) => {
    const conflicts = detectConflicts(
      allHouseholdEvents,
      eventData.memberId,
      eventData.date,
      eventData.startTime,
      eventData.endTime
    );
    const newEvent: CalendarEvent = {
      ...eventData,
      id: `evt-${Date.now().toString(36)}`,
      householdId: currentHousehold.id,
    };
    setStore((prev) => ({
      ...prev,
      events: [...prev.events, newEvent],
    }));
    pushToast(
      conflicts.length > 0
        ? `Added "${newEvent.title}" (1 schedule conflict flagged)`
        : `Added "${newEvent.title}" to calendar`,
      conflicts.length > 0 ? 'warning' : 'success'
    );
    return { conflicts };
  };

  const updateEvent = (updated: CalendarEvent) => {
    setStore((prev) => ({
      ...prev,
      events: prev.events.map((e) => (e.id === updated.id ? updated : e)),
    }));
    pushToast(`Updated "${updated.title}"`);
  };

  const deleteEvent = (eventId: string) => {
    setStore((prev) => ({
      ...prev,
      events: prev.events.filter((e) => e.id !== eventId),
    }));
    pushToast('Removed event from calendar', 'info');
  };

  const addTask = (taskData: Omit<HouseholdTask, 'id' | 'householdId' | 'createdById'>) => {
    const newTask: HouseholdTask = {
      ...taskData,
      id: `tsk-${Date.now().toString(36)}`,
      householdId: currentHousehold.id,
      createdById: currentUser.id,
    };
    setStore((prev) => ({ ...prev, tasks: [newTask, ...prev.tasks] }));
    const assignee = members.find((m) => m.id === newTask.assignedToId);
    if (assignee && assignee.id !== currentUser.id) {
      appendNotification(
        currentHousehold.id,
        'New Task Assigned',
        `${currentUser.name} assigned "${newTask.title}" to ${assignee.name}.`,
        'task'
      );
    }
    pushToast(`Added task "${newTask.title}"`);
  };

  const toggleTaskStatus = (taskId: string) => {
    setStore((prev) => ({
      ...prev,
      tasks: prev.tasks.map((t) =>
        t.id === taskId
          ? { ...t, status: t.status === 'Completed' ? 'Pending' : 'Completed' }
          : t
      ),
    }));
  };

  const acceptTaskAssignment = (taskId: string) => {
    setStore((prev) => ({
      ...prev,
      tasks: prev.tasks.map((t) => (t.id === taskId ? { ...t, accepted: true } : t)),
    }));
    pushToast('Task accepted!');
  };

  const deleteTask = (taskId: string) => {
    setStore((prev) => ({ ...prev, tasks: prev.tasks.filter((t) => t.id !== taskId) }));
    pushToast('Task deleted', 'info');
  };

  const addGroceryItem = (itemData: Omit<GroceryItem, 'id' | 'householdId' | 'addedById'>) => {
    const normalized = itemData.name.trim().toLowerCase();
    const existing = groceries.find((g) => g.name.trim().toLowerCase() === normalized);
    if (existing) {
      setStore((prev) => ({
        ...prev,
        groceries: prev.groceries.map((g) =>
          g.id === existing.id
            ? {
                ...g,
                purchased: false,
                quantity: itemData.quantity || g.quantity,
                notes: itemData.notes || g.notes,
              }
            : g
        ),
      }));
      pushToast(`Duplicate prevented: updated existing "${existing.name}"`, 'info');
      return { duplicateMerged: true };
    }
    const newItem: GroceryItem = {
      ...itemData,
      id: `grc-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 5)}`,
      householdId: currentHousehold.id,
      addedById: currentUser.id,
    };
    setStore((prev) => ({ ...prev, groceries: [newItem, ...prev.groceries] }));
    pushToast(`Added "${newItem.name}" to grocery list`);
    return { duplicateMerged: false };
  };

  const toggleGroceryPurchased = (itemId: string) => {
    setStore((prev) => ({
      ...prev,
      groceries: prev.groceries.map((g) =>
        g.id === itemId ? { ...g, purchased: !g.purchased } : g
      ),
    }));
  };

  const deleteGroceryItem = (itemId: string) => {
    setStore((prev) => ({
      ...prev,
      groceries: prev.groceries.filter((g) => g.id !== itemId),
    }));
  };

  const uploadBillDocument = (
    title: string,
    filename: string,
    rawText: string,
    recurring: boolean
  ): BillDocument => {
    const extracted = extractBillLocally(filename, `${title} ${rawText}`);
    const newBill: BillDocument = {
      id: `bil-${Date.now().toString(36)}`,
      householdId: currentHousehold.id,
      title: title.trim() || `${extracted.category} Bill`,
      category: extracted.category,
      amount: extracted.amount,
      dueDate: extracted.dueDate,
      status: 'Upcoming',
      recurring,
      s3Key: `demo/${currentHousehold.id}/${filename}`,
      extractionMethod: extracted.extractionMethod,
      uploadedAt: getTodayISO(),
    };
    setStore((prev) => ({ ...prev, bills: [newBill, ...prev.bills] }));
    appendNotification(
      currentHousehold.id,
      'Bill Extracted & Reminder Set',
      `${newBill.title} (₹${newBill.amount.toLocaleString('en-IN')}) due ${newBill.dueDate}.`,
      'bill'
    );
    pushToast(`Uploaded & extracted "${newBill.title}"`);
    return newBill;
  };

  const markBillPaid = (billId: string) => {
    setStore((prev) => ({
      ...prev,
      bills: prev.bills.map((b) => (b.id === billId ? { ...b, status: 'Paid' } : b)),
    }));
    pushToast('Bill marked as paid');
  };

  const createFestivePlan = (
    title: string,
    occasion: FestivePlan['occasion'],
    date: string,
    guests: number,
    budget: number
  ): FestivePlan => {
    const adults = members.filter((m) => m.role !== 'Child');
    const m1 = adults[0] || currentUser;
    const m2 = adults[1] || m1;
    const m3 = members.find((m) => m.role === 'Child') || m2;

    const newPlan: FestivePlan = {
      id: `fst-${Date.now().toString(36)}`,
      householdId: currentHousehold.id,
      title: title.trim(),
      occasion,
      date,
      guests,
      budget,
      checklist: [
        { id: `fc-${Date.now()}-1`, title: `Buy ${occasion} sweets & gifts`, assigneeId: m1.id, completed: false, dueDate: addDaysISO(date, -2) },
        { id: `fc-${Date.now()}-2`, title: `Buy groceries for ${guests} guests`, assigneeId: m2.id, completed: false, dueDate: addDaysISO(date, -1) },
        { id: `fc-${Date.now()}-3`, title: 'Clean guest rooms & living area', assigneeId: m2.id, completed: false, dueDate: addDaysISO(date, -1) },
        { id: `fc-${Date.now()}-4`, title: 'Prepare decorations & lighting', assigneeId: m3.id, completed: false, dueDate: date },
        { id: `fc-${Date.now()}-5`, title: `Plan food menu (${guests} guests)`, assigneeId: m1.id, completed: false, dueDate: addDaysISO(date, -2) },
        { id: `fc-${Date.now()}-6`, title: 'Arrange dining & seating', assigneeId: m2.id, completed: false, dueDate: date },
      ],
    };

    setStore((prev) => ({
      ...prev,
      festivePlans: [newPlan, ...prev.festivePlans],
      events: [
        ...prev.events,
        {
          id: `evt-${Date.now().toString(36)}`,
          householdId: currentHousehold.id,
          title: newPlan.title,
          memberId: currentUser.id,
          assignedToId: currentUser.id,
          date,
          startTime: '18:00',
          endTime: '22:00',
          category: 'Festival',
          location: 'Home',
          recurrence: 'none',
          reminderMinutes: 120,
          visibility: 'full',
          status: 'Planning',
        },
      ],
    }));
    pushToast(`Created ${newPlan.title} celebration plan!`);
    return newPlan;
  };

  const toggleFestiveChecklistItem = (planId: string, itemId: string) => {
    setStore((prev) => ({
      ...prev,
      festivePlans: prev.festivePlans.map((p) =>
        p.id === planId
          ? {
              ...p,
              checklist: p.checklist.map((c) =>
                c.id === itemId ? { ...c, completed: !c.completed } : c
              ),
            }
          : p
      ),
    }));
  };

  const assignFestiveChecklistItem = (planId: string, itemId: string, assigneeId: string) => {
    setStore((prev) => ({
      ...prev,
      festivePlans: prev.festivePlans.map((p) =>
        p.id === planId
          ? {
              ...p,
              checklist: p.checklist.map((c) =>
                c.id === itemId ? { ...c, assigneeId } : c
              ),
            }
          : p
      ),
    }));
    pushToast('Updated checklist assignment');
  };

  const connectGmail = async () => {
    try {
      const res = await apiFetch('/api/integrations/gmail/auth-url');
      const data = await res.json();
      if (!res.ok) {
        pushToast(data.detail || 'Google OAuth credentials are not configured on backend.', 'warning');
        return;
      }
      if (data.authUrl) {
        window.location.href = data.authUrl;
      }
    } catch {
      pushToast('Start the Python FastAPI backend (port 8000) to connect Gmail OAuth.', 'warning');
    }
  };

  const syncGmail = async () => {
    setSyncingGmail(true);
    try {
      const res = await apiFetch('/api/integrations/gmail/sync', { method: 'POST' });
      const data = await res.json();
      if (!res.ok) {
        pushToast(data.detail || 'Gmail sync failed.', 'warning');
        await refreshIntegrations();
        return;
      }
      await refreshIntegrations();
      pushToast(
        `Scanned ${data.scannedMessages} emails: ${data.createdItems?.length || 0} new review item(s), ${data.duplicatesSkipped || 0} duplicate(s) skipped.`
      );
    } catch {
      pushToast('Unable to reach FastAPI backend for Gmail sync.', 'warning');
    } finally {
      setSyncingGmail(false);
    }
  };

  const disconnectGmail = async () => {
    try {
      const res = await apiFetch('/api/integrations/gmail/disconnect', { method: 'POST' });
      if (res.ok) {
        await refreshIntegrations();
        pushToast('Gmail account disconnected and OAuth tokens removed.', 'info');
      }
    } catch {
      pushToast('Unable to reach FastAPI backend.', 'warning');
    }
  };

  const linkWhatsAppPhone = async (memberId: string, phone: string) => {
    try {
      const res = await apiFetch('/api/integrations/whatsapp/link-phone', {
        method: 'POST',
        body: JSON.stringify({ memberId, phone }),
      });
      if (res.ok) {
        await refreshIntegrations();
        setStore((prev) => ({
          ...prev,
          members: prev.members.map((m) =>
            m.id === memberId ? { ...m, phone, whatsappVerified: true } : m
          ),
        }));
        pushToast('WhatsApp phone linked and verified for household member.');
        return;
      }
      const err = await res.json();
      pushToast(err.detail || 'Failed to link phone.', 'warning');
    } catch {
      setStore((prev) => ({
        ...prev,
        members: prev.members.map((m) =>
          m.id === memberId ? { ...m, phone, whatsappVerified: true } : m
        ),
      }));
      pushToast('Saved phone locally (start FastAPI backend to persist for Cloud API webhooks).', 'info');
    }
  };

  const confirmInboxItem = async (
    itemId: string,
    action: 'add_to_calendar' | 'create_task' | 'edit' | 'reject' | 'mark_reviewed',
    overrides?: {
      title?: string;
      date?: string;
      startTime?: string;
      endTime?: string;
      location?: string;
      memberId?: string;
      description?: string;
    }
  ) => {
    const item = reviewQueue.find((r) => r.id === itemId);
    if (!item) return;

    // Try backend first so server-side deduplication & storage stay authoritative
    try {
      const res = await apiFetch(`/api/inbox/${itemId}/confirm`, {
        method: 'POST',
        body: JSON.stringify({ action, ...overrides }),
      });
      if (res.ok) {
        const result = await res.json();
        if (result.createdEvent) {
          setStore((prev) => ({
            ...prev,
            events: prev.events.some((e) => e.id === result.createdEvent.id)
              ? prev.events
              : [...prev.events, result.createdEvent],
          }));
        }
        if (result.createdTask) {
          setStore((prev) => ({
            ...prev,
            tasks: [result.createdTask, ...prev.tasks],
          }));
        }
        if (result.reviewItem) {
          setStore((prev) => ({
            ...prev,
            reviewQueue: prev.reviewQueue.map((r) =>
              r.id === itemId ? result.reviewItem : r
            ),
          }));
        }
        pushToast(
          result.duplicatePrevented
            ? 'Duplicate prevented: event already exists on calendar'
            : action === 'add_to_calendar'
            ? 'Added confirmed event to household calendar'
            : action === 'create_task'
            ? 'Created household task from inbox item'
            : action === 'edit'
            ? 'Updated extracted details'
            : action === 'reject'
            ? 'Rejected inbox item'
            : 'Marked as reviewed',
          action === 'reject' ? 'info' : 'success'
        );
        return;
      }
    } catch {
      // Offline local fallback
    }

    const updatedItem: ReviewQueueItem = {
      ...item,
      extractedTitle: overrides?.title ?? item.extractedTitle,
      extractedDate: overrides?.date ?? item.extractedDate,
      extractedTime: overrides?.startTime ?? item.extractedTime,
      endTime: overrides?.endTime ?? item.endTime,
      location: overrides?.location ?? item.location,
      suggestedMemberId: overrides?.memberId ?? item.suggestedMemberId,
      description: overrides?.description ?? item.description,
      status:
        action === 'reject'
          ? 'rejected'
          : action === 'mark_reviewed'
          ? 'reviewed'
          : action === 'edit'
          ? item.status
          : 'approved',
    };

    setStore((prev) => ({
      ...prev,
      reviewQueue: prev.reviewQueue.map((r) => (r.id === itemId ? updatedItem : r)),
    }));

    if (action === 'add_to_calendar') {
      addEvent({
        title: updatedItem.extractedTitle,
        memberId: updatedItem.suggestedMemberId || currentUser.id,
        assignedToId: updatedItem.suggestedMemberId || currentUser.id,
        date: updatedItem.extractedDate || getTodayISO(),
        startTime: updatedItem.extractedTime || '09:00',
        endTime: updatedItem.endTime || '10:00',
        location: updatedItem.location,
        category: 'Family',
        recurrence: 'none',
        reminderMinutes: 30,
        visibility: 'full',
        status: 'Confirmed',
      });
    } else if (action === 'create_task') {
      addTask({
        title: updatedItem.extractedTitle,
        assignedToId: updatedItem.suggestedMemberId || currentUser.id,
        dueDate: updatedItem.extractedDate || getTodayISO(),
        priority: updatedItem.extractedType === 'Bill' ? 'High' : 'Medium',
        category: updatedItem.extractedType === 'Bill' ? 'Bills' : 'Inbox',
        status: 'Pending',
        accepted: (updatedItem.suggestedMemberId || currentUser.id) === currentUser.id,
      });
    }
  };

  const toggleIntegration = (integrationId: string) => {
    setStore((prev) => ({
      ...prev,
      integrations: prev.integrations.map((i) =>
        i.id === integrationId
          ? {
              ...i,
              enabled: !i.enabled,
              status: !i.enabled
                ? i.provider === 'Gmail'
                  ? 'Demo Connected'
                  : 'Demo Webhook Ready'
                : 'Paused',
            }
          : i
      ),
    }));
    pushToast('Updated integration setting', 'info');
  };

  const resolveReviewItem = (itemId: string, approve: boolean) => {
    const item = reviewQueue.find((r) => r.id === itemId);
    if (!item) return;

    setStore((prev) => ({
      ...prev,
      reviewQueue: prev.reviewQueue.map((r) =>
        r.id === itemId ? { ...r, status: approve ? 'approved' : 'dismissed' } : r
      ),
    }));

    if (approve) {
      if (item.extractedType === 'Bill') {
        uploadBillDocument(
          item.extractedTitle,
          `${item.extractedTitle.toLowerCase().replace(/\s+/g, '-')}.pdf`,
          `₹${item.extractedAmount || 1500} due ${item.extractedDate}`,
          true
        );
      } else {
        addEvent({
          title: item.extractedTitle,
          memberId: currentUser.id,
          assignedToId: currentUser.id,
          date: item.extractedDate,
          startTime: item.extractedTime || '09:00',
          endTime: '10:00',
          category: 'Class',
          recurrence: 'none',
          reminderMinutes: 30,
          visibility: 'full',
          status: 'Confirmed',
        });
      }
    } else {
      pushToast('Dismissed extracted item from review queue', 'info');
    }
  };

  const addSimulatedWhatsAppForward = (sender: string, text: string) => {
    const timeMatch = text.match(/(\d{1,2}(?::\d{2})?\s*(?:am|pm))/i);
    let parsedTime = '17:00';
    if (timeMatch) {
      const m = timeMatch[1].toLowerCase().match(/(\d{1,2})(?::(\d{2}))?\s*(am|pm)/);
      if (m) {
        let h = parseInt(m[1], 10);
        const min = m[2] || '00';
        if (m[3] === 'pm' && h < 12) h += 12;
        if (m[3] === 'am' && h === 12) h = 0;
        parsedTime = `${String(h).padStart(2, '0')}:${min}`;
      }
    }
    const newItem: ReviewQueueItem = {
      id: `rev-${Date.now().toString(36)}`,
      householdId: currentHousehold.id,
      source: 'WhatsApp Forward',
      sender: `Forwarded by ${sender}`,
      subject: text,
      extractedType: text.toLowerCase().includes('bill') || text.includes('₹') ? 'Bill' : 'Event',
      extractedTitle: text.slice(0, 56),
      extractedDate: addDaysISO(getTodayISO(), 1),
      extractedTime: parsedTime,
      status: 'pending',
    };
    setStore((prev) => ({
      ...prev,
      reviewQueue: [newItem, ...prev.reviewQueue],
    }));
    pushToast('WhatsApp message parsed into Review Queue (awaiting confirmation)');
  };

  const markAllNotificationsRead = () => {
    setStore((prev) => ({
      ...prev,
      notifications: prev.notifications.map((n) =>
        n.householdId === currentHousehold.id ? { ...n, read: true } : n
      ),
    }));
  };

  const resetDemoData = () => {
    const fresh = createInitialDemoState();
    setStore(fresh);
    setCurrentHouseholdId('hh-sharma');
    setCurrentUserId('mem-adwaitha');
    pushToast('Demo household data reset to defaults', 'info');
  };

  return (
    <GharWiseContext.Provider
      value={{
        isAuthenticated,
        activeNav,
        setActiveNav,
        backendMode,
        currentUser,
        currentHousehold,
        households: store.households,
        members,
        visibleEvents,
        allHouseholdEvents,
        tasks,
        suggestions,
        groceries,
        bills,
        festivePlans,
        notifications,
        integrations,
        reviewQueue,
        unreadCount,
        toasts,
        dismissToast,
        can,
        signInDemo,
        signOut,
        switchMember,
        switchHousehold,
        createHousehold,
        joinHouseholdByCode,
        inviteMember,
        updateMemberRole,
        updateMemberVisibility,
        respondToSuggestion,
        askCoordinator,
        commitCoordinatorAction,
        addEvent,
        updateEvent,
        deleteEvent,
        addTask,
        toggleTaskStatus,
        acceptTaskAssignment,
        deleteTask,
        addGroceryItem,
        toggleGroceryPurchased,
        deleteGroceryItem,
        uploadBillDocument,
        markBillPaid,
        createFestivePlan,
        toggleFestiveChecklistItem,
        assignFestiveChecklistItem,
        gmailStatus,
        whatsappStatus,
        syncingGmail,
        connectGmail,
        syncGmail,
        disconnectGmail,
        linkWhatsAppPhone,
        refreshIntegrations,
        confirmInboxItem,
        toggleIntegration,
        resolveReviewItem,
        addSimulatedWhatsAppForward,
        markAllNotificationsRead,
        resetDemoData,
      }}
    >
      {children}
    </GharWiseContext.Provider>
  );
};

export function useGharWise() {
  const ctx = useContext(GharWiseContext);
  if (!ctx) throw new Error('useGharWise must be used inside GharWiseProvider');
  return ctx;
}
