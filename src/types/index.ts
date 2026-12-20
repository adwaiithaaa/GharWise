export type HouseholdRole = 'Admin' | 'Parent' | 'Member' | 'Child';

export type ScheduleVisibility = 'full' | 'busy_only' | 'parents_only' | 'private';

export type WeekdayCode = 'mon' | 'tue' | 'wed' | 'thu' | 'fri' | 'sat' | 'sun';

export type PersonalScheduleCategory = 'College' | 'Work' | 'Classes' | 'Personal' | 'Other';

export type ScheduleEntryType = 'busy' | 'available';

export interface PersonalScheduleEntry {
  id: string;
  householdId: string;
  memberId: string;
  title: string;
  category: PersonalScheduleCategory;
  entryType: ScheduleEntryType;
  date: string; // YYYY-MM-DD (single date, or anchor/startDate when recurring)
  startTime: string; // HH:MM
  endTime: string; // HH:MM (when endTime <= startTime, spans overnight to next day)
  isRecurring: boolean;
  weekdays: WeekdayCode[];
  startDate: string; // YYYY-MM-DD
  endDate?: string | null; // optional YYYY-MM-DD
  visibility?: ScheduleVisibility;
  notes?: string;
  isRedacted?: boolean;
  createdAt?: string;
  updatedAt?: string;
}

export interface MemberAvailabilityStatus {
  status: 'Available' | 'Busy' | 'Unknown';
  detail: string;
  source?: 'personal_schedule' | 'calendar_event' | 'none';
}

export interface DeclaredAvailabilityWindow {
  id: string;
  memberId: string;
  title: string;
  category: PersonalScheduleCategory | string;
  date: string;
  startTime: string;
  endTime: string;
  isRecurring: boolean;
  weekdays: WeekdayCode[];
  startDate: string;
  endDate?: string | null;
  visibility?: ScheduleVisibility;
  isRedacted?: boolean;
  matchesQueriedDate: boolean;
  coversQueriedWindow: boolean;
  hasConflict: boolean;
  overlappingConflicts: ConflictInfo[];
}

export interface BusyCommitmentItem {
  id: string;
  source: 'personal_schedule' | 'calendar_event';
  memberId: string;
  title: string;
  category: string;
  date: string;
  startTime: string;
  endTime: string;
  isRecurring: boolean;
  recurrence?: CalendarEvent['recurrence'];
  weekdays: WeekdayCode[];
  startDate: string;
  endDate?: string | null;
  visibility?: ScheduleVisibility;
  isRedacted?: boolean;
  overlapsQueriedWindow: boolean;
}

export interface MemberAvailabilityOverview {
  memberId: string;
  name: string;
  displayName: string;
  role: HouseholdRole;
  status: 'Available' | 'Busy' | 'Unknown';
  detail: string;
  availableWindows: DeclaredAvailabilityWindow[];
  busyCommitments: BusyCommitmentItem[];
  queriedConflicts: ConflictInfo[];
  hasWindowOverlapConflict: boolean;
}

export interface HouseholdAvailabilityOverview {
  date: string;
  startTime: string;
  endTime: string;
  members: MemberAvailabilityOverview[];
}

export type NavSection =
  | 'home'
  | 'assistant'
  | 'calendar'
  | 'inbox'
  | 'tasks'
  | 'groceries'
  | 'bills'
  | 'family'
  | 'settings';

export interface Household {
  id: string;
  name: string;
  inviteCode: string;
  inviteCodeExpiresAt?: string;
  inviteCodeStatus?: 'active' | 'revoked';
  timezone: string;
  currency: string;
  createdAt: string;
}

export interface HouseholdMember {
  id: string;
  householdId: string;
  name: string;
  displayName: string;
  email: string;
  role: HouseholdRole;
  color: string;
  avatarBg: string;
  scheduleVisibility: ScheduleVisibility;
  statusNote: string;
  phone?: string;
  whatsappVerified?: boolean;
  preferences?: AccountPreferences;
}

export interface AccountPreferences {
  dateFormat: 'DD/MM/YYYY' | 'MM/DD/YYYY' | 'YYYY-MM-DD';
  timeFormat: '12h' | '24h';
  notifications: {
    taskAssignments: boolean;
    calendarUpdates: boolean;
    reminders: boolean;
  };
  preferredNickname?: string;
  taraIntroDone?: boolean;
  taraMemoryEnabled?: boolean;
}

export type EventCategory =
  | 'Work'
  | 'Class'
  | 'Family'
  | 'Appointment'
  | 'Festival'
  | 'Errand';

