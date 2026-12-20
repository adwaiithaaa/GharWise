import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { createInitialDemoState, DemoStoreState, getTodayISO } from '../data/demoData';
import { AuthenticatedCognitoUser, useAuth } from './AuthContext';
import {
  AISuggestion,
  AppNotification,
  AccountPreferences,
  BillDocument,
  CalendarEvent,
  ConnectedAccount,
  ConflictInfo,
  CoordinatorActionResponse,
  FestivePlan,
  GmailConnectionStatus,
  GroceryItem,
  Household,
  HouseholdAvailabilityOverview,
  HouseholdMember,
  HouseholdRole,
  HouseholdTask,
  NavSection,
  PersonalScheduleEntry,
  ReviewQueueItem,
  ScheduleVisibility,
  WhatsAppConnectionStatus,
} from '../types';
import {
  filterVisibleEvents,
  filterVisibleSchedules,
  hasPermission,
  Permission,
} from '../services/permissions';
import {
  addDaysISO,
  buildHouseholdAvailabilityOverview,
  detectConflicts,
  extractBillLocally,
  runDeterministicCoordinator,
} from '../services/coordinatorEngine';
import {
  ApiError,
  checkHealth,
  confirmSuggestionApi,
  coordinateApi,
  scanSuggestionsApi,
  createEventApi,
  createGroceryApi,
  createHouseholdApi,
  createScheduleApi,
  createTaskApi,
  deleteEventApi,
  deleteTaskApi,
  deleteBillApi,
  deleteAccountApi,
  deleteGroceryApi,
  deleteScheduleApi,
  fetchAvailabilityOverviewApi,
  fetchMemberships,
  fetchWorkspace,
  getApiConfig,
  getBillDownloadUrlApi,
  getBillUploadUrlApi,
  GroceryPayload,
  joinHouseholdApi,
  PersonalSchedulePayload,
  processBillDocumentApi,
  updateBillApi,
  updateGroceryApi,
  updateScheduleApi,
  updateEventApi,
  updateTaskApi,
  updateMemberApi,
  updateProfileApi,
  updatePreferencesApi,
  markNotificationsReadApi,
  createTaraMemoryApi,
  confirmTaraActionApi,
  regenerateHouseholdInviteApi,
  uploadFileToS3PresignedUrl,
  WorkspaceResponse,
} from '../services/api';
import { DEFAULT_ACCOUNT_PREFERENCES } from '../utils/userPreferences';

interface ToastMessage {
  id: string;
  title: string;
  tone: 'success' | 'info' | 'warning';
}

function createEmptyApiState(): DemoStoreState {
  return {
    households: [],
    members: [],
    events: [],
    tasks: [],
    suggestions: [],
    groceries: [],
    bills: [],
    festivePlans: [],
    notifications: [],
    integrations: [],
    reviewQueue: [],
    personalSchedules: [],
  };
}

const FALLBACK_HOUSEHOLD: Household = {
  id: '',
  name: 'No Household Selected',
  inviteCode: '',
  timezone: 'Asia/Kolkata',
  currency: 'INR',
  createdAt: '',
};

const FALLBACK_MEMBER: HouseholdMember = {
  id: '',
  householdId: '',
  name: 'Member',
  displayName: 'Member',
  email: '',
  role: 'Member',
  color: '#236B45',
  avatarBg: '#E6F2EA',
  scheduleVisibility: 'full',
  statusNote: '',
};

interface GharWiseContextValue {
  // Auth & API Mode State
  isAuthenticated: boolean;
  isApiMode: boolean;
  authUser: AuthenticatedCognitoUser | null;
  workspaceLoading: boolean;
  workspaceError: string | null;
  needsHouseholdSetup: boolean;
  memberships: HouseholdMember[];
  retryWorkspaceLoad: () => Promise<void>;
  activeNav: NavSection;
  setActiveNav: (nav: NavSection) => void;
  calendarSection: 'household' | 'my-schedule';
  setCalendarSection: (section: 'household' | 'my-schedule') => void;
  openMySchedule: () => void;
  backendMode: 'local-demo' | 'python-api-demo' | 'aws-connected';
  currentUser: HouseholdMember;
  accountPreferences: AccountPreferences;
  currentHousehold: Household;
  households: Household[];
  // Household-scoped isolated data
  members: HouseholdMember[];
  visibleEvents: CalendarEvent[];
  allHouseholdEvents: CalendarEvent[];
  allHouseholdSchedules: PersonalScheduleEntry[];
  visiblePersonalSchedules: PersonalScheduleEntry[];
  myPersonalSchedules: PersonalScheduleEntry[];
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
  signOut: () => Promise<void>;
  switchMember: (memberId: string) => void;
  switchHousehold: (householdId: string) => void;
  createHousehold: (
    householdName: string,
    founderName: string,
    email: string
  ) => Promise<{ ok: boolean; error?: string }>;
  regenerateHouseholdInvite: () => Promise<{ ok: boolean; error?: string }>;
  joinHouseholdByCode: (
    inviteCode: string,
    memberName: string,
    email: string,
    role: HouseholdRole
  ) => Promise<{ ok: boolean; error?: string }>;

  // Family & Privacy
  inviteMember: (name: string, email: string, role: HouseholdRole) => void;
  updateMemberRole: (memberId: string, role: HouseholdRole) => Promise<boolean>;
  updateMemberVisibility: (memberId: string, visibility: ScheduleVisibility) => Promise<boolean>;
  updateProfile: (displayName: string) => Promise<boolean>;
  updateAccountPreferences: (preferences: AccountPreferences) => Promise<boolean>;
  deleteAccount: () => Promise<{ ok: boolean; error?: string }>;

  // AI Coordinator & Suggestions
  respondToSuggestion: (
    suggestionId: string,
    decision: 'accept' | 'modify' | 'reject',
    overrideMemberId?: string
  ) => Promise<boolean>;
  scanCoordinatorSuggestions: () => Promise<number>;
  askCoordinator: (instruction: string, conversationId?: string, idempotencyKey?: string) => Promise<CoordinatorActionResponse>;
  commitCoordinatorAction: (
    action: NonNullable<CoordinatorActionResponse['proposedAction']>,
    idempotencyKey?: string
  ) => Promise<boolean>;

  // Calendar
  addEvent: (
    event: Omit<CalendarEvent, 'id' | 'householdId'>
  ) => Promise<{ conflicts: ConflictInfo[]; error?: string }>;
  updateEvent: (event: CalendarEvent) => Promise<boolean>;
  deleteEvent: (eventId: string) => Promise<boolean>;

  // Personal Schedules & Availability
  addPersonalSchedule: (
    entry: PersonalSchedulePayload
  ) => Promise<{ ok: boolean; conflicts: ConflictInfo[]; error?: string }>;
  updatePersonalSchedule: (
    scheduleId: string,
    updates: Partial<PersonalSchedulePayload>
  ) => Promise<{ ok: boolean; conflicts: ConflictInfo[]; error?: string }>;
  deletePersonalSchedule: (scheduleId: string) => Promise<{ ok: boolean; error?: string }>;
  queryAvailabilityOverview: (
    date: string,
    startTime: string,
    endTime: string
  ) => Promise<HouseholdAvailabilityOverview | null>;

  // Tasks
  addTask: (
    task: Omit<HouseholdTask, 'id' | 'householdId' | 'createdById'>
  ) => Promise<{ ok: boolean; error?: string }>;
  toggleTaskStatus: (taskId: string) => Promise<boolean>;
  acceptTaskAssignment: (taskId: string) => Promise<boolean>;
  deleteTask: (taskId: string) => Promise<boolean>;

  // Groceries
  addGroceryItem: (
    item: GroceryPayload
  ) => Promise<{ ok: boolean; duplicateMerged: boolean; error?: string }>;
  updateGroceryItem: (
    itemId: string,
    updates: Partial<GroceryPayload>
  ) => Promise<{ ok: boolean; error?: string }>;
  toggleGroceryPurchased: (itemId: string) => Promise<void>;
  deleteGroceryItem: (itemId: string) => Promise<{ ok: boolean; error?: string }>;

  // Bills & Documents
  uploadBillDocument: (
    title: string,
    filename: string,
    rawText: string,
    recurring: boolean,
    file?: File | null,
    onProgress?: (stage: string) => void
  ) => Promise<{ bill: BillDocument | null; error?: string; duplicateMerged?: boolean }>;
  markBillPaid: (billId: string) => Promise<{ ok: boolean; error?: string }>;
  deleteBillDocument: (billId: string) => Promise<{ ok: boolean; error?: string }>;
  openBillDocument: (billId: string) => Promise<{ ok: boolean; error?: string }>;

  // Festive Planner
  createFestivePlan: (
    title: string,
    occasion: FestivePlan['occasion'],
    date: string,
    guests: number,
    budget: number
  ) => FestivePlan | null;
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
  markAllNotificationsRead: () => Promise<boolean>;
  resetDemoData: () => void;
}

const STORAGE_KEY = 'gharwise_demo_state_v1';

const GharWiseContext = createContext<GharWiseContextValue | null>(null);

