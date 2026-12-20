import { TaraExpression } from './taraTypes';

export interface TaraCoordinatorSignals {
  processing: boolean;
  confirmed: boolean;
  conflictCount: number;
  errorMessage?: string;
  asksQuestion: boolean;
  pendingSuggestionCount: number;
  overdueTaskCount: number;
  successfulRequestCount: number;
  questionMessage?: string;
}

export function getTaraCoordinatorExpression(signals: TaraCoordinatorSignals): TaraExpression {
  if (signals.processing) return 'thinking';
  if (signals.confirmed) return 'celebrating';
  if (signals.conflictCount > 0) return 'alert';
  if (signals.errorMessage || signals.pendingSuggestionCount > 0 || signals.overdueTaskCount > 0) return 'concerned';
  if (signals.asksQuestion) return 'curious';
  if (signals.successfulRequestCount > 0 && signals.successfulRequestCount % 4 === 0) return 'sassy';
  return 'happy';
}

export function getTaraCoordinatorMessage(
  expression: TaraExpression,
  signals: TaraCoordinatorSignals,
  nickname?: string
): string {
  const safeNick = nickname?.trim();
  const prefix = safeNick ? `${safeNick}, ` : '';
  switch (expression) {
    case 'thinking':
      return safeNick
        ? `Hold on ${safeNick} — I’m checking your household schedule and workload…`
        : 'I’m checking the household schedule and workload…';
    case 'celebrating':
      return safeNick
        ? `Confirmed for you, ${safeNick}! The coordinator reported the change as successful.`
        : 'Confirmed. The coordinator reported the change as successful.';
    case 'alert':
      return `${prefix}${signals.conflictCount} scheduling conflict${signals.conflictCount === 1 ? '' : 's'} need review below.`;
    case 'concerned':
      if (signals.errorMessage) return `The coordinator couldn’t finish that request: ${signals.errorMessage}`;
      if (signals.pendingSuggestionCount > 0) return `${prefix}${signals.pendingSuggestionCount} pending suggestion${signals.pendingSuggestionCount === 1 ? '' : 's'} need review.`;
      return `${prefix}${signals.overdueTaskCount} overdue task${signals.overdueTaskCount === 1 ? '' : 's'} need attention.`;
    case 'curious': {
      const question = signals.questionMessage?.trim();
      if (!question) return 'I have a follow-up question. See the coordinator response below.';
      return question.length > 140 ? `${question.slice(0, 137)}…` : question;
    }
    case 'sassy':
      return `That’s ${signals.successfulRequestCount} coordinator chats${safeNick ? `, ${safeNick}` : ''}. I’m getting good at this, if I do say so myself.`;
    default:
      return safeNick
        ? `Hi ${safeNick}! Ready to help with household coordination.`
        : 'Ready to help with household coordination.';
  }
}