export interface CalendarEvent {
  id: string;
  householdId: string;
  title: string;
  memberId: string;
  assignedToId?: string | null;
  date: string; // YYYY-MM-DD
  startTime: string; // HH:MM
  endTime: string; // HH:MM
  category: EventCategory;
  location?: string;
  recurrence: 'none' | 'daily' | 'weekdays' | 'weekly' | 'monthly';
  reminderMinutes: number;
  visibility: ScheduleVisibility;
  status: 'Confirmed' | 'Needs Driver' | 'Scheduled' | 'Planning';
  notes?: string;
  isRedacted?: boolean;
}

export interface HouseholdTask {
  id: string;
  householdId: string;
  title: string;
  assignedToId: string;
  createdById: string;
  dueDate: string; // YYYY-MM-DD
  priority: 'High' | 'Medium' | 'Low';
  category: string;
  status: 'Pending' | 'Completed';
  accepted: boolean;
  notes?: string;
}

export interface AISuggestion {
  id: string;
  householdId: string;
  title: string;
  summary: string;
  recommendedMemberId: string;
  recommendedMemberName?: string;
  beneficiaryMemberId?: string;
  relatedEventId?: string;
  relatedTaskId?: string;
  kind?: string;
  dedupeKey?: string;
  priority?: 'High' | 'Medium' | 'Low';
  proposedAction?: CoordinatorActionResponse['proposedAction'];
  date: string;
  startTime: string;
  endTime: string;
  status: 'pending' | 'accepted' | 'rejected';
  reasoning: string[];
  createdAt: string;
}

export type GroceryCategory =
  | 'Dairy'
  | 'Produce'
  | 'Pantry'
  | 'Festive'
  | 'Household'
  | 'Bakery'
  | 'Beverages'
  | 'Other';

export type GroceryPriority = 'High' | 'Medium' | 'Low';

export interface GroceryItem {
  id: string;
  householdId: string;
  name: string;
  quantity: string;
  unit?: string;
  category: GroceryCategory;
  priority?: GroceryPriority;
  notes?: string;
  purchased: boolean;
  recurring: boolean;
  assignedToId?: string | null;
  addedById: string;
  createdById?: string;
  createdAt?: string;
  updatedAt?: string;
}

export interface BillDocument {
  id: string;
  householdId: string;
  title: string;
  provider?: string;
  currency?: string;
  category: 'Electricity' | 'Internet' | 'Utilities' | 'Water' | 'Education' | 'Housing';
  amount: number;
  dueDate: string;
  billingDate?: string;
  status: 'Upcoming' | 'Paid' | 'Overdue';
  recurring: boolean;
  s3Key: string;
  contentType?: string;
  fileSize?: number;
  extractionMethod: string;
  uploadedAt?: string;
  fileUrl?: string;
  createdById?: string;
  createdAt?: string;
  updatedAt?: string;
}

export interface MonthlyBillsSummary {
  month: string;
  total: number;
  paid: number;
  upcoming: number;
  count: number;
}

export interface BillsBreakdown {
  months: MonthlyBillsSummary[];
  categories: Array<{ category: string; amount: number }>;
  upcomingTotal: number;
  paidTotal: number;
}

export interface FestiveChecklistItem {
  id: string;
  title: string;
  assigneeId: string;
  completed: boolean;
  dueDate: string;
}

export interface FestivePlan {
  id: string;
  householdId: string;
  title: string;
  occasion: 'Diwali' | 'Lohri' | 'Christmas' | 'Eid' | 'Birthday' | 'Anniversary' | 'Family Gathering' | 'Custom';
  date: string;
  guests: number;
  budget: number;
  checklist: FestiveChecklistItem[];
}

export interface AppNotification {
  id: string;
  householdId: string;
  title: string;
  message: string;
  type: 'ai' | 'bill' | 'task' | 'event' | 'coordination';
  read: boolean;
  channel: string;
  createdAt: string;
}

export type ConnectionState = 'connected' | 'disconnected' | 'needs_attention';

export interface ConnectedAccount {
  id: string;
  householdId: string;
  provider: 'Gmail' | 'WhatsApp Business';
  connectionState?: ConnectionState;
  status: string;
  accountLabel: string;
  scope: string;
  enabled: boolean;
  lastSyncedAt?: string | null;
  lastWebhookAt?: string | null;
  lastError?: string | null;
}

export interface GmailConnectionStatus {
  provider: 'Gmail';
  oauthConfigured: boolean;
  connectionState: ConnectionState;
  accountEmail: string | null;
  scope: string;
  lastSyncedAt?: string | null;
  lastError?: string | null;
}

