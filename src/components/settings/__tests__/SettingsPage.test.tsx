import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const mocked = vi.hoisted(() => ({ context: {} as Record<string, unknown> }));
vi.mock('../../../context/GharWiseContext', () => ({ useGharWise: () => mocked.context }));

import { SettingsPage } from '../SettingsPage';

describe('Profile & Settings page', () => {
  beforeEach(() => {
    mocked.context = {
      gmailStatus: { provider: 'Gmail', oauthConfigured: true, connectionState: 'connected', accountEmail: 'rohan@example.test', scope: 'https://www.googleapis.com/auth/gmail.readonly' },
      whatsappStatus: { provider: 'WhatsApp Business', configured: true, signatureVerificationEnabled: true, connectionState: 'disconnected', phoneNumberId: null, verifiedMemberPhones: [] },
      syncingGmail: false, connectGmail: vi.fn(), syncGmail: vi.fn(), disconnectGmail: vi.fn(), linkWhatsAppPhone: vi.fn(),
      members: [], reviewQueue: [], backendMode: 'aws-connected', isApiMode: true,
      currentUser: { id: 'm1', householdId: 'hh-1', name: 'Rohan', displayName: 'Rohan', email: 'rohan@example.test', role: 'Parent', color: '#236B45', avatarBg: '#E6F2EA', scheduleVisibility: 'full', statusNote: '' },
      currentHousehold: { id: 'hh-1', name: 'Kapoor Home', inviteCode: 'KAP-1234', timezone: 'Asia/Kolkata', currency: 'INR', createdAt: 'now' },
      authUser: { userId: 'sub-1', username: 'rohan@example.test', name: 'Rohan', email: 'rohan@example.test', emailVerified: true },
      resetDemoData: vi.fn(), setActiveNav: vi.fn(), can: () => true, signOut: vi.fn(), updateProfile: vi.fn(), updateAccountPreferences: vi.fn(), deleteAccount: vi.fn(),
    };
  });

  it('renders profile, preferences, connected account status and security sections in AWS mode', () => {
    const html = renderToStaticMarkup(<SettingsPage />);
    expect(html).toContain('Profile &amp; Settings');
    expect(html).toContain('My Profile');
    expect(html).toContain('aria-label="Edit profile"');
    expect(html).toContain('Rohan');
    expect(html).toContain('rohan@example.test');
    expect(html).not.toContain('Save Changes');
    expect(html).not.toContain('>Cancel<');
    expect(html).toContain('Account Preferences');
    expect(html).toContain('Tara companion');
    expect(html).toContain('Preferred nickname for Tara');
    expect(html).toContain('Tara nickname');
    expect(html).toContain('Tara personality');
    expect(html).toContain('Enable Tara animations');
    expect(html).toContain('Enable Tara pop-ins');
    expect(html).toContain('Enable Tara conversational memory');
    expect(html).toContain('What Tara remembers');
    expect(html).toContain('Personal memories are private to you');
    expect(html).toContain('Clear conversation history');
    expect(html).toContain('Connected Accounts');
    expect(html).toContain('Gmail (Google OAuth 2.0)');
    expect(html).toContain('FastAPI only');
    expect(html).toContain('Security &amp; Account');
    expect(html).toContain('Email changes are managed through Cognito');
    expect(html).toContain('Delete Account');
    expect(html).toContain('Delete my account');
  });
});
