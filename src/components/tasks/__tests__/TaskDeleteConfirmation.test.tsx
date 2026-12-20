import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { TaskDeleteConfirmation } from '../TaskDeleteConfirmation';

describe('task deletion confirmation', () => {
  it('asks for explicit confirmation and exposes cancel and delete actions', () => {
    const markup = renderToStaticMarkup(<TaskDeleteConfirmation open taskTitle="Buy groceries" onCancel={vi.fn()} onConfirm={vi.fn()} />);
    expect(markup).toContain('Delete this task?');
    expect(markup).toContain('Buy groceries');
    expect(markup).toContain('Cancel');
    expect(markup).toContain('Delete task');
    expect(markup).toContain('Related records are left unchanged');
  });

  it('disables both actions while server deletion is pending', () => {
    const markup = renderToStaticMarkup(<TaskDeleteConfirmation open taskTitle="Buy groceries" loading onCancel={vi.fn()} onConfirm={vi.fn()} />);
    expect(markup).toContain('disabled=""');
    expect(markup).toContain('Deleting…');
  });
});