export interface WhatsAppConnectionStatus {
  provider: 'WhatsApp Business';
  configured: boolean;
  signatureVerificationEnabled: boolean;
  connectionState: ConnectionState;
  phoneNumberId: string | null;
  verifiedMemberPhones: Array<{ memberId: string; name: string; phone: string }>;
  lastWebhookAt?: string | null;
  lastError?: string | null;
}

export interface ReviewQueueItem {
  id: string;
  householdId: string;
  source: 'Gmail' | 'WhatsApp' | 'WhatsApp Forward';
  sourceKey?: 'gmail' | 'whatsapp';
  externalMessageId?: string;
  sender: string;
  subject: string;
  rawMessage?: string;
  extractedType: 'Bill' | 'Event' | 'Task';
  eventType?: string;
  extractedTitle: string;
  extractedDate: string;
  extractedTime?: string;
  endTime?: string;
  location?: string;
  suggestedMemberId?: string;
  suggestedMemberName?: string;
  description?: string;
  confidence?: number;
  uncertainFields?: string[];
  dateNote?: string;
  timezone?: string;
  recurrence?: string;
  processingStatus?: 'ready' | 'unsupported_media';
  originalReference?: {
    message_id?: string;
    sender?: string;
    subject?: string;
  };
  extractedAmount?: number;
  status: 'pending' | 'approved' | 'rejected' | 'reviewed' | 'dismissed';
  createdAt?: string;
}

export interface ConflictInfo {
  eventId: string;
  title: string;
  startTime: string;
  endTime: string;
  reason: string;
}

export interface CoordinatorRecommendation {
  memberId: string;
  memberName: string;
  role?: string;
  date?: string;
  startTime?: string;
  endTime?: string;
  score?: number;
  dayLoadCount?: number;
  availabilityState?: 'Available' | 'Busy' | 'Unknown';
  conflicts?: ConflictInfo[];
  explanation: string;
  requiresConfirmation: boolean;
  action?: CoordinatorActionResponse['proposedAction'];
}

export interface CoordinatorActionResponse {
  engine: 'google-gemini' | 'amazon-bedrock' | 'deterministic-nlp-fallback';
  intent: string;
  requiresConfirmation: boolean;
  reply: string;
  conversationId?: string;
  confirmationPrompt?: string;
  recommendedMemberId?: string;
  recommendedMemberName?: string;
  reasoning: string[];
  conflictsDetected?: ConflictInfo[];
  recommendations?: CoordinatorRecommendation[];
  proposedAction?: {
    type:
      | 'assign_responsibility'
      | 'create_event'
      | 'create_task'
      | 'update_task'
      | 'create_reminder'
      | 'create_festive_plan'
      | 'create_event_plan'
      | 'add_groceries'
      | 'add_grocery'
      | 'reschedule_event'
      | 'save_memory';
    title: string;
    eventId?: string;
    memberId?: string;
    assignedToId?: string;
    beneficiaryId?: string;
    date?: string;
    startTime?: string;
    endTime?: string;
    recurrence?: CalendarEvent['recurrence'];
    category?: string;
    priority?: HouseholdTask['priority'];
    dueDate?: string;
    taskId?: string;
    status?: HouseholdTask['status'];
    occasion?: FestivePlan['occasion'];
    guests?: number;
    tasks?: Array<{
      title: string;
      suggestedAssigneeId: string;
      suggestedAssigneeName: string;
      category: string;
    }>;
    groceries?: string[];
    memoryScope?: 'personal' | 'household';
    memoryContent?: string;
  };
}

export interface TaraMemory {
  id: string;
  scope: 'personal' | 'household';
  category: string;
  content: string;
  factStatus: 'confirmed' | 'inferred';
  confidence?: number;
  source?: string;
  createdAt?: string;
  updatedAt?: string;
  createdByName?: string;
}

export interface TaraConversation {
  id: string;
  householdId: string;
  title: string;
  turnCount: number;
  createdAt: string;
  updatedAt: string;
}

export interface TaraConversationTurn {
  id: string;
  conversationId: string;
  userMessage: string;
  taraReply: string;
  intent: string;
  responsePayload?: CoordinatorActionResponse;
  createdAt: string;
}

export interface TaraActionResult {
  applied?: boolean;
  cancelled?: boolean;
  actionType?: string;
  message?: string;
  createdTask?: HouseholdTask;
  updatedTask?: HouseholdTask;
  createdTasks?: HouseholdTask[];
  createdEvent?: CalendarEvent;
  updatedEvent?: CalendarEvent;
  createdGroceries?: GroceryItem[];
  notification?: AppNotification;
  savedMemory?: TaraMemory;
  error?: string;
  conflicts?: ConflictInfo[];
}
