import { fetchAuthSession } from 'aws-amplify/auth';
import {
  AISuggestion,
  AppNotification,
  AccountPreferences,
  BillDocument,
  BillsBreakdown,
  CalendarEvent,
  ConnectedAccount,
  ConflictInfo,
  CoordinatorActionResponse,
  FestivePlan,
  GroceryItem,
  Household,
  HouseholdAvailabilityOverview,
  HouseholdMember,
  HouseholdRole,
  HouseholdTask,
  PersonalScheduleEntry,
  ReviewQueueItem,
  TaraConversation,
  TaraConversationTurn,
  TaraMemory,
  TaraActionResult,
} from '../types';

export type ApiErrorCode =
  | 'UNAUTHORIZED'
  | 'FORBIDDEN'
  | 'NOT_FOUND'
  | 'CONFLICT'
  | 'VALIDATION'
  | 'SERVER'
  | 'NETWORK';

export class ApiError extends Error {
  status: number;
  code: ApiErrorCode;

  constructor(status: number, message: string, code: ApiErrorCode) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

export interface ApiRuntimeConfig {
  useApi: boolean;
  apiBaseUrl: string;
}

export function getApiConfig(): ApiRuntimeConfig {
  const procEnv = (
    globalThis as unknown as { process?: { env?: Record<string, string | undefined> } }
  ).process?.env;
  const rawUseApi = import.meta.env?.VITE_USE_API ?? procEnv?.VITE_USE_API ?? '';
  const rawBaseUrl = import.meta.env?.VITE_API_BASE_URL ?? procEnv?.VITE_API_BASE_URL ?? '';
  return {
    useApi: String(rawUseApi).toLowerCase() === 'true',
    apiBaseUrl: String(rawBaseUrl).trim().replace(/\/+$/, ''),
  };
}

export const isApiModeEnabled = (): boolean => getApiConfig().useApi;

function classifyStatus(status: number): ApiErrorCode {
  if (status === 401) return 'UNAUTHORIZED';
  if (status === 403) return 'FORBIDDEN';
  if (status === 404) return 'NOT_FOUND';
  if (status === 409) return 'CONFLICT';
  if (status >= 400 && status < 500) return 'VALIDATION';
  return 'SERVER';
}

/**
 * Retrieve the Cognito JWT for API Gateway HTTP API JWT Authorizer.
 * Cognito ID tokens carry both `aud` (App Client ID) and identity claims (`sub`, `email`, `name`)
 * validated by API Gateway's Cognito JWT authorizer. Never logs tokens.
 */
export async function getCognitoJwtToken(): Promise<string> {
  try {
    const session = await fetchAuthSession();
    const token =
      session.tokens?.idToken?.toString() ||
      session.tokens?.accessToken?.toString() ||
      '';

    if (!token) {
      throw new ApiError(
        401,
        'Your authentication session is missing or expired. Please sign in again.',
        'UNAUTHORIZED'
      );
    }

    return token;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    throw new ApiError(
      401,
      'Unable to verify your Cognito session. Please sign in again.',
      'UNAUTHORIZED'
    );
  }
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE';
  body?: unknown;
  householdId?: string | null;
  requiresAuth?: boolean;
}

export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {}
): Promise<T> {
  const { apiBaseUrl } = getApiConfig();
  const {
    method = 'GET',
    body,
    householdId,
    requiresAuth = true,
  } = options;

  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
  };

  if (requiresAuth) {
    const token = await getCognitoJwtToken();
    headers.Authorization = `Bearer ${token}`;
  }

  // Sent only when the caller specifies a verified household (e.g. multi-household selection)
  if (householdId) {
    headers['X-Household-Id'] = householdId;
  }

  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(
      0,
      'Network error while contacting the GharWise API. Please check your connection.',
      'NETWORK'
    );
  }

  let parsed: Record<string, unknown> = {};
  try {
    const text = await response.text();
    if (text) parsed = JSON.parse(text) as Record<string, unknown>;
  } catch {
    parsed = {};
  }

  if (!response.ok) {
    const serverMessage =
      (typeof parsed.error === 'string' && parsed.error) ||
      (typeof parsed.detail === 'string' && parsed.detail) ||
      (typeof parsed.message === 'string' && parsed.message) ||
      `Request failed with status ${response.status}.`;
    throw new ApiError(
      response.status,
      serverMessage,
      classifyStatus(response.status)
    );
  }

  return parsed as T;
}

