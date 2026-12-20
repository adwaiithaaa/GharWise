import React from 'react';
import { Tara } from '../tara';
import { useTaraHeroChoreography } from '../tara/TaraExperience';

export interface DashboardTaraGreetingProps {
  message: string;
  onOpenCoordinator: () => void;
  animationsEnabled?: boolean;
  greetingTitle?: string;
  metaLabel?: string;
  heroKey?: string;
  children?: React.ReactNode;
}

export interface DashboardTaraTipFacts {
  conflictCount: number;
  unassignedTaskCount: number;
  upcomingEventTitle?: string;
  upcomingEventDate?: string;
  noVisibleEveningEvents: boolean;
}

export function getDashboardTaraTip(facts: DashboardTaraTipFacts): string {
  if (facts.conflictCount > 0) {
    return `I've spotted ${facts.conflictCount} scheduling conflict${facts.conflictCount === 1 ? '' : 's'} in the events you can see. Shall we sort it out?`;
  }
  if (facts.unassignedTaskCount > 0) {
    return `${facts.unassignedTaskCount} task${facts.unassignedTaskCount === 1 ? '' : 's'} still need${facts.unassignedTaskCount === 1 ? 's' : ''} someone to take them on.`;
  }
  if (facts.upcomingEventTitle) {
    return `Your family event, ${facts.upcomingEventTitle}, is coming up${facts.upcomingEventDate ? ` on ${facts.upcomingEventDate}` : ''}. Shall we prepare?`;
  }
  if (facts.noVisibleEveningEvents) {
    return "Your visible calendar has no events scheduled for this evening. Want to plan something nice with your family?";
  }
  return 'I can help you plan around the tasks and events on your household calendar.';
}

export const DashboardTaraGreeting: React.FC<DashboardTaraGreetingProps> = ({
  message,
  onOpenCoordinator,
  animationsEnabled = true,
  greetingTitle,
  metaLabel,
  heroKey = 'dashboard-hero',
  children,
}) => {
  const { expression, animation, triggerBounce } = useTaraHeroChoreography({
    animated: animationsEnabled,
    heroKey,
  });

  return (
    <div className="dashboard-tara-hero-grid">
      <div className="dashboard-tara-hero-character">
        <Tara
          expression={expression}
          animation={animation}
          size="large"
          animated={animationsEnabled}
          interactive
          label="Ask Tara about your household"
          onInteract={triggerBounce}
          className="dashboard-tara-hero-art"
        />
        <span className="dashboard-tara-shadow" aria-hidden="true" />
      </div>

      <div className="dashboard-tara-hero-main">
        {metaLabel && <p className="dashboard-tara-eyebrow">{metaLabel}</p>}
        <div className="dashboard-tara-bubble">
          {greetingTitle && (
            <h1 id="dashboard-tara-title" className="dashboard-tara-title">
              {greetingTitle} <span aria-hidden="true">👋</span>
            </h1>
          )}
          <p className="dashboard-tara-bubble-copy">{message}</p>
        </div>
        {children}
        {!children && (
          <div className="dashboard-tara-quick-actions">
            <button type="button" onClick={onOpenCoordinator} className="dashboard-tara-primary-cta">
              Ask Tara anything
            </button>
          </div>
        )}
      </div>

      <svg
        className="dashboard-tara-scenery"
        viewBox="0 0 260 150"
        fill="none"
        aria-hidden="true"
      >
        <path d="M0 150 C50 96, 128 84, 260 112 L260 150 Z" fill="#DDEBD5" opacity="0.62" />
        <path d="M62 150 C122 106, 198 102, 260 124 L260 150 Z" fill="#CFE2C4" opacity="0.72" />
        <g transform="translate(158 58)" opacity="0.82">
          <rect x="10" y="24" width="46" height="36" rx="5" fill="#FFFDF8" stroke="#E0D3BC" strokeWidth="2" />
          <path d="M4 26 L33 4 L62 26 Z" fill="#E89A65" />
          <rect x="27" y="40" width="12" height="20" rx="3" fill="#D59A62" />
          <rect x="16" y="32" width="8" height="8" rx="2" fill="#E6F2EA" />
          <rect x="42" y="32" width="8" height="8" rx="2" fill="#E6F2EA" />
          <path d="M-12 22 C-22 12, -14 2, -6 10 C0 2, 10 10, -2 22 Z" fill="none" stroke="#E8AE68" strokeWidth="1.6" opacity="0.7" />
        </g>
      </svg>
    </div>
  );
};
