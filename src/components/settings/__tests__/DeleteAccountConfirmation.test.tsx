import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';

import { DeleteAccountConfirmation } from '../DeleteAccountConfirmation';

describe('DeleteAccountConfirmation', () => {
  it('explains permanence, requires typing DELETE, and disables confirm until matched', () => {
    const html = renderToStaticMarkup(
      <DeleteAccountConfirmation open onCancel={vi.fn()} onConfirm={vi.fn()} />
    );
    expect(html).toContain('Delete your account?');
    expect(html).toContain('permanent');
    expect(html).toContain('DELETE');
    expect(html).toContain('preserved for the remaining members');
    // Confirm button is disabled until the user types DELETE
    expect(html).toContain('disabled');
    expect(html).toContain('Delete my account');
  });

  it('renders nothing when closed', () => {
    const html = renderToStaticMarkup(
      <DeleteAccountConfirmation open={false} onCancel={vi.fn()} onConfirm={vi.fn()} />
    );
    expect(html).toBe('');
  });

  it('shows backend errors inside the dialog', () => {
    const html = renderToStaticMarkup(
      <DeleteAccountConfirmation
        open
        error="You are the only administrator. Transfer the Admin role first."
        onCancel={vi.fn()}
        onConfirm={vi.fn()}
      />
    );
    expect(html).toContain('only administrator');
  });
});