async function taraRequest<T>(path: string, options: RequestOptions = {}, demoUserId?: string): Promise<T> {
  const config = getApiConfig();
  if (config.useApi) return apiRequest<T>(path, options);
  if (!config.apiBaseUrl) throw new ApiError(0, 'The local API is not configured.', 'NETWORK');
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (options.householdId) headers['X-Household-Id'] = options.householdId;
  if (demoUserId) headers['X-Demo-User-Id'] = demoUserId;
  let response: Response;
  try {
    response = await fetch(`${config.apiBaseUrl}${path}`, {
      method: options.method || 'GET',
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
  } catch {
    throw new ApiError(0, 'Network error while contacting the GharWise API.', 'NETWORK');
  }
  let parsed: Record<string, unknown> = {};
  try { parsed = await response.json() as Record<string, unknown>; } catch { /* keep empty error response */ }
  if (!response.ok) {
    const message = typeof parsed.detail === 'string' ? parsed.detail : typeof parsed.error === 'string' ? parsed.error : `Request failed with status ${response.status}.`;
    throw new ApiError(response.status, message, classifyStatus(response.status));
  }
  return parsed as T;
}

// --- Typed API Responses & Methods matching backend/lambda_handler.py ---

export interface HealthResponse {
  status: string;
  service: string;
  mode: 'aws' | 'demo';
  awsServices: {
    dynamodb: boolean;
    s3: boolean;
    textract?: boolean;
    billOcr?: boolean;
    bedrock: boolean;
    cognito: boolean;
    sns: boolean;
  };
}

export interface WorkspaceResponse {
  household: Household;
  households: Household[];
  members: HouseholdMember[];
  currentMember?: HouseholdMember;
  events: CalendarEvent[];
  tasks: HouseholdTask[];
  suggestions: AISuggestion[];
  groceries: GroceryItem[];
  bills: BillDocument[];
  festivePlans: FestivePlan[];
  notifications: AppNotification[];
  integrations: ConnectedAccount[];
  reviewQueue: ReviewQueueItem[];
  personalSchedules?: PersonalScheduleEntry[];
  mode: 'aws' | 'demo';
}

export function checkHealth(): Promise<HealthResponse> {
  return apiRequest<HealthResponse>('/api/health', { requiresAuth: false });
}

export function fetchMemberships(): Promise<{ memberships: HouseholdMember[] }> {
  return apiRequest<{ memberships: HouseholdMember[] }>('/api/memberships');
}

export function createHouseholdApi(payload: {
  name: string;
  founderName?: string;
}): Promise<{ household: Household; member: HouseholdMember }> {
  return apiRequest('/api/households', {
    method: 'POST',
    body: payload,
  });
}

export function joinHouseholdApi(payload: {
  inviteCode: string;
  name?: string;
  role?: HouseholdRole;
}): Promise<{ household: Household; member: HouseholdMember }> {
  return apiRequest('/api/households/join', {
    method: 'POST',
    body: payload,
  });
}

export function previewHouseholdInviteApi(inviteCode: string): Promise<{
  householdName: string;
  householdId: string;
  inviteCode: string;
  expiresAt?: string | null;
}> {
  return apiRequest('/api/households/invitations/preview', {
    method: 'POST', body: { inviteCode: inviteCode.trim().toUpperCase() },
  });
}

export function regenerateHouseholdInviteApi(
  householdId?: string | null
): Promise<{ household: Household }> {
  return apiRequest('/api/households/invitation-code/regenerate', {
    method: 'POST', householdId,
  });
}

export function updateMemberApi(
  memberId: string,
  updates: { role?: HouseholdRole; scheduleVisibility?: HouseholdMember['scheduleVisibility'] },
  householdId?: string | null
): Promise<{ member: HouseholdMember }> {
  return apiRequest(`/api/members/${encodeURIComponent(memberId)}`, {
    method: 'PATCH', body: updates, householdId,
  });
}

export function updateProfileApi(
  displayName: string,
  householdId?: string | null
): Promise<{ member: HouseholdMember }> {
  return apiRequest('/api/profile', { method: 'PATCH', body: { displayName }, householdId });
}

export interface DeleteAccountResponse {
  deleted: boolean;
  membershipsAnonymised: number;
  personalSchedulesDeleted: number;
  cognitoUser: 'deleted' | 'already_deleted' | 'skipped';
  households: string[];
}

export function deleteAccountApi(): Promise<DeleteAccountResponse> {
  return apiRequest<DeleteAccountResponse>('/api/account', { method: 'DELETE' });
}

export function updatePreferencesApi(
  preferences: AccountPreferences,
  householdId?: string | null
): Promise<{ member: HouseholdMember }> {
  return apiRequest('/api/profile/preferences', {
    method: 'PATCH', body: { preferences }, householdId,
  });
}

export function fetchWorkspace(householdId?: string | null): Promise<WorkspaceResponse> {
  return apiRequest<WorkspaceResponse>('/api/workspace', {
    householdId,
  });
}

export function coordinateApi(
  instruction: string,
  referenceDate: string,
  householdId?: string | null,
  conversationId?: string,
  idempotencyKey?: string,
): Promise<CoordinatorActionResponse> {
  return apiRequest<CoordinatorActionResponse>('/api/ai/coordinate', {
    method: 'POST',
    body: { instruction, referenceDate, conversationId, idempotencyKey },
    householdId,
  });
}

export function listTaraMemoriesApi(householdId?: string | null, demoUserId?: string): Promise<{ personal: TaraMemory[]; household: TaraMemory[]; canManageHousehold: boolean }> {
  return taraRequest('/api/tara/memories', { householdId }, demoUserId);
}

export function createTaraMemoryApi(payload: { scope: TaraMemory['scope']; content: string; category?: string }, householdId?: string | null, demoUserId?: string): Promise<{ memory: TaraMemory }> {
  return taraRequest('/api/tara/memories', { method: 'POST', body: payload, householdId }, demoUserId);
}

export function updateTaraMemoryApi(memoryId: string, payload: { scope: TaraMemory['scope']; content: string; category?: string }, householdId?: string | null, demoUserId?: string): Promise<{ memory: TaraMemory }> {
  return taraRequest(`/api/tara/memories/${encodeURIComponent(memoryId)}`, { method: 'PATCH', body: payload, householdId }, demoUserId);
}

export function deleteTaraMemoryApi(memoryId: string, householdId?: string | null, demoUserId?: string): Promise<{ deleted: boolean; id: string }> {
  return taraRequest(`/api/tara/memories/${encodeURIComponent(memoryId)}`, { method: 'DELETE', householdId }, demoUserId);
}

export function listTaraConversationsApi(householdId?: string | null, demoUserId?: string): Promise<{ conversations: TaraConversation[]; total: number; nextOffset: number | null }> {
  return taraRequest('/api/tara/conversations?limit=50', { householdId }, demoUserId);
}

export function listTaraConversationTurnsApi(conversationId: string, householdId?: string | null, demoUserId?: string): Promise<{ turns: TaraConversationTurn[]; total: number; nextOffset: number | null }> {
  return taraRequest(`/api/tara/conversations/${encodeURIComponent(conversationId)}/turns?limit=100`, { householdId }, demoUserId);
}

export function deleteTaraConversationApi(conversationId: string, householdId?: string | null, demoUserId?: string): Promise<{ deleted: boolean; id: string }> {
  return taraRequest(`/api/tara/conversations/${encodeURIComponent(conversationId)}`, { method: 'DELETE', householdId }, demoUserId);
}

export function clearTaraConversationsApi(householdId?: string | null, demoUserId?: string): Promise<{ deleted: number }> {
  return taraRequest('/api/tara/conversations', { method: 'DELETE', householdId }, demoUserId);
}

export function confirmTaraActionApi(
  action: NonNullable<CoordinatorActionResponse['proposedAction']>,
  idempotencyKey: string,
  householdId?: string | null,
  demoUserId?: string,
): Promise<TaraActionResult> {
  return taraRequest('/api/tara/actions/confirm', {
    method: 'POST',
    body: { action, decision: 'confirm', idempotencyKey },
    householdId,
  }, demoUserId);
}

export function scanSuggestionsApi(
  payload: { referenceDate?: string; horizonDays?: number },
  householdId?: string | null
): Promise<{ suggestions: AISuggestion[]; created: number; scannedAt: string }> {
  return apiRequest('/api/ai/suggestions/scan', {
    method: 'POST',
    body: payload,
    householdId,
  });
}

export function confirmSuggestionApi(
  payload: {
    suggestionId: string;
    decision: 'accept' | 'modify' | 'reject';
    assignedToId?: string;
  },
  householdId?: string | null
): Promise<{
  suggestion: AISuggestion;
  createdTask: HouseholdTask | null;
  updatedEvent?: CalendarEvent | null;
}> {
  return apiRequest('/api/suggestions/confirm', {
    method: 'POST',
    body: payload,
    householdId,
  });
}

export function createEventApi(
  payload: Omit<CalendarEvent, 'id' | 'householdId'>,
  householdId?: string | null
): Promise<{ event: CalendarEvent; conflicts: ConflictInfo[] }> {
  return apiRequest('/api/events', {
    method: 'POST',
    body: payload,
    householdId,
  });
}

export function createTaskApi(
  payload: Omit<HouseholdTask, 'id' | 'householdId' | 'createdById'>,
  householdId?: string | null
): Promise<{ task: HouseholdTask }> {
  return apiRequest('/api/tasks', {
    method: 'POST',
    body: payload,
    householdId,
  });
}

export function updateEventApi(
  eventId: string,
  payload: Partial<Omit<CalendarEvent, 'id' | 'householdId'>>,
  householdId?: string | null
): Promise<{ event: CalendarEvent; conflicts: ConflictInfo[] }> {
  return apiRequest(`/api/events/${encodeURIComponent(eventId)}`, {
    method: 'PATCH',
    body: payload,
    householdId,
  });
}

export function deleteEventApi(
  eventId: string,
  householdId?: string | null
): Promise<{ deleted: boolean; eventId: string }> {
  return apiRequest(`/api/events/${encodeURIComponent(eventId)}`, { method: 'DELETE', householdId });
}

export function markNotificationsReadApi(householdId?: string | null): Promise<{ updated: number }> {
  return apiRequest('/api/notifications/read', { method: 'POST', householdId });
}

export function updateTaskApi(
  taskId: string,
  payload: Partial<Omit<HouseholdTask, 'id' | 'householdId' | 'createdById'>>,
  householdId?: string | null
): Promise<{ task: HouseholdTask }> {
  return apiRequest(`/api/tasks/${encodeURIComponent(taskId)}`, {
    method: 'PATCH',
    body: payload,
    householdId,
  });
}

export function deleteTaskApi(
  taskId: string,
  householdId?: string | null
): Promise<{ deleted: boolean; taskId: string }> {
  return apiRequest(`/api/tasks/${encodeURIComponent(taskId)}`, {
    method: 'DELETE',
    householdId,
  });
}

export function extractBillApi(
  payload: { filename: string; rawText: string },
  householdId?: string | null
): Promise<{
  billType: BillDocument['category'];
  amount: number;
  dueDate: string;
  extractionMethod: string;
}> {
  return apiRequest('/api/bills/extract', {
    method: 'POST',
    body: payload,
    householdId,
  });
}

export type PersonalSchedulePayload = Omit<
  PersonalScheduleEntry,
  'id' | 'householdId' | 'memberId' | 'isRedacted' | 'createdAt' | 'updatedAt'
>;

export function fetchSchedulesApi(
  householdId?: string | null,
  memberId?: string
): Promise<{ schedules: PersonalScheduleEntry[] }> {
  const qs = memberId ? `?memberId=${encodeURIComponent(memberId)}` : '';
  return apiRequest<{ schedules: PersonalScheduleEntry[] }>(`/api/schedules${qs}`, {
    householdId,
  });
}

export function createScheduleApi(
  payload: PersonalSchedulePayload,
  householdId?: string | null
): Promise<{ schedule: PersonalScheduleEntry; conflicts: ConflictInfo[] }> {
  return apiRequest('/api/schedules', {
    method: 'POST',
    body: payload,
    householdId,
  });
}

export function updateScheduleApi(
  scheduleId: string,
  payload: Partial<PersonalSchedulePayload>,
  householdId?: string | null
): Promise<{ schedule: PersonalScheduleEntry; conflicts: ConflictInfo[] }> {
  return apiRequest(`/api/schedules/${encodeURIComponent(scheduleId)}`, {
    method: 'PATCH',
    body: payload,
    householdId,
  });
}

export function deleteScheduleApi(
  scheduleId: string,
  householdId?: string | null
): Promise<{ deleted: boolean; id: string }> {
  return apiRequest(`/api/schedules/${encodeURIComponent(scheduleId)}`, {
    method: 'DELETE',
    householdId,
  });
}

export function fetchAvailabilityOverviewApi(
  params: { date: string; startTime: string; endTime: string },
  householdId?: string | null
): Promise<HouseholdAvailabilityOverview> {
  const qs = new URLSearchParams({
    date: params.date,
    startTime: params.startTime,
    endTime: params.endTime,
  }).toString();
  return apiRequest<HouseholdAvailabilityOverview>(`/api/availability?${qs}`, {
    householdId,
  });
}

export type GroceryPayload = Omit<
  GroceryItem,
  'id' | 'householdId' | 'addedById' | 'createdById' | 'createdAt' | 'updatedAt'
>;

export function fetchGroceriesApi(
  filters?: { category?: string; purchased?: string; assignedToId?: string },
  householdId?: string | null
): Promise<{ groceries: GroceryItem[] }> {
  const params = new URLSearchParams();
  if (filters?.category && filters.category !== 'All') params.set('category', filters.category);
  if (filters?.purchased && filters.purchased !== 'all') params.set('purchased', filters.purchased);
  if (filters?.assignedToId && filters.assignedToId !== 'all') {
    params.set('assignedToId', filters.assignedToId);
  }
  const qs = params.toString();
  return apiRequest<{ groceries: GroceryItem[] }>(`/api/groceries${qs ? `?${qs}` : ''}`, {
    householdId,
  });
}

export function createGroceryApi(
  payload: GroceryPayload & { mergeDuplicates?: boolean },
  householdId?: string | null
): Promise<{ grocery: GroceryItem; duplicateMerged: boolean }> {
  return apiRequest('/api/groceries', {
    method: 'POST',
    body: payload,
    householdId,
  });
}

export function updateGroceryApi(
  groceryId: string,
  payload: Partial<GroceryPayload>,
  householdId?: string | null
): Promise<{ grocery: GroceryItem }> {
  return apiRequest(`/api/groceries/${encodeURIComponent(groceryId)}`, {
    method: 'PATCH',
    body: payload,
    householdId,
  });
}

export function deleteGroceryApi(
  groceryId: string,
  householdId?: string | null
): Promise<{ deleted: boolean; id: string }> {
  return apiRequest(`/api/groceries/${encodeURIComponent(groceryId)}`, {
    method: 'DELETE',
    householdId,
  });
}

export interface BillUploadUrlResponse {
  billId: string;
  uploadUrl: string;
  s3Key: string;
  contentType: string;
  expiresIn: number;
}

export interface BillProcessPendingResponse {
  status: 'processing';
  jobId: string;
  jobType: 'expense' | 'text';
  s3Key: string;
  message: string;
}

export interface BillProcessCompletedResponse {
  bill: BillDocument;
  duplicateMerged: boolean;
  breakdown: BillsBreakdown;
}

export function fetchBillsApi(
  householdId?: string | null
): Promise<{ bills: BillDocument[]; breakdown: BillsBreakdown }> {
  return apiRequest<{ bills: BillDocument[]; breakdown: BillsBreakdown }>('/api/bills', {
    householdId,
  });
}

export function getBillUploadUrlApi(
  payload: { filename: string; contentType: string; fileSize: number },
  householdId?: string | null
): Promise<BillUploadUrlResponse> {
  return apiRequest<BillUploadUrlResponse>('/api/bills/upload-url', {
    method: 'POST',
    body: payload,
    householdId,
  });
}

export async function uploadFileToS3PresignedUrl(
  uploadUrl: string,
  file: Blob,
  contentType: string
): Promise<void> {
  let response: Response;
  try {
    response = await fetch(uploadUrl, {
      method: 'PUT',
      headers: {
        'Content-Type': contentType,
      },
      body: file,
    });
  } catch {
    throw new ApiError(
      0,
      'Failed to upload document directly to Amazon S3. Check bucket CORS configuration and your network connection.',
      'NETWORK'
    );
  }
  if (!response.ok) {
    throw new ApiError(
      response.status,
      `Amazon S3 rejected the document upload (HTTP ${response.status}).`,
      classifyStatus(response.status)
    );
  }
}

export function processBillDocumentApi(
  payload: {
    billId?: string;
    s3Key: string;
    filename: string;
    contentType?: string;
    title?: string;
    recurring?: boolean;
    jobId?: string;
    jobType?: string;
  },
  householdId?: string | null
): Promise<BillProcessCompletedResponse | BillProcessPendingResponse> {
  return apiRequest<BillProcessCompletedResponse | BillProcessPendingResponse>(
    '/api/bills/process',
    {
      method: 'POST',
      body: payload,
      householdId,
    }
  );
}

export function updateBillApi(
  billId: string,
  payload: Partial<Pick<BillDocument, 'status' | 'title' | 'recurring' | 'dueDate' | 'amount'>>,
  householdId?: string | null
): Promise<{ bill: BillDocument; breakdown: BillsBreakdown }> {
  return apiRequest(`/api/bills/${encodeURIComponent(billId)}`, {
    method: 'PATCH',
    body: payload,
    householdId,
  });
}

export function deleteBillApi(
  billId: string,
  householdId?: string | null
): Promise<{ deleted: boolean; id: string; breakdown: BillsBreakdown }> {
  return apiRequest(`/api/bills/${encodeURIComponent(billId)}`, {
    method: 'DELETE',
    householdId,
  });
}

export function getBillDownloadUrlApi(
  billId: string,
  householdId?: string | null
): Promise<{ downloadUrl: string; s3Key: string; expiresIn: number }> {
  return apiRequest(`/api/bills/${encodeURIComponent(billId)}/download-url`, {
    householdId,
  });
}
