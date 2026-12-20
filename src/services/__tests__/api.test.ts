import { beforeEach, describe, expect, it, vi } from 'vitest';

const mockFetchAuthSession = vi.fn();

vi.mock('aws-amplify/auth', () => ({
  fetchAuthSession: (...args: unknown[]) => mockFetchAuthSession(...args),
}));

import {
  ApiError,
  apiRequest,
  checkHealth,
  coordinateApi,
  listTaraMemoriesApi,
  createTaraMemoryApi,
  updateTaraMemoryApi,
  deleteTaraMemoryApi,
  listTaraConversationsApi,
  listTaraConversationTurnsApi,
  clearTaraConversationsApi,
  scanSuggestionsApi,
  confirmSuggestionApi,
  createEventApi,
  createGroceryApi,
  createHouseholdApi,
  createScheduleApi,
  createTaskApi,
  deleteBillApi,
  deleteGroceryApi,
  deleteScheduleApi,
  fetchAvailabilityOverviewApi,
  fetchBillsApi,
  fetchGroceriesApi,
  fetchMemberships,
  fetchSchedulesApi,
  fetchWorkspace,
  getBillDownloadUrlApi,
  getBillUploadUrlApi,
  isApiModeEnabled,
  joinHouseholdApi,
  processBillDocumentApi,
  updateBillApi,
  updateGroceryApi,
  updateScheduleApi,
  updateEventApi,
  updateTaskApi,
  deleteTaskApi,
  deleteEventApi,
  markNotificationsReadApi,
  updateMemberApi,
  updateProfileApi,
  updatePreferencesApi,
  uploadFileToS3PresignedUrl,
} from '../api';
import { createInitialDemoState } from '../../data/demoData';

