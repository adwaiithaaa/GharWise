import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { Tara, TaraArtworkFallback } from '../Tara';
import { TARA_ANIMATION_CLASSES, TARA_EXPRESSION_ASSETS, TARA_EXPRESSION_LABELS } from '../taraAnimations';
import { getTaraCoordinatorExpression, getTaraCoordinatorMessage } from '../taraCoordinatorState';
import { TaraExpression } from '../taraTypes';

const EXPRESSIONS: TaraExpression[] = [
  'happy', 'thinking', 'alert', 'celebrating', 'curious', 'concerned', 'sleepy', 'goodbye', 'sassy',
];

describe('Tara', () => {
  it('maps and renders all nine expressions to separate transparent WebP assets', () => {
    const sources = new Set<string>();
    for (const expression of EXPRESSIONS) {
      const asset = TARA_EXPRESSION_ASSETS[expression];
      sources.add(asset);
      const markup = renderToStaticMarkup(<Tara expression={expression} animated={false} />);
      expect(markup).toContain(`data-expression="${expression}"`);
      expect(markup).toContain(`src="${asset}"`);
      expect(asset.endsWith('.webp')).toBe(true);
      expect(TARA_EXPRESSION_LABELS[expression]).toBeTruthy();
    }
    expect(sources.size).toBe(9);
  });

  it('supports the sassy state with its own artwork and label', () => {
    expect(TARA_EXPRESSION_ASSETS.sassy).toContain('tara_sassy.webp');
    expect(TARA_EXPRESSION_LABELS.sassy).toBe('sassy');
    expect(renderToStaticMarkup(<Tara expression="sassy" />)).toContain('data-expression="sassy"');
  });

  it('keeps expression and animation independent and supports still mode', () => {
    const markup = renderToStaticMarkup(<Tara expression="concerned" animation="walk" animated={false} />);
    expect(markup).toContain('data-expression="concerned"');
    expect(markup).toContain('data-animation="walk"');
    expect(markup).toContain('tara-motion-still');
    expect(TARA_ANIMATION_CLASSES.walk).toBe('tara-motion-walk');
    const celebration = renderToStaticMarkup(<Tara expression="celebrating" animation="celebrate" />);
    expect(celebration).toContain('tara-motion-celebrate');
    expect(celebration).toContain('tara-sparkles');
    expect(celebration).toContain('tara-body');
    const thinking = renderToStaticMarkup(<Tara expression="thinking" animation="idle" />);
    expect(thinking).toContain('tara-thinking-dots');
    expect(thinking).toContain('tara-blink-lid');
    expect(Object.values(TARA_ANIMATION_CLASSES)).toHaveLength(8);
  });

  it('renders accessible interactive control and optional speech bubble', () => {
    const markup = renderToStaticMarkup(<Tara interactive label="Ask Tara" message="I can help." />);
    expect(markup).toContain('<button');
    expect(markup).toContain('aria-label="Ask Tara"');
    expect(markup).toContain('aria-expanded="true"');
    expect(markup).toContain('I can help.');
  });

  it('includes an image error handler and a visible fallback for missing assets', () => {
    const markup = renderToStaticMarkup(<Tara expression="happy" />);
    const fallback = renderToStaticMarkup(<TaraArtworkFallback />);
    expect(markup).toContain('tara-artwork');
    expect(fallback).toContain('Tara artwork unavailable');
    expect(TARA_EXPRESSION_ASSETS.happy).toContain('tara_happy.webp');
  });

  it('maps coordinator activity and responses to truthful moods and messages', () => {
    const base = { processing: false, confirmed: false, conflictCount: 0, asksQuestion: false, pendingSuggestionCount: 0, overdueTaskCount: 0, successfulRequestCount: 0 };
    expect(getTaraCoordinatorExpression({ ...base, processing: true })).toBe('thinking');
    expect(getTaraCoordinatorExpression({ ...base, asksQuestion: true })).toBe('curious');
    expect(getTaraCoordinatorExpression({ ...base, conflictCount: 1 })).toBe('alert');
    expect(getTaraCoordinatorExpression({ ...base, pendingSuggestionCount: 1 })).toBe('concerned');
    expect(getTaraCoordinatorExpression({ ...base, confirmed: true })).toBe('celebrating');
    expect(getTaraCoordinatorExpression({ ...base, successfulRequestCount: 4 })).toBe('sassy');
    expect(getTaraCoordinatorMessage('celebrating', base)).toContain('Confirmed');
    expect(getTaraCoordinatorMessage('curious', { ...base, questionMessage: 'Which day works?' })).toBe('Which day works?');
  });

});
