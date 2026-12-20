import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const mocked = vi.hoisted(() => ({ context: {} as Record<string, unknown> }));
vi.mock('../../../context/GharWiseContext', () => ({ useGharWise: () => mocked.context }));

import { AIAssistantPage, CoordinatorRecommendationCard, CoordinatorRequestStatus } from '../AIAssistantPage';
import { TaraFloatingCompanion } from '../../tara/TaraExperience';

const renderPage = () => renderToStaticMarkup(<MemoryRouter><AIAssistantPage /></MemoryRouter>);

describe('AI coordinator workspace', () => {
  beforeEach(() => {
    mocked.context = {
      suggestions: [], members: [{ id: 'm1', name: 'Mira', role: 'Parent' }],
      currentUser: { id: 'm1', name: 'Mira', role: 'Parent' },
      currentHousehold: { id: 'hh-1', name: 'Home', timezone: 'Asia/Kolkata' },
      allHouseholdEvents: [], visibleEvents: [], visiblePersonalSchedules: [], tasks: [], backendMode: 'local-demo',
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
    expect(markup).toContain('data-expression="happy"');
    expect(markup).toContain('Tara: Ask Tara');
    expect(markup).toContain('Ready to help with household coordination.');
    expect(markup).toContain('tara-coordinator-companion');
    expect(markup).toContain('aria-label="Tara: Ask Tara"');
    expect(markup).toContain('Refresh');
    expect(markup).toContain('Refresh to check for unassigned tasks, events and conflicts.');
  });

  it('respects frontend permission gating for approval controls', () => {
    mocked.context.can = (permission: string) => permission === 'use_ai_coordinator';
    const markup = renderPage();
    expect(markup).toContain('Talk to Tara, your AI Coordinator ✨');
    expect(markup).toContain('Ask Tara a question or tell her what you need...');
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
    expect(renderToStaticMarkup(<CoordinatorRequestStatus loading />)).toContain('Tara is checking schedules and workload');
    expect(renderToStaticMarkup(<CoordinatorRequestStatus error="Permission denied" />)).toContain('Permission denied');
    expect(renderToStaticMarkup(<CoordinatorRequestStatus success="Saved from server" />)).toContain('Saved from server');
  });

  it('labels AWS and demo workspaces without implying fake AI success', () => {
    mocked.context.backendMode = 'aws-connected';
    expect(renderPage()).toContain('Connected household workspace');
    mocked.context.backendMode = 'local-demo';
    expect(renderPage()).toContain('Demo workspace');
  });

  it('keeps the floating Tara launcher accessible and closed until the user opens it, and hides it when hidden=true', () => {
    const markup = renderToStaticMarkup(<MemoryRouter><TaraFloatingCompanion message="Good morning, Mira!" prompt="Review my tasks" frequency="friendly" userId="m1" householdId="hh-1" /></MemoryRouter>);
    expect(markup).toContain('aria-label="Open Tara companion"');
    expect(markup).toContain('aria-expanded="false"');
    expect(markup).toContain('tara-floating-launcher');
    expect(markup).not.toContain('Tara household briefing');

    const hiddenMarkup = renderToStaticMarkup(<MemoryRouter><TaraFloatingCompanion message="Good morning, Mira!" prompt="Review my tasks" frequency="friendly" userId="m1" householdId="hh-1" hidden /></MemoryRouter>);
    expect(hiddenMarkup).toBe('');
  });
});
