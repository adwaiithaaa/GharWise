import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const mocked = vi.hoisted(() => ({ context: {} as Record<string, unknown> }));
vi.mock('../../../context/GharWiseContext', () => ({ useGharWise: () => mocked.context }));

import { AIAssistantPage, CoordinatorRecommendationCard, CoordinatorRequestStatus } from '../AIAssistantPage';

const renderPage = () => renderToStaticMarkup(<AIAssistantPage />);

describe('AI coordinator workspace', () => {
  beforeEach(() => {
    mocked.context = {
      suggestions: [], members: [{ id: 'm1', name: 'Mira', role: 'Parent' }],
      currentUser: { id: 'm1', name: 'Mira', role: 'Parent' },
      allHouseholdEvents: [], tasks: [], backendMode: 'local-demo',
      askCoordinator: vi.fn(), commitCoordinatorAction: vi.fn(),
      respondToSuggestion: vi.fn(), scanCoordinatorSuggestions: vi.fn(),
      can: () => true,
    };
  });

  it('renders multiple recommendations with distinct Available, Busy and Unknown states', () => {
    const recommendation = (availabilityState: 'Available' | 'Busy' | 'Unknown') => ({
      memberId: `m-${availabilityState}`, memberName: `Member ${availabilityState}`,
      availabilityState, explanation: 'Checked declared availability and schedule conflicts.', requiresConfirmation: true,
    });
    const action = { type: 'assign_responsibility' as const, title: 'Grocery shopping', assignedToId: 'm-Available', date: '2026-12-21' };
    const markup = renderToStaticMarkup(<div>
      {(['Available', 'Busy', 'Unknown'] as const).map((state) => <CoordinatorRecommendationCard key={state} recommendation={recommendation(state)} action={action} onApprove={() => undefined} onModify={() => undefined} onReject={() => undefined}/>) }
    </div>);
    expect(markup).toContain('Available');
    expect(markup).toContain('Busy');
    expect(markup).toContain('Unknown');
    expect(markup).toContain('Checked declared availability');
    expect(markup.match(/Approve/g)).toHaveLength(2);
    expect(markup.match(/Modify/g)).toHaveLength(2);
    expect(markup.match(/Reject/g)).toHaveLength(2);
  });

  it('explains the empty attention state and keeps refresh available', () => {
    const markup = renderPage();
    expect(markup).toContain('Refresh');
    expect(markup).toContain('Refresh to check for unassigned tasks, events and conflicts.');
  });

  it('respects frontend permission gating for approval controls', () => {
    mocked.context.can = (permission: string) => permission === 'use_ai_coordinator';
    const markup = renderPage();
    expect(markup).toContain('Ask your coordinator');
    expect(markup).not.toContain('Confirm and apply');
  });

  it('does not offer an approval action for a Busy recommendation', () => {
    const markup = renderToStaticMarkup(<CoordinatorRecommendationCard
      recommendation={{ memberId: 'm1', memberName: 'Mira', availabilityState: 'Busy', explanation: 'Has a conflict.', requiresConfirmation: true }}
      action={{ type: 'assign_responsibility', title: 'Pickup', assignedToId: 'm1' }}
      onApprove={() => undefined} onModify={() => undefined} onReject={() => undefined}
    />);
    expect(markup).toContain('Busy');
    expect(markup).not.toContain('Approve');
  });

  it('renders loading, error and success request states clearly', () => {
    expect(renderToStaticMarkup(<CoordinatorRequestStatus loading />)).toContain('Checking schedules and workload');
    expect(renderToStaticMarkup(<CoordinatorRequestStatus error="Permission denied" />)).toContain('Permission denied');
    expect(renderToStaticMarkup(<CoordinatorRequestStatus success="Saved from server" />)).toContain('Saved from server');
  });

  it('labels AWS and demo workspaces without implying fake AI success', () => {
    mocked.context.backendMode = 'aws-connected';
    expect(renderPage()).toContain('Connected household workspace');
    mocked.context.backendMode = 'local-demo';
    expect(renderPage()).toContain('Demo workspace');
  });
});