describe('GharWise Centralized API Client & Demo Mode Compatibility', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockFetchAuthSession.mockReset();
    vi.unstubAllEnvs();
  });

  it('keeps demo mode enabled by default when VITE_USE_API is false or unset', () => {
    vi.stubEnv('VITE_USE_API', 'false');
    expect(isApiModeEnabled()).toBe(false);
    const demo = createInitialDemoState();
    expect(demo.households.length).toBeGreaterThanOrEqual(2);
    expect(demo.members.some((m) => m.householdId === 'hh-sharma')).toBe(true);
  });

  it('reads VITE_USE_API=true and VITE_API_BASE_URL and attaches Cognito Bearer token', async () => {
    vi.stubEnv('VITE_USE_API', 'true');
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test/prod/');

    expect(isApiModeEnabled()).toBe(true);

    mockFetchAuthSession.mockResolvedValue({
      tokens: {
        idToken: { toString: () => 'mock-cognito-id-jwt' },
        accessToken: { toString: () => 'mock-cognito-access-jwt' },
      },
    });

    const mockFetch = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          household: { id: 'hh-1', name: 'Sharma Family', inviteCode: 'SHARMA-1' },
          households: [{ id: 'hh-1', name: 'Sharma Family', inviteCode: 'SHARMA-1' }],
          members: [{ id: 'mem-1', householdId: 'hh-1', name: 'Adwaitha', role: 'Admin' }],
          events: [],
          tasks: [],
          suggestions: [],
          groceries: [],
          bills: [],
          festivePlans: [],
          notifications: [],
          integrations: [],
          reviewQueue: [],
          mode: 'aws',
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    );
    vi.stubGlobal('fetch', mockFetch);

    // Single-household hydration omits X-Household-Id
    const ws = await fetchWorkspace(null);
    expect(ws.household.id).toBe('hh-1');
    expect(ws.mode).toBe('aws');

    expect(mockFetch).toHaveBeenCalledTimes(1);
    const [calledUrl, init] = mockFetch.mock.calls[0] as [string, RequestInit];
    expect(calledUrl).toBe('https://api.example.test/prod/api/workspace');
    const headers = init.headers as Record<string, string>;
    expect(headers.Authorization).toBe('Bearer mock-cognito-id-jwt');
    expect(headers['X-Household-Id']).toBeUndefined();
    expect(headers['X-Demo-User-Id']).toBeUndefined();
  });

  it('includes X-Household-Id only when explicitly passed for multi-household selection', async () => {
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test/prod');
    mockFetchAuthSession.mockResolvedValue({
      tokens: { idToken: { toString: () => 'jwt-123' } },
    });

    const mockFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ memberships: [] }), { status: 200 })
    );
    vi.stubGlobal('fetch', mockFetch);

    await apiRequest('/api/workspace', { householdId: 'hh-second' });
    const [, init] = mockFetch.mock.calls[0] as [string, RequestInit];
    const headers = init.headers as Record<string, string>;
    expect(headers.Authorization).toBe('Bearer jwt-123');
    expect(headers['X-Household-Id']).toBe('hh-second');
  });

  it('throws ApiError 401 when Cognito session has no tokens without calling backend', async () => {
    mockFetchAuthSession.mockResolvedValue({ tokens: undefined });
    const mockFetch = vi.fn();
    vi.stubGlobal('fetch', mockFetch);

    await expect(fetchMemberships()).rejects.toMatchObject({
      name: 'ApiError',
      status: 401,
      code: 'UNAUTHORIZED',
    });
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it('surfaces 401, 403, and 500 backend errors cleanly without silent fallback', async () => {
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test/prod');
    mockFetchAuthSession.mockResolvedValue({
      tokens: { idToken: { toString: () => 'jwt-xyz' } },
    });

    // 401
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ error: 'Token expired' }), { status: 401 })
      )
    );
    await expect(fetchWorkspace()).rejects.toEqual(
      expect.objectContaining<Partial<ApiError>>({
        status: 401,
        code: 'UNAUTHORIZED',
        message: 'Token expired',
      })
    );

    // 403
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ error: 'Access denied' }), { status: 403 })
      )
    );
    await expect(
      createHouseholdApi({ name: 'Home', founderName: 'User' })
    ).rejects.toMatchObject({
      status: 403,
      code: 'FORBIDDEN',
      message: 'Access denied',
    });

    // 500
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ error: 'Internal server error.' }), { status: 500 })
      )
    );
    await expect(
      createTaskApi({
        title: 'Test',
        assignedToId: 'mem-1',
        dueDate: '2026-12-19',
        priority: 'High',
        category: 'Home',
        status: 'Pending',
        accepted: true,
      })
    ).rejects.toMatchObject({
      status: 500,
      code: 'SERVER',
    });
  });

  it('wires household, event, coordinator, and health endpoints correctly', async () => {
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test/prod');
    mockFetchAuthSession.mockResolvedValue({
      tokens: { idToken: { toString: () => 'jwt-abc' } },
    });

    const mockFetch = vi.fn().mockImplementation((url: string) => {
      if (url.endsWith('/api/health')) {
        return Promise.resolve(
          new Response(JSON.stringify({ status: 'ok', mode: 'aws' }), { status: 200 })
        );
      }
      return Promise.resolve(new Response(JSON.stringify({ ok: true }), { status: 200 }));
    });
    vi.stubGlobal('fetch', mockFetch);

    await checkHealth();
    // Health endpoint does not require Cognito Authorization header
    expect(
      (mockFetch.mock.calls[0][1].headers as Record<string, string>).Authorization
    ).toBeUndefined();

    await joinHouseholdApi({ inviteCode: 'SHARMA-2026', name: 'Rohan', role: 'Parent' });
    await createEventApi({
      title: 'Swimming',
      memberId: 'mem-1',
      date: '2026-12-19',
      startTime: '17:30',
      endTime: '18:30',
      category: 'Class',
      recurrence: 'weekly',
      reminderMinutes: 30,
      visibility: 'full',
      status: 'Confirmed',
    });
    await coordinateApi('Who can take Aarav?', '2026-12-19');

    expect(mockFetch).toHaveBeenCalledTimes(4);
  });

  it('wires suggestion scan, decisions, and reschedule PATCH endpoints', async () => {
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test/prod');
    mockFetchAuthSession.mockResolvedValue({ tokens: { idToken: { toString: () => 'jwt-ai' } } });
    const mockFetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ suggestions: [], created: 0, scannedAt: 'now', suggestion: { id: 's1', status: 'accepted' }, createdTask: null, event: { id: 'e1' }, conflicts: [] }), { status: 200 }));
    vi.stubGlobal('fetch', mockFetch);
    await scanSuggestionsApi({ referenceDate: '2026-12-21' }, 'hh-1');
    await confirmSuggestionApi({ suggestionId: 's1', decision: 'modify', assignedToId: 'm2' }, 'hh-1');
    await updateEventApi('e1', { date: '2026-12-22', startTime: '10:00', endTime: '11:00' }, 'hh-1');
    await updateTaskApi('task-1', { status: 'Completed' }, 'hh-1');
    expect(mockFetch.mock.calls.map(([url, init]) => [url, init?.method])).toEqual([
      ['https://api.example.test/prod/api/ai/suggestions/scan', 'POST'],
      ['https://api.example.test/prod/api/suggestions/confirm', 'POST'],
      ['https://api.example.test/prod/api/events/e1', 'PATCH'],
      ['https://api.example.test/prod/api/tasks/task-1', 'PATCH'],
    ]);
  });

  it('wires owner-scoped Tara memory and conversation APIs and sends coordinator continuity keys', async () => {
    vi.stubEnv('VITE_USE_API', 'true');
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test/prod');
    mockFetchAuthSession.mockResolvedValue({ tokens: { idToken: { toString: () => 'jwt-tara' } } });
    const mockFetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ personal: [], household: [], canManageHousehold: true, conversations: [], turns: [], total: 0, nextOffset: null }), { status: 200 }));
    vi.stubGlobal('fetch', mockFetch);
    await coordinateApi('Follow up', '2026-12-20', 'hh-1', 'conv-1', 'request-1');
    await listTaraMemoriesApi('hh-1');
    await createTaraMemoryApi({ scope: 'personal', content: 'Tea in the morning' }, 'hh-1');
    await updateTaraMemoryApi('mem-1', { scope: 'personal', content: 'Tea before work' }, 'hh-1');
    await deleteTaraMemoryApi('mem-1', 'hh-1');
    await listTaraConversationsApi('hh-1');
    await listTaraConversationTurnsApi('conv-1', 'hh-1');
    await clearTaraConversationsApi('hh-1');
    expect(JSON.parse(mockFetch.mock.calls[0][1].body)).toMatchObject({ conversationId: 'conv-1', idempotencyKey: 'request-1' });
    expect(mockFetch.mock.calls.map((call) => call[1].method || 'GET')).toEqual(['POST', 'GET', 'POST', 'PATCH', 'DELETE', 'GET', 'GET', 'DELETE']);
  });

  it('uses DELETE on the existing task resource', async () => {
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test/prod');
    mockFetchAuthSession.mockResolvedValue({ tokens: { idToken: { toString: () => 'jwt-task-delete' } } });
    const mockFetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ deleted: true, taskId: 'task-2' }), { status: 200 }));
    vi.stubGlobal('fetch', mockFetch);
    const result = await deleteTaskApi('task-2', 'hh-1');
    expect(result).toEqual({ deleted: true, taskId: 'task-2' });
    expect(mockFetch.mock.calls[0][0]).toBe('https://api.example.test/prod/api/tasks/task-2');
    expect(mockFetch.mock.calls[0][1].method).toBe('DELETE');
  });

  it('surfaces task status authorization, missing-task, validation and network errors', async () => {
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test/prod');
    mockFetchAuthSession.mockResolvedValue({ tokens: { idToken: { toString: () => 'jwt-task' } } });
    for (const status of [400, 403, 404]) {
      vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: `Task API ${status}` }), { status })));
      await expect(updateTaskApi('task-1', { status: 'Completed' })).rejects.toMatchObject({ status, message: `Task API ${status}` });
    }
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')));
    await expect(updateTaskApi('task-1', { status: 'Completed' })).rejects.toMatchObject({ status: 0, code: 'NETWORK' });
  });

  it('wires personal schedule CRUD endpoints with Cognito Bearer token', async () => {
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test/prod');
    mockFetchAuthSession.mockResolvedValue({
      tokens: { idToken: { toString: () => 'jwt-sched' } },
    });

    const mockFetch = vi.fn().mockImplementation(() =>
      Promise.resolve(new Response(JSON.stringify({ schedules: [], ok: true }), { status: 200 }))
    );
    vi.stubGlobal('fetch', mockFetch);

    await fetchSchedulesApi();
    await createScheduleApi({
      title: 'College Physics Lab',
      category: 'College',
      entryType: 'busy',
      date: '2026-12-21',
      startTime: '10:00',
      endTime: '12:00',
      isRecurring: true,
      weekdays: ['mon', 'wed'],
      startDate: '2026-12-21',
      endDate: null,
    });
    await updateScheduleApi('sched-1', { endTime: '13:00' });
    await deleteScheduleApi('sched-1');

    expect(mockFetch).toHaveBeenCalledTimes(4);
    expect(mockFetch.mock.calls[0][0]).toBe('https://api.example.test/prod/api/schedules');
    expect(mockFetch.mock.calls[1][1].method).toBe('POST');
    expect(mockFetch.mock.calls[2][0]).toBe('https://api.example.test/prod/api/schedules/sched-1');
    expect(mockFetch.mock.calls[2][1].method).toBe('PATCH');
    expect(mockFetch.mock.calls[3][1].method).toBe('DELETE');
    expect(
      (mockFetch.mock.calls[1][1].headers as Record<string, string>).Authorization
    ).toBe('Bearer jwt-sched');

    await fetchAvailabilityOverviewApi({
      date: '2026-12-21',
      startTime: '17:00',
      endTime: '19:00',
    });
    expect(mockFetch.mock.calls[4][0]).toBe(
      'https://api.example.test/prod/api/availability?date=2026-12-21&startTime=17%3A00&endTime=19%3A00'
    );
  });

  it('wires shared grocery CRUD endpoints with Cognito Bearer token and filters', async () => {
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test/prod');
    mockFetchAuthSession.mockResolvedValue({
      tokens: { idToken: { toString: () => 'jwt-grc' } },
    });

    const mockFetch = vi.fn().mockImplementation(() =>
      Promise.resolve(
        new Response(JSON.stringify({ groceries: [], grocery: { id: 'grc-1' }, deleted: true }), {
          status: 200,
        })
      )
    );
    vi.stubGlobal('fetch', mockFetch);

    await fetchGroceriesApi({ category: 'Dairy', purchased: 'false', assignedToId: 'mem-2' });
    await createGroceryApi({
      name: 'Fresh Curd',
      quantity: '500',
      unit: 'g',
      category: 'Dairy',
      priority: 'High',
      assignedToId: 'mem-2',
      notes: 'Homemade style',
      purchased: false,
      recurring: true,
    });
    await updateGroceryApi('grc-1', { purchased: true });
    await deleteGroceryApi('grc-1');

    expect(mockFetch).toHaveBeenCalledTimes(4);
    expect(mockFetch.mock.calls[0][0]).toBe(
      'https://api.example.test/prod/api/groceries?category=Dairy&purchased=false&assignedToId=mem-2'
    );
    expect(mockFetch.mock.calls[1][1].method).toBe('POST');
    expect(mockFetch.mock.calls[2][0]).toBe('https://api.example.test/prod/api/groceries/grc-1');
    expect(mockFetch.mock.calls[2][1].method).toBe('PATCH');
    expect(mockFetch.mock.calls[3][1].method).toBe('DELETE');
    expect(
      (mockFetch.mock.calls[1][1].headers as Record<string, string>).Authorization
    ).toBe('Bearer jwt-grc');
  });

  it('wires S3 presigned bill upload, OCR processing, download URL, and bill mutations', async () => {
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test/prod');
    mockFetchAuthSession.mockResolvedValue({
      tokens: { idToken: { toString: () => 'jwt-bill' } },
    });

    const mockFetch = vi.fn().mockImplementation((url: string) => {
      if (url.startsWith('https://s3.example.test/')) {
        return Promise.resolve(new Response(null, { status: 200 }));
      }
      if (url.endsWith('/api/bills/upload-url')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              billId: 'bil-1',
              uploadUrl: 'https://s3.example.test/households/hh-1/bills/bil-1/bill.pdf',
              s3Key: 'households/hh-1/bills/bil-1/bill.pdf',
              contentType: 'application/pdf',
              expiresIn: 300,
            }),
            { status: 200 }
          )
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            bills: [],
            bill: { id: 'bil-1', s3Key: 'households/hh-1/bills/bil-1/bill.pdf' },
            downloadUrl: 'https://s3.example.test/download',
            deleted: true,
          }),
          { status: 200 }
        )
      );
    });
    vi.stubGlobal('fetch', mockFetch);

    const up = await getBillUploadUrlApi({
      filename: 'Sample_Utility_Bill.pdf',
      contentType: 'application/pdf',
      fileSize: 2048,
    });
    await uploadFileToS3PresignedUrl(
      up.uploadUrl,
      new Blob(['%PDF-1.4'], { type: 'application/pdf' }),
      up.contentType
    );
    await processBillDocumentApi({
      billId: up.billId,
      s3Key: up.s3Key,
      filename: 'Sample_Utility_Bill.pdf',
      recurring: true,
    });
    await fetchBillsApi();
    await getBillDownloadUrlApi('bil-1');
    await updateBillApi('bil-1', { status: 'Paid' });
    await deleteBillApi('bil-1');

    expect(mockFetch).toHaveBeenCalledTimes(7);
    expect(mockFetch.mock.calls[0][0]).toBe('https://api.example.test/prod/api/bills/upload-url');
    expect(mockFetch.mock.calls[1][0]).toBe(
      'https://s3.example.test/households/hh-1/bills/bil-1/bill.pdf'
    );
    expect(mockFetch.mock.calls[1][1].method).toBe('PUT');
    // S3 presigned URL upload must NOT include Cognito Authorization header
    expect(
      (mockFetch.mock.calls[1][1].headers as Record<string, string>).Authorization
    ).toBeUndefined();
    expect(mockFetch.mock.calls[2][0]).toBe('https://api.example.test/prod/api/bills/process');
    expect(mockFetch.mock.calls[3][0]).toBe('https://api.example.test/prod/api/bills');
    expect(mockFetch.mock.calls[4][0]).toBe(
      'https://api.example.test/prod/api/bills/bil-1/download-url'
    );
    expect(mockFetch.mock.calls[5][1].method).toBe('PATCH');
    expect(mockFetch.mock.calls[6][1].method).toBe('DELETE');
  });

  it('uses server APIs for family roles, profile, preferences, event deletion and notifications', async () => {
    vi.stubEnv('VITE_USE_API', 'true');
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test');
    mockFetchAuthSession.mockResolvedValue({ tokens: { idToken: { toString: () => 'jwt-token' } } });
    const mockFetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ member: { id: 'mem-1' }, deleted: true, updated: 1 }), { status: 200 }));
    vi.stubGlobal('fetch', mockFetch);

    await updateMemberApi('mem-2', { role: 'Parent' }, 'hh-1');
    await updateMemberApi('mem-2', { scheduleVisibility: 'private' }, 'hh-1');
    await updateProfileApi('New Name', 'hh-1');
    await updatePreferencesApi({ dateFormat: 'YYYY-MM-DD', timeFormat: '24h', notifications: { taskAssignments: true, calendarUpdates: true, reminders: false } }, 'hh-1');
    await deleteEventApi('evt-1', 'hh-1');
    await markNotificationsReadApi('hh-1');

    expect(mockFetch).toHaveBeenCalledTimes(6);
    expect(mockFetch.mock.calls.map((call) => new URL(String(call[0])).pathname)).toEqual([
      '/api/members/mem-2', '/api/members/mem-2', '/api/profile',
      '/api/profile/preferences', '/api/events/evt-1', '/api/notifications/read',
    ]);
    expect(mockFetch.mock.calls[0][1].method).toBe('PATCH');
    expect(mockFetch.mock.calls[4][1].method).toBe('DELETE');
    expect(mockFetch.mock.calls[5][1].method).toBe('POST');
  });
});
