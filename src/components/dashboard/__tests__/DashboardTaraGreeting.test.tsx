import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { DashboardTaraGreeting, getDashboardTaraTip } from '../DashboardTaraGreeting';

describe('dashboard Tara greeting', () => {
  it('renders happy Tara inside the two-column hero bubble with greeting and accessible interaction', () => {
    const markup = renderToStaticMarkup(
      <DashboardTaraGreeting
        greetingTitle="Welcome back, Addy!"
        message="I've been keeping an eye on your home today. Here's a quick look at what needs your attention."
        onOpenCoordinator={vi.fn()}
      />
    );
    expect(markup).toContain('Welcome back, Addy!');
    expect(markup).toContain('data-expression="happy"');
    expect(markup).toContain('aria-label="Ask Tara about your household"');
    expect(markup).toContain('I&#x27;ve been keeping an eye on your home today.');
    expect(markup).toContain('tara-size-large');
    expect(markup).toContain('dashboard-tara-hero-grid');
    expect(markup).toContain('dashboard-tara-bubble');
  });
});

describe('Tara dashboard tips', () => {
  const noConflict = { conflictCount: 0, unassignedTaskCount: 0, noVisibleEveningEvents: false };

  it('prioritises a real visible conflict and does not expose another member', () => {
    expect(getDashboardTaraTip({ ...noConflict, conflictCount: 2 })).toContain('2 scheduling conflicts in the events you can see');
  });

  it('describes only factual task and event details', () => {
    expect(getDashboardTaraTip({ ...noConflict, unassignedTaskCount: 2 })).toContain('2 tasks still need someone');
    expect(getDashboardTaraTip({ ...noConflict, upcomingEventTitle: 'Family dinner', upcomingEventDate: '25 Dec' })).toContain('Your family event, Family dinner, is coming up on 25 Dec');
  });

  it('does not infer free availability from an empty evening calendar', () => {
    expect(getDashboardTaraTip({ ...noConflict, noVisibleEveningEvents: true })).toContain('visible calendar has no events scheduled');
  });
});