export const GharWiseProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { authStatus, authUser, logout, updateDisplayName } = useAuth();
  const { useApi: isApiMode, apiBaseUrl: API_BASE } = getApiConfig();

  const [store, setStore] = useState<DemoStoreState>(() => {
    if (isApiMode) {
      return createEmptyApiState();
    }
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved) as Partial<DemoStoreState>;
        const defaults = createInitialDemoState();
        return {
          ...defaults,
          ...parsed,
          personalSchedules: Array.isArray(parsed.personalSchedules)
            ? parsed.personalSchedules
            : defaults.personalSchedules,
        };
      }
    } catch {
      // ignore storage errors
    }
    return createInitialDemoState();
  });

  const isAuthenticated = authStatus === 'authenticated';
  const [activeNav, setActiveNav] = useState<NavSection>('home');
  const [calendarSection, setCalendarSection] = useState<'household' | 'my-schedule'>('household');

  const openMySchedule = useCallback(() => {
    setCalendarSection('my-schedule');
    setActiveNav('calendar');
  }, []);
  const [currentUserId, setCurrentUserId] = useState<string>(isApiMode ? '' : 'mem-adwaitha');
  const [currentHouseholdId, setCurrentHouseholdId] = useState<string>(
    isApiMode ? '' : 'hh-sharma'
  );
  const [memberships, setMemberships] = useState<HouseholdMember[]>([]);
  const [workspaceLoading, setWorkspaceLoading] = useState<boolean>(false);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  const [needsHouseholdSetup, setNeedsHouseholdSetup] = useState<boolean>(false);
  const [backendMode, setBackendMode] = useState<
    'local-demo' | 'python-api-demo' | 'aws-connected'
  >(isApiMode ? 'aws-connected' : 'local-demo');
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

  const pushToast = useCallback((title: string, tone: ToastMessage['tone'] = 'success') => {
    const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    setToasts((prev) => [...prev, { id, title, tone }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4200);
  }, []);

  const dismissToast = (id: string) => setToasts((prev) => prev.filter((t) => t.id !== id));

  // Only persist demo data to localStorage when VITE_USE_API=false
  useEffect(() => {
    if (isApiMode) return;
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
    } catch {
      // ignore quota errors
    }
  }, [store, isApiMode]);

  const handleApiFailure = useCallback(
    async (err: unknown, fallbackMessage: string): Promise<string> => {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          pushToast('Session expired or unauthorized. Please sign in again.', 'warning');
          setStore(createEmptyApiState());
          setMemberships([]);
          setCurrentHouseholdId('');
          setCurrentUserId('');
          await logout();
          return err.message;
        }
        if (err.status === 403) {
          pushToast(err.message || 'Access denied for this household action.', 'warning');
          return err.message;
        }
        pushToast(err.message || fallbackMessage, 'warning');
        return err.message;
      }
      pushToast(fallbackMessage, 'warning');
      return fallbackMessage;
    },
    [logout, pushToast]
  );

  const applyWorkspacePayload = useCallback(
    (ws: WorkspaceResponse, allMemberships: HouseholdMember[]) => {
      const hhList: Household[] =
        allMemberships.length > 1
          ? allMemberships.map((m) => ({
              id: m.householdId,
              name: m.householdId === ws.household.id ? ws.household.name : `Household (${m.householdId})`,
              inviteCode: m.householdId === ws.household.id ? ws.household.inviteCode : '',
              timezone: ws.household.timezone,
              currency: ws.household.currency,
              createdAt: ws.household.createdAt,
            }))
          : ws.households?.length
          ? ws.households
          : [ws.household];

      setStore({
        households: hhList,
        members: ws.members || [],
        events: ws.events || [],
        tasks: ws.tasks || [],
        suggestions: ws.suggestions || [],
        groceries: ws.groceries || [],
        bills: ws.bills || [],
        festivePlans: ws.festivePlans || [],
        notifications: ws.notifications || [],
        integrations: ws.integrations || [],
        reviewQueue: ws.reviewQueue || [],
        personalSchedules: ws.personalSchedules || [],
      });
      setCurrentHouseholdId(ws.household.id);
      if (ws.currentMember?.id) {
        setCurrentUserId(ws.currentMember.id);
      } else if (ws.members?.length) {
        setCurrentUserId(ws.members[0].id);
      }
      setBackendMode(ws.mode === 'aws' ? 'aws-connected' : 'python-api-demo');
      setNeedsHouseholdSetup(false);
      setWorkspaceError(null);
    },
    []
  );

  const hydrateApiWorkspace = useCallback(
    async (explicitHouseholdId?: string | null, joinedMembership?: HouseholdMember) => {
      if (!isApiMode || !isAuthenticated) return;
      setWorkspaceLoading(true);
      setWorkspaceError(null);
      try {
        try {
          const health = await checkHealth();
          setBackendMode(health.mode === 'aws' ? 'aws-connected' : 'python-api-demo');
        } catch {
          // Continue to authenticated API call; error will surface cleanly if backend unreachable
        }

        let { memberships: userMemberships } = await fetchMemberships();
        if (userMemberships.length === 0 && !joinedMembership) {
          // GSI1 is eventually consistent; avoid presenting the Create Household screen
          // immediately after a fresh Cognito membership write.
          for (const delayMs of [150, 350, 700]) {
            await new Promise((resolve) => setTimeout(resolve, delayMs));
            const retry = await fetchMemberships();
            userMemberships = retry.memberships;
            if (userMemberships.length > 0) break;
          }
        }
        if (joinedMembership && !userMemberships.some((m) => m.householdId === joinedMembership.householdId)) {
          userMemberships = [...userMemberships, joinedMembership];
        }
        setMemberships(userMemberships);

        if (userMemberships.length === 0) {
          setStore(createEmptyApiState());
          setCurrentHouseholdId('');
          setCurrentUserId('');
          setNeedsHouseholdSetup(true);
          return;
        }

        // Send X-Household-Id ONLY when user has multiple verified memberships
        let targetHouseholdHeader: string | null = null;
        if (explicitHouseholdId) {
          targetHouseholdHeader = explicitHouseholdId;
        } else if (userMemberships.length > 1) {
          const candidate =
            explicitHouseholdId ||
            (currentHouseholdId &&
            userMemberships.some((m) => m.householdId === currentHouseholdId)
              ? currentHouseholdId
              : userMemberships[0].householdId);
          targetHouseholdHeader = candidate;
        }

        const ws = await fetchWorkspace(targetHouseholdHeader);
        applyWorkspacePayload(ws, userMemberships);
      } catch (err) {
        const msg = await handleApiFailure(
          err,
          'Unable to load your household workspace from the backend API.'
        );
        setWorkspaceError(msg);
      } finally {
        setWorkspaceLoading(false);
      }
    },
    [
      isApiMode,
      isAuthenticated,
      currentHouseholdId,
      applyWorkspacePayload,
      handleApiFailure,
    ]
  );

  // Clear authenticated workspace on sign-out; hydrate when signed in under API mode
  useEffect(() => {
    if (!isApiMode) return;
    if (authStatus === 'unauthenticated') {
      setStore(createEmptyApiState());
      setMemberships([]);
      setCurrentHouseholdId('');
      setCurrentUserId('');
      setWorkspaceError(null);
      setNeedsHouseholdSetup(false);
      setWorkspaceLoading(false);
      return;
    }
    if (authStatus === 'authenticated') {
      hydrateApiWorkspace();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isApiMode, authStatus]);

  // Helper for legacy local FastAPI dev endpoints (used only when isApiMode === false)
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
    if (isApiMode) return;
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
    if (isApiMode) return;
    refreshIntegrations();
    const params = new URLSearchParams(window.location.search);
    const gmailParam = params.get('gmail');
    if (gmailParam === 'connected') {
      pushToast(`Gmail connected (${params.get('email') || 'OAuth verified'})`);
      setActiveNav('settings');
      window.history.replaceState({}, '', window.location.pathname);
    } else if (gmailParam === 'error') {
      pushToast(
        `Gmail connection cancelled or failed: ${params.get('reason') || 'error'}`,
        'warning'
      );
      setActiveNav('settings');
      window.history.replaceState({}, '', window.location.pathname);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isApiMode, currentHouseholdId, currentUserId]);

  const currentHousehold = useMemo(
    () =>
      store.households.find((h) => h.id === currentHouseholdId) ||
      store.households[0] ||
      FALLBACK_HOUSEHOLD,
    [store.households, currentHouseholdId]
  );

  // STRICT HOUSEHOLD DATA ISOLATION
  const members = useMemo(
    () => store.members.filter((m) => m.householdId === currentHousehold.id),
    [store.members, currentHousehold.id]
  );

  const currentUser = useMemo(
    () => members.find((m) => m.id === currentUserId) || members[0] || FALLBACK_MEMBER,
    [members, currentUserId]
  );
  const accountPreferences = currentUser.preferences || DEFAULT_ACCOUNT_PREFERENCES;

  const allHouseholdEvents = useMemo(
    () => store.events.filter((e) => e.householdId === currentHousehold.id),
    [store.events, currentHousehold.id]
  );

  const visibleEvents = useMemo(
    () => filterVisibleEvents(allHouseholdEvents, currentUser, members),
    [allHouseholdEvents, currentUser, members]
  );

  const allHouseholdSchedules = useMemo(
    () =>
      (store.personalSchedules || []).filter((s) => s.householdId === currentHousehold.id),
    [store.personalSchedules, currentHousehold.id]
  );

  const visiblePersonalSchedules = useMemo(
    () => filterVisibleSchedules(allHouseholdSchedules, currentUser, members),
    [allHouseholdSchedules, currentUser, members]
  );

  const myPersonalSchedules = useMemo(
    () => allHouseholdSchedules.filter((s) => s.memberId === currentUser.id),
    [allHouseholdSchedules, currentUser.id]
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
    () => store.notifications.filter((notification) => {
      if (notification.householdId !== currentHousehold.id) return false;
      const preferences = currentUser.preferences?.notifications;
      if (!preferences) return true;
      if (notification.type === 'task' && !preferences.taskAssignments) return false;
      if (notification.type === 'coordination' && !preferences.taskAssignments) return false;
      if (notification.type === 'event' && !preferences.calendarUpdates) return false;
      if (notification.type === 'ai' && !preferences.calendarUpdates) return false;
      if ((notification.title.toLowerCase().includes('reminder') || notification.message.toLowerCase().includes('reminder')) && !preferences.reminders) return false;
      return true;
    }),
    [store.notifications, currentHousehold.id, currentUser.preferences]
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

  // Header helper: only send X-Household-Id when the user belongs to multiple verified households
  const selectedHeaderHouseholdId = useMemo(() => {
    if (!isApiMode) return currentHouseholdId;
    return memberships.length > 1 ? currentHousehold.id : null;
  }, [isApiMode, memberships.length, currentHousehold.id, currentHouseholdId]);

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
    if (isApiMode) return;
    if (memberId) {
      const m = store.members.find((x) => x.id === memberId);
      if (m) {
        setCurrentHouseholdId(m.householdId);
        setCurrentUserId(m.id);
      }
    }
    pushToast('Switched household preview profile');
  };

  const signOut = async () => {
    if (isApiMode) {
      setStore(createEmptyApiState());
      setMemberships([]);
      setCurrentHouseholdId('');
      setCurrentUserId('');
      setWorkspaceError(null);
      setNeedsHouseholdSetup(false);
    }
    await logout();
  };

  const switchMember = (memberId: string) => {
    if (isApiMode) {
      pushToast('Member impersonation is disabled when signed in with Cognito.', 'info');
      return;
    }
    const m = members.find((x) => x.id === memberId);
    if (!m) return;
    setCurrentUserId(m.id);
    pushToast(`Switched active view to ${m.displayName}`, 'info');
  };

  const switchHousehold = (householdId: string) => {
    if (isApiMode) {
      const hasMembership = memberships.some((m) => m.householdId === householdId);
      if (!hasMembership) {
        pushToast('Access denied: you are not a member of that household.', 'warning');
        return;
      }
      setCurrentHouseholdId(householdId);
      hydrateApiWorkspace(householdId);
      return;
    }
    const hh = store.households.find((h) => h.id === householdId);
    if (!hh) return;
    const firstMember = store.members.find((m) => m.householdId === householdId);
    setCurrentHouseholdId(householdId);
    if (firstMember) setCurrentUserId(firstMember.id);
    pushToast(`Switched workspace to ${hh.name}`, 'info');
  };

  const createHousehold = async (
    householdName: string,
    founderName: string,
    email: string
  ): Promise<{ ok: boolean; error?: string }> => {
    if (isApiMode) {
      try {
        const created = await createHouseholdApi({
          name: householdName.trim(),
          founderName: founderName.trim(),
        });
        await hydrateApiWorkspace(created.household.id, created.member);
        pushToast(
          `Created ${created.household.name} (Invite Code: ${created.household.inviteCode})`
        );
        return { ok: true };
      } catch (err) {
        const msg = await handleApiFailure(err, 'Failed to create household.');
        return { ok: false, error: msg };
      }
    }

    const hhId = `hh-${Date.now().toString(36)}`;
    const code = `${
      householdName
        .replace(/[^A-Za-z]/g, '')
        .slice(0, 6)
        .toUpperCase() || 'HOME'
    }-${Math.floor(1000 + Math.random() * 9000)}`;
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
    pushToast(`Created ${newHH.name} (Invite Code: ${code})`);
    return { ok: true };
  };

  const regenerateHouseholdInvite = async (): Promise<{ ok: boolean; error?: string }> => {
    if (!isApiMode) {
      const generated = `HOME-${Math.random().toString(36).slice(2, 10).toUpperCase()}`;
      setStore((prev) => ({
        ...prev,
        households: prev.households.map((household) => household.id === currentHousehold.id
          ? { ...household, inviteCode: generated }
          : household),
      }));
      pushToast('Household invite code regenerated');
      return { ok: true };
    }
    if (!can('manage_household')) {
      const error = 'Only an Admin can regenerate the household invitation code.';
      pushToast(error, 'warning');
      return { ok: false, error };
    }
    try {
      const result = await regenerateHouseholdInviteApi(selectedHeaderHouseholdId);
      setStore((prev) => ({
        ...prev,
        households: prev.households.map((household) => household.id === result.household.id
          ? result.household
          : household),
      }));
      pushToast('Invitation code regenerated. The previous code no longer works.');
      return { ok: true };
    } catch (err) {
      const error = await handleApiFailure(err, 'Could not regenerate the invitation code.');
      return { ok: false, error };
    }
  };

  const joinHouseholdByCode = async (
    inviteCode: string,
    memberName: string,
    email: string,
    role: HouseholdRole
  ): Promise<{ ok: boolean; error?: string }> => {
    if (isApiMode) {
      try {
        const joined = await joinHouseholdApi({
          inviteCode: inviteCode.trim().toUpperCase(),
          name: memberName.trim(),
          role,
        });
        await hydrateApiWorkspace(joined.household.id, joined.member);
        pushToast(`Joined ${joined.household.name}!`);
        return { ok: true };
      } catch (err) {
        const msg = await handleApiFailure(err, 'Could not join household.');
        return { ok: false, error: msg };
      }
    }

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
    pushToast(`Welcome to ${target.name}, ${newMember.name}!`);
    return { ok: true };
  };

  const warnDemoOnlyFeature = (featureName: string) => {
    pushToast(
      `${featureName} is not yet supported on the Lambda API — switch VITE_USE_API=false for local demo mode.`,
      'info'
    );
  };

  const inviteMember = (name: string, email: string, role: HouseholdRole) => {
    if (isApiMode) {
      warnDemoOnlyFeature('Direct member creation (share the household invite code instead)');
      return;
    }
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

  const updateMemberRole = async (memberId: string, role: HouseholdRole): Promise<boolean> => {
    if (!can('manage_roles')) {
      pushToast('Only Admins can change member roles.', 'warning');
      return false;
    }
    if (isApiMode) {
      try {
        const result = await updateMemberApi(memberId, { role }, selectedHeaderHouseholdId);
        setStore((prev) => ({
          ...prev,
          members: prev.members.map((member) => member.id === memberId ? result.member : member),
        }));
        pushToast('Updated household member role');
        return true;
      } catch (err) {
        await handleApiFailure(err, 'Could not update member role. No changes were saved.');
        return false;
      }
    }
    setStore((prev) => ({
      ...prev,
      members: prev.members.map((m) => (m.id === memberId ? { ...m, role } : m)),
    }));
    pushToast('Updated household member role');
    return true;
  };

  const updateMemberVisibility = async (memberId: string, scheduleVisibility: ScheduleVisibility): Promise<boolean> => {
    if (memberId !== currentUser.id && !can('manage_roles')) {
      pushToast('You can only update your own schedule visibility.', 'warning');
      return false;
    }
    if (isApiMode) {
      try {
        const result = await updateMemberApi(memberId, { scheduleVisibility }, selectedHeaderHouseholdId);
        setStore((prev) => ({
          ...prev,
          members: prev.members.map((member) => member.id === memberId ? result.member : member),
        }));
        pushToast('Schedule visibility preference saved');
        return true;
      } catch (err) {
        await handleApiFailure(err, 'Could not save schedule visibility. No changes were saved.');
        return false;
      }
    }
    setStore((prev) => ({
      ...prev,
      members: prev.members.map((m) =>
        m.id === memberId ? { ...m, scheduleVisibility } : m
      ),
    }));
    pushToast('Schedule visibility preference saved');
    return true;
  };

  const updateProfile = async (displayName: string): Promise<boolean> => {
    const normalized = displayName.trim();
    if (!normalized || normalized.length > 80) {
      pushToast('Name must be 1 to 80 characters.', 'warning');
      return false;
    }
    if (isApiMode) {
      const cognitoResult = await updateDisplayName(normalized);
      if (!cognitoResult.ok) {
        pushToast(cognitoResult.error || 'Could not update your Cognito profile.', 'warning');
        return false;
      }
      try {
        const result = await updateProfileApi(normalized, selectedHeaderHouseholdId);
        setStore((prev) => ({
          ...prev,
          members: prev.members.map((member) => member.id === currentUser.id ? result.member : member),
        }));
        pushToast('Profile name updated');
        return true;
      } catch (err) {
        await handleApiFailure(err, 'Cognito saved the name, but the household profile did not update. Retry after reconnecting.');
        return false;
      }
    }
    setStore((prev) => ({
      ...prev,
      members: prev.members.map((member) => member.id === currentUser.id
        ? { ...member, name: normalized, displayName: normalized }
        : member),
    }));
    pushToast('Profile name updated');
    return true;
  };

  const updateAccountPreferences = async (preferences: AccountPreferences): Promise<boolean> => {
    if (isApiMode) {
      try {
        const result = await updatePreferencesApi(preferences, selectedHeaderHouseholdId);
        setStore((prev) => ({
          ...prev,
          members: prev.members.map((member) => member.id === currentUser.id ? result.member : member),
        }));
        pushToast('Preferences saved');
        return true;
      } catch (err) {
        await handleApiFailure(err, 'Could not save preferences.');
        return false;
      }
    }
    setStore((prev) => ({
      ...prev,
      members: prev.members.map((member) => member.id === currentUser.id ? { ...member, preferences } : member),
    }));
    pushToast('Preferences saved');
    return true;
  };

  const deleteAccount = async (): Promise<{ ok: boolean; error?: string }> => {
    try {
      await deleteAccountApi();
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Account deletion failed. Please try again.';
      return { ok: false, error: msg };
    }
    pushToast('Your account has been deleted.');
    await signOut();
    return { ok: true };
  };

  const respondToSuggestion = async (
    suggestionId: string,
    decision: 'accept' | 'modify' | 'reject',
    overrideMemberId?: string
  ) => {
    const sug = suggestions.find((s) => s.id === suggestionId);
    if (!sug) return false;

    if (isApiMode) {
      try {
        const res = await confirmSuggestionApi(
          { suggestionId, decision, assignedToId: overrideMemberId },
          selectedHeaderHouseholdId
        );
        const assigneeId = overrideMemberId || sug.recommendedMemberId;
        const assignee = members.find((m) => m.id === assigneeId) || currentUser;

        setStore((prev) => ({
          ...prev,
          suggestions: prev.suggestions.map((s) =>
            s.id === suggestionId ? res.suggestion : s
          ),
          tasks: res.createdTask ? [res.createdTask, ...prev.tasks] : prev.tasks,
          events:
            decision !== 'reject' && sug.relatedEventId
              ? res.updatedEvent
                ? prev.events.map((ev) =>
                    ev.id === res.updatedEvent!.id ? res.updatedEvent! : ev
                  )
                : prev.events.map((ev) =>
                    ev.id === sug.relatedEventId
                      ? { ...ev, assignedToId: assignee.id, status: 'Confirmed' as const }
                      : ev
                  )
              : prev.events,
        }));
        pushToast(
          decision === 'reject'
            ? 'Suggestion dismissed — no changes made'
            : `Confirmed! Assigned to ${assignee.name}.`,
          decision === 'reject' ? 'info' : 'success'
        );
      } catch (err) {
        await handleApiFailure(err, 'Failed to confirm AI suggestion.');
        return false;
      }
      return true;
    }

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
    return true;
  };

  const scanCoordinatorSuggestions = async (): Promise<number> => {
    const today = getTodayISO();
    if (isApiMode) {
      try {
        const result = await scanSuggestionsApi({ referenceDate: today }, selectedHeaderHouseholdId);
        setStore((prev) => {
          const known = new Set(prev.suggestions.map((suggestion) => suggestion.id));
          return {
            ...prev,
            suggestions: [...prev.suggestions, ...result.suggestions.filter((s) => !known.has(s.id))],
          };
        });
        pushToast(result.created ? `Found ${result.created} new item(s) needing attention` : 'No new coordination gaps found', 'info');
        return result.created;
      } catch (err) {
        await handleApiFailure(err, 'Failed to refresh coordinator suggestions.');
        return 0;
      }
    }

    // Demo scanning is deterministic and only derives suggestions from the
    // current local household state. It never re-adds an existing item.
    const existingKeys = new Set(store.suggestions.map((s) => s.dedupeKey).filter(Boolean));
    const additions: AISuggestion[] = [];
    for (const event of allHouseholdEvents) {
      const key = `demo-event-unassigned:${event.id}`;
      if (event.date < today || event.assignedToId || existingKeys.has(key)) continue;
      additions.push({
        id: `sug-${event.id}`, householdId: currentHousehold.id, title: `Assign ${event.title}`,
        summary: `${event.title} has no assignee on ${event.date}.`, recommendedMemberId: event.memberId,
        recommendedMemberName: members.find((m) => m.id === event.memberId)?.name,
        relatedEventId: event.id, kind: 'event_assignee', dedupeKey: key,
        priority: 'High', date: event.date, startTime: event.startTime, endTime: event.endTime,
        status: 'pending', reasoning: ['This upcoming event has no confirmed assignee.', 'Review and confirm before updating the calendar.'],
        createdAt: new Date().toISOString(),
      });
      existingKeys.add(key);
    }
    for (const task of tasks) {
      const key = `demo-task-unassigned:${task.id}`;
      if (task.status === 'Completed' || task.assignedToId || !task.dueDate || task.dueDate < today || existingKeys.has(key)) continue;
      additions.push({
        id: `sug-${task.id}`, householdId: currentHousehold.id, title: task.title,
        summary: `Task due ${task.dueDate} has no assignee.`, recommendedMemberId: currentUser.id,
        recommendedMemberName: currentUser.name, relatedTaskId: task.id, kind: 'task_unassigned',
        dedupeKey: key, priority: task.priority, date: task.dueDate, startTime: '09:00', endTime: '10:00',
        status: 'pending', reasoning: ['This pending task is unassigned and approaching its due date.', 'Choose an assignee and confirm to create the assignment.'],
        createdAt: new Date().toISOString(),
      });
      existingKeys.add(key);
    }
    if (additions.length) setStore((prev) => ({ ...prev, suggestions: [...prev.suggestions, ...additions] }));
    pushToast(additions.length ? `Found ${additions.length} new item(s) needing attention` : 'No new coordination gaps found', 'info');
    return additions.length;
  };

  const askCoordinator = async (instruction: string, conversationId?: string, idempotencyKey?: string): Promise<CoordinatorActionResponse> => {
    const today = getTodayISO();
    const requestKey = idempotencyKey || `tara-${globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`}`;
    if (isApiMode) {
      try {
        return await coordinateApi(instruction, today, selectedHeaderHouseholdId, conversationId, requestKey);
      } catch (err) {
        const msg = await handleApiFailure(err, 'Failed to query AI Family Coordinator.');
        throw new Error(msg);
      }
    }

    if (API_BASE) {
      try {
        const res = await fetch(`${API_BASE}/api/ai/coordinate`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-Demo-User-Id': currentUser.id,
            'X-Household-Id': currentHousehold.id,
          },
          body: JSON.stringify({ instruction, referenceDate: today, conversationId, idempotencyKey: requestKey }),
        });
        if (res.ok) {
          return await res.json();
        }
      } catch {
        // Fallback to local deterministic coordinator engine in demo mode
      }
    }
    return runDeterministicCoordinator(
      instruction,
      members,
      allHouseholdEvents,
      bills,
      today,
      allHouseholdSchedules
    );
  };

  const commitCoordinatorAction = async (
    action: NonNullable<CoordinatorActionResponse['proposedAction']>,
    idempotencyKey?: string
  ): Promise<boolean> => {
    const today = getTodayISO();
    if (isApiMode || API_BASE) {
      try {
        const key = idempotencyKey || `action-${globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`}`;
        const result = await confirmTaraActionApi(action, key, selectedHeaderHouseholdId, currentUser.id);
        if (!result.applied) {
          if (result.error) pushToast(result.error, 'warning');
          return false;
        }
        setStore((previous) => {
          const nextEvents = [result.createdEvent, result.updatedEvent].filter((item): item is CalendarEvent => Boolean(item));
          const nextTasks = [...(result.createdTasks || []), ...(result.createdTask ? [result.createdTask] : []), ...(result.updatedTask ? [result.updatedTask] : [])];
          const nextGroceries = result.createdGroceries || [];
          return {
            ...previous,
            events: result.createdEvent
              ? [result.createdEvent, ...previous.events.filter((item) => item.id !== result.createdEvent?.id)]
              : nextEvents.length ? previous.events.map((item) => nextEvents.find((next) => next.id === item.id) || item) : previous.events,
            tasks: [...nextTasks.filter((item) => !previous.tasks.some((existing) => existing.id === item.id)), ...previous.tasks.map((item) => nextTasks.find((next) => next.id === item.id) || item)],
            groceries: [...nextGroceries.filter((item) => !previous.groceries.some((existing) => existing.id === item.id)), ...previous.groceries],
            notifications: result.notification && !previous.notifications.some((item) => item.id === result.notification?.id) ? [result.notification, ...previous.notifications] : previous.notifications,
          };
        });
        pushToast(result.message || 'Tara confirmed the action.');
        return true;
      } catch (err) {
        await handleApiFailure(err, 'Tara could not apply that action. Please review the latest household data and try again.');
        return false;
      }
    }
    if (action.type === 'save_memory') {
      if (!action.memoryContent || !action.memoryScope) return false;
      try {
        if (isApiMode) {
          await createTaraMemoryApi({ scope: action.memoryScope, content: action.memoryContent }, selectedHeaderHouseholdId, currentUser.id);
          pushToast('Tara saved that memory', 'success');
          return true;
        }
        if (API_BASE) {
          const response = await fetch(`${API_BASE}/api/tara/memories`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-Demo-User-Id': currentUser.id, 'X-Household-Id': currentHousehold.id },
            body: JSON.stringify({ scope: action.memoryScope, content: action.memoryContent }),
          });
          if (!response.ok) return false;
          pushToast('Tara saved that memory', 'success');
          return true;
        }
      } catch (error) {
        pushToast(error instanceof Error ? error.message : 'Could not save Tara memory', 'warning');
      }
      return false;
    }
    if (action.type === 'reschedule_event' && action.eventId) {
      if (!can('confirm_ai_suggestion')) return false;
      const event = allHouseholdEvents.find((item) => item.id === action.eventId);
      if (!event) return false;
      if (isApiMode) {
        try {
          const result = await updateEventApi(action.eventId, {
            date: action.date || event.date,
            startTime: action.startTime || event.startTime,
            endTime: action.endTime || event.endTime,
          }, selectedHeaderHouseholdId);
          setStore((prev) => ({
            ...prev,
            events: prev.events.map((item) => item.id === result.event.id ? result.event : item),
          }));
          pushToast(`Rescheduled "${result.event.title}" to ${result.event.date} at ${result.event.startTime}.`);
          return true;
        } catch (err) {
          await handleApiFailure(err, 'Failed to reschedule event.');
          return false;
        }
      }
      const updated = { ...event, date: action.date || event.date, startTime: action.startTime || event.startTime, endTime: action.endTime || event.endTime };
      setStore((prev) => ({ ...prev, events: prev.events.map((item) => item.id === event.id ? updated : item) }));
      pushToast(`Rescheduled "${updated.title}". No other household data was changed.`);
      return true;
    }
    if (action.type === 'create_event') {
      const result = await addEvent({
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
      return !result.error;
    }

    if (action.type === 'assign_responsibility' || action.type === 'create_task') {
      const targetId = action.assignedToId || currentUser.id;
      const targetMember = members.find((m) => m.id === targetId);
      const res = await addTask({
        title: action.title,
        assignedToId: targetId,
        dueDate: action.dueDate || action.date || today,
        priority: action.priority || 'High',
        category: action.category || 'Coordination',
        status: 'Pending',
        accepted: targetId === currentUser.id,
      });
      if (!isApiMode && res.ok) {
        appendNotification(
          currentHousehold.id,
          'AI Coordinator Action Confirmed',
          `Assigned "${action.title}" to ${targetMember?.name || 'member'}.`,
          'coordination'
        );
      }
      return res.ok;
    }

    if (action.type === 'create_festive_plan') {
      const planDate = action.date || addDaysISO(today, 4);
      if (isApiMode) {
        await addEvent({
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
        });
        for (const t of action.tasks || []) {
          await addTask({
            title: t.title,
            assignedToId: t.suggestedAssigneeId || currentUser.id,
            dueDate: planDate,
            priority: 'Medium',
            category: 'Festival',
            status: 'Pending',
            accepted: (t.suggestedAssigneeId || currentUser.id) === currentUser.id,
          });
        }
        for (const name of action.groceries || []) {
          await addGroceryItem({
            name,
            quantity: '1',
            unit: 'pack',
            category: 'Festive',
            priority: 'Medium',
            assignedToId: null,
            notes: `For ${action.title}`,
            purchased: false,
            recurring: false,
          });
        }
        pushToast(`Created ${action.title} in Calendar, Tasks & Shared Groceries!`);
        return true;
      }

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
      for (const t of action.tasks || []) {
        await addTask({
          title: t.title,
          assignedToId: t.suggestedAssigneeId || currentUser.id,
          dueDate: planDate,
          priority: 'Medium',
          category: 'Festival',
          status: 'Pending',
          accepted: (t.suggestedAssigneeId || currentUser.id) === currentUser.id,
        });
      }
      if (action.groceries?.length) {
        for (const name of action.groceries) {
          await addGroceryItem({
            name,
            quantity: '1',
            unit: 'pack',
            category: 'Festive',
            priority: 'Medium',
            assignedToId: null,
            notes: `For ${action.title}`,
            purchased: false,
            recurring: false,
          });
        }
      }
      pushToast(`Created ${action.title} in Calendar, Tasks & Groceries!`);
      return true;
    }
    return false;
  };

  const addEvent = async (
    eventData: Omit<CalendarEvent, 'id' | 'householdId'>
  ): Promise<{ conflicts: ConflictInfo[]; error?: string }> => {
    if (isApiMode) {
      try {
        const res = await createEventApi(eventData, selectedHeaderHouseholdId);
        setStore((prev) => ({
          ...prev,
          events: [...prev.events, res.event],
        }));
        pushToast(
          res.conflicts.length > 0
            ? `Added "${res.event.title}" (1 schedule conflict flagged)`
            : `Added "${res.event.title}" to calendar`,
          res.conflicts.length > 0 ? 'warning' : 'success'
        );
        return { conflicts: res.conflicts };
      } catch (err) {
        const msg = await handleApiFailure(err, 'Failed to save event to backend.');
        return { conflicts: [], error: msg };
      }
    }

    const conflicts = detectConflicts(
      allHouseholdEvents,
      eventData.memberId,
      eventData.date,
      eventData.startTime,
      eventData.endTime,
      15,
      undefined,
      allHouseholdSchedules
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

  const updateEvent = async (updated: CalendarEvent): Promise<boolean> => {
    if (isApiMode) {
      try {
        const existing = allHouseholdEvents.find((event) => event.id === updated.id);
        if (!existing) {
          pushToast('This event could not be found. Refresh the calendar and try again.', 'warning');
          return false;
        }
        const keys = ['title', 'memberId', 'assignedToId', 'date', 'startTime', 'endTime', 'category', 'location', 'recurrence', 'reminderMinutes', 'visibility', 'status'] as const;
        const changes = Object.fromEntries(keys.filter((key) => existing[key] !== updated[key]).map((key) => [key, updated[key]])) as Partial<Omit<CalendarEvent, 'id' | 'householdId'>>;
        if (Object.keys(changes).length === 0) return true;
        const result = await updateEventApi(updated.id, changes, selectedHeaderHouseholdId);
        setStore((prev) => ({ ...prev, events: prev.events.map((event) => event.id === updated.id ? result.event : event) }));
        pushToast(`Updated "${result.event.title}"`);
        return true;
      } catch (err) {
        await handleApiFailure(err, 'Could not update event. No changes were saved.');
        return false;
      }
    }
    setStore((prev) => ({
      ...prev,
      events: prev.events.map((e) => (e.id === updated.id ? updated : e)),
    }));
    pushToast(`Updated "${updated.title}"`);
    return true;
  };

  const deleteEvent = async (eventId: string): Promise<boolean> => {
    if (isApiMode) {
      try {
        const result = await deleteEventApi(eventId, selectedHeaderHouseholdId);
        if (!result.deleted) throw new Error('The server did not confirm event deletion.');
        setStore((prev) => ({ ...prev, events: prev.events.filter((event) => event.id !== eventId) }));
        pushToast('Removed event from calendar', 'info');
        return true;
      } catch (err) {
        await handleApiFailure(err, 'Could not delete event. It remains on the calendar.');
        return false;
      }
    }
    setStore((prev) => ({
      ...prev,
      events: prev.events.filter((e) => e.id !== eventId),
    }));
    pushToast('Removed event from calendar', 'info');
    return true;
  };

  const addPersonalSchedule = async (
    entry: PersonalSchedulePayload
  ): Promise<{ ok: boolean; conflicts: ConflictInfo[]; error?: string }> => {
    if (isApiMode) {
      try {
        const res = await createScheduleApi(entry, selectedHeaderHouseholdId);
        setStore((prev) => ({
          ...prev,
          personalSchedules: [...(prev.personalSchedules || []), res.schedule],
        }));
        pushToast(
          res.conflicts.length > 0
            ? `Saved "${res.schedule.title}" (${res.conflicts.length} overlap noted)`
            : `Saved "${res.schedule.title}" to My Schedule`,
          res.conflicts.length > 0 ? 'warning' : 'success'
        );
        return { ok: true, conflicts: res.conflicts };
      } catch (err) {
        const msg = await handleApiFailure(err, 'Failed to save personal schedule.');
        return { ok: false, conflicts: [], error: msg };
      }
    }

    if (!currentUser?.id) {
      return { ok: false, conflicts: [], error: 'No active member selected.' };
    }

    const nowIso = new Date().toISOString();
    const anchorDate = entry.isRecurring ? entry.startDate || entry.date : entry.date || entry.startDate;
    const newEntry: PersonalScheduleEntry = {
      ...entry,
      id: `sched-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 5)}`,
      householdId: currentHousehold.id,
      memberId: currentUser.id,
      date: anchorDate,
      startDate: anchorDate,
      endDate: entry.isRecurring ? entry.endDate || null : null,
      weekdays: entry.isRecurring ? entry.weekdays : [],
      createdAt: nowIso,
      updatedAt: nowIso,
    };
    const conflicts = detectConflicts(
      allHouseholdEvents,
      currentUser.id,
      newEntry.date,
      newEntry.startTime,
      newEntry.endTime,
      0,
      undefined,
      allHouseholdSchedules
    );
    setStore((prev) => ({
      ...prev,
      personalSchedules: [...(prev.personalSchedules || []), newEntry],
    }));
    pushToast(
      conflicts.length > 0
        ? `Saved "${newEntry.title}" (${conflicts.length} overlap noted)`
        : `Saved "${newEntry.title}" to My Schedule`,
      conflicts.length > 0 ? 'warning' : 'success'
    );
    return { ok: true, conflicts };
  };

  const updatePersonalSchedule = async (
    scheduleId: string,
    updates: Partial<PersonalSchedulePayload>
  ): Promise<{ ok: boolean; conflicts: ConflictInfo[]; error?: string }> => {
    const existing = allHouseholdSchedules.find((s) => s.id === scheduleId);
    if (!existing) {
      return { ok: false, conflicts: [], error: 'Personal schedule entry not found.' };
    }
    if (existing.memberId !== currentUser.id) {
      const msg = 'You can only edit your own personal schedule entries.';
      pushToast(msg, 'warning');
      return { ok: false, conflicts: [], error: msg };
    }

    if (isApiMode) {
      try {
        const res = await updateScheduleApi(scheduleId, updates, selectedHeaderHouseholdId);
        setStore((prev) => ({
          ...prev,
          personalSchedules: (prev.personalSchedules || []).map((s) =>
            s.id === scheduleId ? res.schedule : s
          ),
        }));
        pushToast(`Updated "${res.schedule.title}"`);
        return { ok: true, conflicts: res.conflicts };
      } catch (err) {
        const msg = await handleApiFailure(err, 'Failed to update personal schedule.');
        return { ok: false, conflicts: [], error: msg };
      }
    }

    const merged: PersonalScheduleEntry = {
      ...existing,
      ...updates,
      id: existing.id,
      householdId: existing.householdId,
      memberId: existing.memberId,
      updatedAt: new Date().toISOString(),
    };
    const anchorDate = merged.isRecurring
      ? merged.startDate || merged.date
      : merged.date || merged.startDate;
    merged.date = anchorDate;
    merged.startDate = anchorDate;
    if (!merged.isRecurring) {
      merged.weekdays = [];
      merged.endDate = null;
    }
    const conflicts = detectConflicts(
      allHouseholdEvents,
      currentUser.id,
      merged.date,
      merged.startTime,
      merged.endTime,
      0,
      undefined,
      allHouseholdSchedules,
      scheduleId
    );
    setStore((prev) => ({
      ...prev,
      personalSchedules: (prev.personalSchedules || []).map((s) =>
        s.id === scheduleId ? merged : s
      ),
    }));
    pushToast(`Updated "${merged.title}"`);
    return { ok: true, conflicts };
  };

  const deletePersonalSchedule = async (
    scheduleId: string
  ): Promise<{ ok: boolean; error?: string }> => {
    const existing = allHouseholdSchedules.find((s) => s.id === scheduleId);
    if (!existing) {
      return { ok: false, error: 'Personal schedule entry not found.' };
    }
    if (existing.memberId !== currentUser.id) {
      const msg = 'You can only delete your own personal schedule entries.';
      pushToast(msg, 'warning');
      return { ok: false, error: msg };
    }

    if (isApiMode) {
      try {
        await deleteScheduleApi(scheduleId, selectedHeaderHouseholdId);
        setStore((prev) => ({
          ...prev,
          personalSchedules: (prev.personalSchedules || []).filter((s) => s.id !== scheduleId),
        }));
        pushToast('Deleted schedule entry', 'info');
        return { ok: true };
      } catch (err) {
        const msg = await handleApiFailure(err, 'Failed to delete personal schedule.');
        return { ok: false, error: msg };
      }
    }

    setStore((prev) => ({
      ...prev,
      personalSchedules: (prev.personalSchedules || []).filter((s) => s.id !== scheduleId),
    }));
    pushToast('Deleted schedule entry', 'info');
    return { ok: true };
  };

  const queryAvailabilityOverview = useCallback(
    async (
      date: string,
      startTime: string,
      endTime: string
    ): Promise<HouseholdAvailabilityOverview | null> => {
      if (isApiMode) {
        try {
          return await fetchAvailabilityOverviewApi(
            { date, startTime, endTime },
            selectedHeaderHouseholdId
          );
        } catch (err) {
          await handleApiFailure(err, 'Unable to load household availability overview.');
          return null;
        }
      }

      return buildHouseholdAvailabilityOverview(
        members,
        visibleEvents,
        visiblePersonalSchedules,
        date,
        startTime,
        endTime,
        0
      );
    },
    [
      handleApiFailure,
      isApiMode,
      members,
      selectedHeaderHouseholdId,
      visibleEvents,
      visiblePersonalSchedules,
    ]
  );

  const addTask = async (
    taskData: Omit<HouseholdTask, 'id' | 'householdId' | 'createdById'>
  ): Promise<{ ok: boolean; error?: string }> => {
    if (isApiMode) {
      try {
        const res = await createTaskApi(taskData, selectedHeaderHouseholdId);
        setStore((prev) => ({ ...prev, tasks: [res.task, ...prev.tasks] }));
        pushToast(`Added task "${res.task.title}"`);
        return { ok: true };
      } catch (err) {
        const msg = await handleApiFailure(err, 'Failed to create task.');
        return { ok: false, error: msg };
      }
    }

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
    return { ok: true };
  };

  const toggleTaskStatus = async (taskId: string): Promise<boolean> => {
    const existing = tasks.find((task) => task.id === taskId);
    if (!existing) {
      pushToast('This task could not be found. Refresh the task list and try again.', 'warning');
      return false;
    }
    const status: HouseholdTask['status'] = existing.status === 'Completed' ? 'Pending' : 'Completed';
    if (isApiMode) {
      try {
        const result = await updateTaskApi(taskId, { status }, selectedHeaderHouseholdId);
        setStore((prev) => ({
          ...prev,
          tasks: prev.tasks.map((task) => task.id === taskId ? result.task : task),
        }));
        pushToast(status === 'Completed' ? `Completed "${result.task.title}"` : `Reopened "${result.task.title}"`, 'success');
        if (status === 'Completed' && typeof window !== 'undefined') {
          window.dispatchEvent(new CustomEvent('gharwise:tara-celebrate', { detail: { reason: 'task_completed', title: result.task.title } }));
        }
        return true;
      } catch (err) {
        if (err instanceof ApiError && err.status === 400) {
          pushToast(`Task update rejected: ${err.message}`, 'warning');
        } else if (err instanceof ApiError && err.status === 403) {
          pushToast(`You do not have permission to update this task: ${err.message}`, 'warning');
        } else if (err instanceof ApiError && err.status === 404) {
          pushToast('This task no longer exists. Refresh the task list.', 'warning');
        } else if (err instanceof ApiError && err.code === 'NETWORK') {
          pushToast('Could not reach GharWise. Check your connection; the task was not changed.', 'warning');
        } else {
          await handleApiFailure(err, 'Could not update task status. The task was not changed.');
        }
        return false;
      }
    }
    setStore((prev) => ({
      ...prev,
      tasks: prev.tasks.map((task) => task.id === taskId ? { ...task, status } : task),
    }));
    if (status === 'Completed' && typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent('gharwise:tara-celebrate', { detail: { reason: 'task_completed', title: existing.title } }));
    }
    return true;
  };

  const acceptTaskAssignment = async (taskId: string): Promise<boolean> => {
    const task = tasks.find((item) => item.id === taskId);
    if (!task) return false;
    if (isApiMode) {
      try {
        const result = await updateTaskApi(taskId, { accepted: true }, selectedHeaderHouseholdId);
        setStore((prev) => ({ ...prev, tasks: prev.tasks.map((item) => item.id === taskId ? result.task : item) }));
        pushToast('Task accepted!');
        if (typeof window !== 'undefined') {
          window.dispatchEvent(new CustomEvent('gharwise:tara-celebrate', { detail: { reason: 'task_accepted', title: result.task.title } }));
        }
        return true;
      } catch (err) {
        await handleApiFailure(err, 'Could not accept task assignment.');
        return false;
      }
    }
    setStore((prev) => ({
      ...prev,
      tasks: prev.tasks.map((t) => (t.id === taskId ? { ...t, accepted: true } : t)),
    }));
    pushToast('Task accepted!');
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent('gharwise:tara-celebrate', { detail: { reason: 'task_accepted', title: task.title } }));
    }
    return true;
  };

  const deleteTask = async (taskId: string): Promise<boolean> => {
    if (!tasks.some((task) => task.id === taskId)) {
      pushToast('This task could not be found. Refresh the task list and try again.', 'warning');
      return false;
    }
    if (isApiMode) {
      try {
        const result = await deleteTaskApi(taskId, selectedHeaderHouseholdId);
        if (!result.deleted) {
          pushToast('The server did not confirm task deletion. The task remains in your list.', 'warning');
          return false;
        }
        setStore((prev) => ({ ...prev, tasks: prev.tasks.filter((task) => task.id !== taskId) }));
        pushToast('Task deleted', 'info');
        return true;
      } catch (err) {
        if (err instanceof ApiError && err.status === 403) {
          pushToast(`You do not have permission to delete this task: ${err.message}`, 'warning');
        } else if (err instanceof ApiError && err.status === 404) {
          pushToast('This task no longer exists. Refresh the task list.', 'warning');
        } else if (err instanceof ApiError && err.status === 400) {
          pushToast(`Task deletion was rejected: ${err.message}`, 'warning');
        } else if (err instanceof ApiError && err.code === 'NETWORK') {
          pushToast('Could not reach GharWise. Check your connection; the task was not deleted.', 'warning');
        } else {
          await handleApiFailure(err, 'Could not delete task. The task was not removed.');
        }
        return false;
      }
    }
    setStore((prev) => ({ ...prev, tasks: prev.tasks.filter((t) => t.id !== taskId) }));
    pushToast('Task deleted', 'info');
    return true;
  };

  const addGroceryItem = async (
    itemData: GroceryPayload
  ): Promise<{ ok: boolean; duplicateMerged: boolean; error?: string }> => {
    if (isApiMode) {
      try {
        const res = await createGroceryApi(itemData, selectedHeaderHouseholdId);
        setStore((prev) => {
          const exists = prev.groceries.some((g) => g.id === res.grocery.id);
          return {
            ...prev,
            groceries: exists
              ? prev.groceries.map((g) => (g.id === res.grocery.id ? res.grocery : g))
              : [res.grocery, ...prev.groceries],
          };
        });
        pushToast(
          res.duplicateMerged
            ? `Updated existing "${res.grocery.name}"`
            : `Added "${res.grocery.name}" to grocery list`,
          res.duplicateMerged ? 'info' : 'success'
        );
        return { ok: true, duplicateMerged: res.duplicateMerged };
      } catch (err) {
        const msg = await handleApiFailure(err, 'Failed to add grocery item.');
        return { ok: false, duplicateMerged: false, error: msg };
      }
    }

    const normalized = itemData.name.trim().toLowerCase();
    const existing = groceries.find((g) => g.name.trim().toLowerCase() === normalized);
    const nowIso = new Date().toISOString();
    if (existing) {
      setStore((prev) => ({
        ...prev,
        groceries: prev.groceries.map((g) =>
          g.id === existing.id
            ? {
                ...g,
                purchased: false,
                quantity: itemData.quantity || g.quantity,
                unit: itemData.unit !== undefined ? itemData.unit : g.unit,
                category: itemData.category || g.category,
                priority: itemData.priority || g.priority || 'Medium',
                assignedToId:
                  itemData.assignedToId !== undefined ? itemData.assignedToId : g.assignedToId,
                notes: itemData.notes || g.notes,
                updatedAt: nowIso,
              }
            : g
        ),
      }));
      pushToast(`Duplicate prevented: updated existing "${existing.name}"`, 'info');
      return { ok: true, duplicateMerged: true };
    }
    const newItem: GroceryItem = {
      ...itemData,
      id: `grc-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 5)}`,
      householdId: currentHousehold.id,
      priority: itemData.priority || 'Medium',
      unit: itemData.unit || '',
      assignedToId: itemData.assignedToId || null,
      addedById: currentUser.id,
      createdById: currentUser.id,
      createdAt: nowIso,
      updatedAt: nowIso,
    };
    setStore((prev) => ({ ...prev, groceries: [newItem, ...prev.groceries] }));
    pushToast(`Added "${newItem.name}" to grocery list`);
    return { ok: true, duplicateMerged: false };
  };

  const updateGroceryItem = async (
    itemId: string,
    updates: Partial<GroceryPayload>
  ): Promise<{ ok: boolean; error?: string }> => {
    const existing = groceries.find((g) => g.id === itemId);
    if (!existing) {
      return { ok: false, error: 'Grocery item not found.' };
    }

    if (isApiMode) {
      try {
        const res = await updateGroceryApi(itemId, updates, selectedHeaderHouseholdId);
        setStore((prev) => ({
          ...prev,
          groceries: prev.groceries.map((g) => (g.id === itemId ? res.grocery : g)),
        }));
        pushToast(`Updated "${res.grocery.name}"`);
        return { ok: true };
      } catch (err) {
        const msg = await handleApiFailure(err, 'Failed to update grocery item.');
        return { ok: false, error: msg };
      }
    }

    const updated: GroceryItem = {
      ...existing,
      ...updates,
      id: existing.id,
      householdId: existing.householdId,
      updatedAt: new Date().toISOString(),
    };
    setStore((prev) => ({
      ...prev,
      groceries: prev.groceries.map((g) => (g.id === itemId ? updated : g)),
    }));
    pushToast(`Updated "${updated.name}"`);
    return { ok: true };
  };

  const toggleGroceryPurchased = async (itemId: string) => {
    const existing = groceries.find((g) => g.id === itemId);
    if (!existing) return;
    const nextPurchased = !existing.purchased;

    if (isApiMode) {
      try {
        const res = await updateGroceryApi(
          itemId,
          { purchased: nextPurchased },
          selectedHeaderHouseholdId
        );
        setStore((prev) => ({
          ...prev,
          groceries: prev.groceries.map((g) => (g.id === itemId ? res.grocery : g)),
        }));
      } catch (err) {
        await handleApiFailure(err, 'Failed to update purchase status.');
      }
      return;
    }

    setStore((prev) => ({
      ...prev,
      groceries: prev.groceries.map((g) =>
        g.id === itemId ? { ...g, purchased: nextPurchased, updatedAt: new Date().toISOString() } : g
      ),
    }));
  };

  const deleteGroceryItem = async (itemId: string): Promise<{ ok: boolean; error?: string }> => {
    if (isApiMode) {
      try {
        await deleteGroceryApi(itemId, selectedHeaderHouseholdId);
        setStore((prev) => ({
          ...prev,
          groceries: prev.groceries.filter((g) => g.id !== itemId),
        }));
        pushToast('Removed grocery item', 'info');
        return { ok: true };
      } catch (err) {
        const msg = await handleApiFailure(err, 'Failed to delete grocery item.');
        return { ok: false, error: msg };
      }
    }

    setStore((prev) => ({
      ...prev,
      groceries: prev.groceries.filter((g) => g.id !== itemId),
    }));
    pushToast('Removed grocery item', 'info');
    return { ok: true };
  };

  const uploadBillDocument = async (
    title: string,
    filename: string,
    rawText: string,
    recurring: boolean,
    file?: File | null,
    onProgress?: (stage: string) => void
  ): Promise<{ bill: BillDocument | null; error?: string; duplicateMerged?: boolean }> => {
    if (isApiMode) {
      if (!file) {
        const msg =
          'Select a PDF or image bill file to upload to Amazon S3 and extract via Document OCR.';
        pushToast(msg, 'warning');
        return { bill: null, error: msg };
      }
      try {
        onProgress?.('Requesting secure S3 upload URL...');
        const uploadMeta = await getBillUploadUrlApi(
          {
            filename: file.name || filename,
            contentType: file.type || 'application/pdf',
            fileSize: file.size,
          },
          selectedHeaderHouseholdId
        );

        onProgress?.('Uploading document to Amazon S3...');
        await uploadFileToS3PresignedUrl(
          uploadMeta.uploadUrl,
          file,
          uploadMeta.contentType
        );

        onProgress?.('Extracting bill details with Document OCR...');
        let processRes = await processBillDocumentApi(
          {
            billId: uploadMeta.billId,
            s3Key: uploadMeta.s3Key,
            filename: file.name || filename,
            contentType: uploadMeta.contentType,
            title: title.trim() || undefined,
            recurring,
          },
          selectedHeaderHouseholdId
        );

        let attempts = 0;
        while ('status' in processRes && processRes.status === 'processing' && attempts < 15) {
          attempts += 1;
          onProgress?.(`Analyzing multi-page PDF with Document OCR (${attempts}/15)...`);
          await new Promise((r) => setTimeout(r, 2000));
          processRes = await processBillDocumentApi(
            {
              billId: uploadMeta.billId,
              s3Key: uploadMeta.s3Key,
              filename: file.name || filename,
              contentType: uploadMeta.contentType,
              title: title.trim() || undefined,
              recurring,
              jobId: processRes.jobId,
              jobType: processRes.jobType,
            },
            selectedHeaderHouseholdId
          );
        }

        if ('status' in processRes && processRes.status === 'processing') {
          const msg =
            'Document uploaded to S3, but Document OCR PDF analysis is taking longer than expected. Please retry processing in a moment.';
          pushToast(msg, 'warning');
          return { bill: null, error: msg };
        }

        const completed = processRes as { bill: BillDocument; duplicateMerged: boolean };
        setStore((prev) => {
          const exists = prev.bills.some((b) => b.id === completed.bill.id);
          return {
            ...prev,
            bills: exists
              ? prev.bills.map((b) => (b.id === completed.bill.id ? completed.bill : b))
              : [completed.bill, ...prev.bills],
          };
        });
        pushToast(
          completed.duplicateMerged
            ? `Updated recurring bill "${completed.bill.title}" in DynamoDB`
            : `Extracted & saved "${completed.bill.title}" via S3 + Document OCR`,
          completed.duplicateMerged ? 'info' : 'success'
        );
        return { bill: completed.bill, duplicateMerged: completed.duplicateMerged };
      } catch (err) {
        const msg = await handleApiFailure(
          err,
          'AWS S3 / Document OCR bill upload and extraction failed.'
        );
        return { bill: null, error: msg };
      }
    }

    const effectiveName = file?.name || filename;
    const extracted = extractBillLocally(effectiveName, `${title} ${rawText}`);
    const monthPrefix = extracted.dueDate.slice(0, 7);
    const candidateTitle = title.trim() || `${extracted.category} Bill`;

    const existingRecurring = recurring
      ? bills.find(
          (b) =>
            b.recurring &&
            b.title.trim().toLowerCase() === candidateTitle.toLowerCase() &&
            b.dueDate.slice(0, 7) === monthPrefix &&
            Math.abs(b.amount - extracted.amount) < 0.01
        )
      : undefined;

    if (existingRecurring) {
      const updatedBill: BillDocument = {
        ...existingRecurring,
        category: extracted.category,
        amount: extracted.amount,
        dueDate: extracted.dueDate,
        s3Key: `demo/${currentHousehold.id}/${effectiveName}`,
        extractionMethod: extracted.extractionMethod,
        uploadedAt: getTodayISO(),
      };
      setStore((prev) => ({
        ...prev,
        bills: prev.bills.map((b) => (b.id === existingRecurring.id ? updatedBill : b)),
      }));
      pushToast(`Duplicate prevented: updated existing recurring "${updatedBill.title}"`, 'info');
      return { bill: updatedBill, duplicateMerged: true };
    }

    const newBill: BillDocument = {
      id: `bil-${Date.now().toString(36)}`,
      householdId: currentHousehold.id,
      title: candidateTitle,
      category: extracted.category,
      amount: extracted.amount,
      dueDate: extracted.dueDate,
      status: 'Upcoming',
      recurring,
      s3Key: `demo/${currentHousehold.id}/${effectiveName}`,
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
    return { bill: newBill, duplicateMerged: false };
  };

  const markBillPaid = async (billId: string): Promise<{ ok: boolean; error?: string }> => {
    if (isApiMode) {
      try {
        const res = await updateBillApi(billId, { status: 'Paid' }, selectedHeaderHouseholdId);
        setStore((prev) => ({
          ...prev,
          bills: prev.bills.map((b) => (b.id === billId ? res.bill : b)),
        }));
        pushToast(`Marked "${res.bill.title}" as Paid`);
        return { ok: true };
      } catch (err) {
        const msg = await handleApiFailure(err, 'Failed to mark bill as paid.');
        return { ok: false, error: msg };
      }
    }
    setStore((prev) => ({
      ...prev,
      bills: prev.bills.map((b) => (b.id === billId ? { ...b, status: 'Paid' } : b)),
    }));
    pushToast('Bill marked as paid');
    return { ok: true };
  };

  const deleteBillDocument = async (
    billId: string
  ): Promise<{ ok: boolean; error?: string }> => {
    if (isApiMode) {
      try {
        await deleteBillApi(billId, selectedHeaderHouseholdId);
        setStore((prev) => ({
          ...prev,
          bills: prev.bills.filter((b) => b.id !== billId),
        }));
        pushToast('Deleted bill document from vault', 'info');
        return { ok: true };
      } catch (err) {
        const msg = await handleApiFailure(err, 'Failed to delete bill document.');
        return { ok: false, error: msg };
      }
    }
    setStore((prev) => ({
      ...prev,
      bills: prev.bills.filter((b) => b.id !== billId),
    }));
    pushToast('Deleted bill document', 'info');
    return { ok: true };
  };

  const openBillDocument = async (
    billId: string
  ): Promise<{ ok: boolean; error?: string }> => {
    if (!isApiMode) {
      pushToast('Presigned S3 document download is available in AWS mode.', 'info');
      return { ok: false, error: 'Demo mode only' };
    }
    try {
      const res = await getBillDownloadUrlApi(billId, selectedHeaderHouseholdId);
      window.open(res.downloadUrl, '_blank', 'noopener,noreferrer');
      return { ok: true };
    } catch (err) {
      const msg = await handleApiFailure(err, 'Failed to generate document download link.');
      return { ok: false, error: msg };
    }
  };

  const createFestivePlan = (
    title: string,
    occasion: FestivePlan['occasion'],
    date: string,
    guests: number,
    budget: number
  ): FestivePlan | null => {
    if (isApiMode) {
      warnDemoOnlyFeature('Festive planner persistence');
      return null;
    }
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
        {
          id: `fc-${Date.now()}-1`,
          title: `Buy ${occasion} sweets & gifts`,
          assigneeId: m1.id,
          completed: false,
          dueDate: addDaysISO(date, -2),
        },
        {
          id: `fc-${Date.now()}-2`,
          title: `Buy groceries for ${guests} guests`,
          assigneeId: m2.id,
          completed: false,
          dueDate: addDaysISO(date, -1),
        },
        {
          id: `fc-${Date.now()}-3`,
          title: 'Clean guest rooms & living area',
          assigneeId: m2.id,
          completed: false,
          dueDate: addDaysISO(date, -1),
        },
        {
          id: `fc-${Date.now()}-4`,
          title: 'Prepare decorations & lighting',
          assigneeId: m3.id,
          completed: false,
          dueDate: date,
        },
        {
          id: `fc-${Date.now()}-5`,
          title: `Plan food menu (${guests} guests)`,
          assigneeId: m1.id,
          completed: false,
          dueDate: addDaysISO(date, -2),
        },
        {
          id: `fc-${Date.now()}-6`,
          title: 'Arrange dining & seating',
          assigneeId: m2.id,
          completed: false,
          dueDate: date,
        },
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
    if (isApiMode) {
      warnDemoOnlyFeature('Festive checklist updates');
      return;
    }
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
    if (isApiMode) {
      warnDemoOnlyFeature('Festive checklist assignments');
      return;
    }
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
    if (isApiMode) {
      warnDemoOnlyFeature('Gmail OAuth');
      return;
    }
    try {
      const res = await apiFetch('/api/integrations/gmail/auth-url');
      const data = await res.json();
      if (!res.ok) {
        pushToast(
          data.detail || 'Google OAuth credentials are not configured on backend.',
          'warning'
        );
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
    if (isApiMode) {
      warnDemoOnlyFeature('Gmail sync');
      return;
    }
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
    if (isApiMode) {
      warnDemoOnlyFeature('Gmail disconnect');
      return;
    }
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
    if (isApiMode) {
      warnDemoOnlyFeature('WhatsApp phone linking');
      return;
    }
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
      pushToast(
        'Saved phone locally (start FastAPI backend to persist for Cloud API webhooks).',
        'info'
      );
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
    if (isApiMode) {
      warnDemoOnlyFeature('Inbox confirmation');
      return;
    }
    const item = reviewQueue.find((r) => r.id === itemId);
    if (!item) return;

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
      // Offline local demo fallback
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
      await addEvent({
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
      await addTask({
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
    if (isApiMode) return;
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
    if (isApiMode) return;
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
    if (isApiMode) return;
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

  const markAllNotificationsRead = async (): Promise<boolean> => {
    if (isApiMode) {
      try {
        await markNotificationsReadApi(selectedHeaderHouseholdId);
      } catch (err) {
        await handleApiFailure(err, 'Could not save notification status.');
        return false;
      }
      setStore((prev) => ({
        ...prev,
        notifications: prev.notifications.map((n) =>
          n.householdId === currentHousehold.id ? { ...n, read: true } : n
        ),
      }));
      return true;
    }
    setStore((prev) => ({
      ...prev,
      notifications: prev.notifications.map((n) =>
        n.householdId === currentHousehold.id ? { ...n, read: true } : n
      ),
    }));
    return true;
  };

  const resetDemoData = () => {
    if (isApiMode) {
      hydrateApiWorkspace(selectedHeaderHouseholdId);
      return;
    }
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
        isApiMode,
        authUser,
        workspaceLoading,
        workspaceError,
        needsHouseholdSetup,
        memberships,
        retryWorkspaceLoad: () => hydrateApiWorkspace(selectedHeaderHouseholdId),
        activeNav,
        setActiveNav,
        calendarSection,
        setCalendarSection,
        openMySchedule,
        backendMode,
        currentUser,
        accountPreferences,
        currentHousehold,
        households: store.households,
        members,
        visibleEvents,
        allHouseholdEvents,
        allHouseholdSchedules,
        visiblePersonalSchedules,
        myPersonalSchedules,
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
        regenerateHouseholdInvite,
        joinHouseholdByCode,
        inviteMember,
        updateMemberRole,
        updateMemberVisibility,
        updateProfile,
        updateAccountPreferences,
        deleteAccount,
        respondToSuggestion,
        scanCoordinatorSuggestions,
        askCoordinator,
        commitCoordinatorAction,
        addEvent,
        updateEvent,
        deleteEvent,
        addPersonalSchedule,
        updatePersonalSchedule,
        deletePersonalSchedule,
        queryAvailabilityOverview,
        addTask,
        toggleTaskStatus,
        acceptTaskAssignment,
        deleteTask,
        addGroceryItem,
        updateGroceryItem,
        toggleGroceryPurchased,
        deleteGroceryItem,
        uploadBillDocument,
        markBillPaid,
        deleteBillDocument,
        openBillDocument,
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
