import React, { useState } from 'react';
import {
  BellRing,
  CheckCircle2,
  Database,
  Inbox,
  Link2,
  Mail,
  MessageCircle,
  PhoneCall,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Unlink,
} from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { ConnectionState } from '../../types';
import { StatusBadge } from '../common/StatusBadge';

function badgeToneForState(state: ConnectionState): 'green' | 'amber' | 'neutral' {
  if (state === 'connected') return 'green';
  if (state === 'needs_attention') return 'amber';
  return 'neutral';
}

function labelForState(state: ConnectionState): string {
  if (state === 'connected') return 'Connected';
  if (state === 'needs_attention') return 'Needs attention';
  return 'Disconnected';
}

export const SettingsPage: React.FC = () => {
  const {
    gmailStatus,
    whatsappStatus,
    syncingGmail,
    connectGmail,
    syncGmail,
    disconnectGmail,
    linkWhatsAppPhone,
    members,
    reviewQueue,
    backendMode,
    currentUser,
    resetDemoData,
    setActiveNav,
    can,
  } = useGharWise();

  const [linkMemberId, setLinkMemberId] = useState(currentUser?.id || '');
  const [linkPhone, setLinkPhone] = useState(currentUser?.phone || '+91-98200-11001');

  const pendingReviews = reviewQueue.filter((r) => r.status === 'pending');

  const handleLinkPhone = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!linkMemberId || !linkPhone.trim()) return;
    await linkWhatsAppPhone(linkMemberId, linkPhone.trim());
  };

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold text-[#1E2B24]">
            Settings &amp; Connected Accounts
          </h1>
          <p className="text-xs sm:text-sm text-[#5E6E64]">
            Connect Google Gmail (read-only OAuth) and WhatsApp Business Cloud API with environment-configured credentials.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setActiveNav('inbox')}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#E6F2EA] text-[#1D5C3B] text-xs font-bold hover:bg-[#D8EBE0]"
          >
            <Inbox className="h-3.5 w-3.5" />
            Open Inbox ({pendingReviews.length})
          </button>
          <button
            onClick={resetDemoData}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-[#DDD5C2] bg-white text-xs font-bold text-[#4B5A51] hover:bg-[#FAF7EF]"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset Local Data
          </button>
        </div>
      </div>

      {/* Connected Accounts */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Gmail OAuth Card */}
        <div className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-4 flex flex-col justify-between">
          <div className="space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="h-10 w-10 rounded-2xl bg-[#FCECE2] text-[#B35829] flex items-center justify-center shrink-0">
                  <Mail className="h-5 w-5" />
                </div>
                <div>
                  <h3 className="text-base font-bold text-[#1E2B24]">Gmail (Google OAuth 2.0)</h3>
                  <p className="text-xs text-[#6A7970]">
                    {gmailStatus.accountEmail || 'No Gmail account connected'}
                  </p>
                </div>
              </div>
              <StatusBadge
                label={labelForState(gmailStatus.connectionState)}
                tone={badgeToneForState(gmailStatus.connectionState)}
                dot
              />
            </div>

            <div className="rounded-xl bg-[#FAF7EF] border border-[#EFE9D8] p-3 text-xs text-[#4B5A51] space-y-1">
              <p>
                <strong className="text-[#1E2B24]">Minimum Scope:</strong>{' '}
                <code className="font-mono text-[11px]">{gmailStatus.scope}</code>
              </p>
              <p>
                <strong className="text-[#1E2B24]">OAuth Config:</strong>{' '}
                {gmailStatus.oauthConfigured
                  ? 'Client credentials detected in backend env'
                  : 'Set GOOGLE_OAUTH_CLIENT_ID & GOOGLE_OAUTH_CLIENT_SECRET'}
              </p>
              {gmailStatus.lastSyncedAt && (
                <p>
                  <strong className="text-[#1E2B24]">Last Synced:</strong>{' '}
                  {gmailStatus.lastSyncedAt}
                </p>
              )}
            </div>

            {gmailStatus.lastError && (
              <div className="rounded-xl bg-[#FCEBE7] border border-[#F4CBC3] p-3 text-xs font-medium text-[#B2432F]">
                {gmailStatus.lastError}
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2 pt-1">
            {gmailStatus.connectionState === 'connected' ? (
              <>
                <button
                  disabled={!can('manage_integrations') || syncingGmail}
                  onClick={syncGmail}
                  className="flex-1 inline-flex items-center justify-center gap-1.5 py-2.5 px-3 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537] disabled:opacity-50"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${syncingGmail ? 'animate-spin' : ''}`} />
                  {syncingGmail ? 'Syncing...' : 'Sync Emails Now'}
                </button>
                <button
                  disabled={!can('manage_integrations')}
                  onClick={disconnectGmail}
                  className="inline-flex items-center justify-center gap-1.5 py-2.5 px-3 rounded-xl border border-[#DDD5C2] bg-white text-xs font-bold text-[#B2432F] hover:bg-[#FCEBE7] disabled:opacity-50"
                >
                  <Unlink className="h-3.5 w-3.5" />
                  Disconnect
                </button>
              </>
            ) : (
              <button
                disabled={!can('manage_integrations')}
                onClick={connectGmail}
                className="w-full inline-flex items-center justify-center gap-1.5 py-2.5 px-4 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537] disabled:opacity-50"
              >
                <Link2 className="h-3.5 w-3.5" />
                {gmailStatus.connectionState === 'needs_attention'
                  ? 'Reconnect Gmail Account'
                  : 'Connect Gmail'}
              </button>
            )}
          </div>
        </div>

        {/* WhatsApp Business Cloud API Card */}
        <div className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-4 flex flex-col justify-between">
          <div className="space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="h-10 w-10 rounded-2xl bg-[#E6F2EA] text-[#236B45] flex items-center justify-center shrink-0">
                  <MessageCircle className="h-5 w-5" />
                </div>
                <div>
                  <h3 className="text-base font-bold text-[#1E2B24]">WhatsApp Business Cloud API</h3>
                  <p className="text-xs text-[#6A7970]">
                    {whatsappStatus.phoneNumberId
                      ? `Phone ID: ${whatsappStatus.phoneNumberId}`
                      : 'Meta Cloud API credentials not configured'}
                  </p>
                </div>
              </div>
              <StatusBadge
                label={labelForState(whatsappStatus.connectionState)}
                tone={badgeToneForState(whatsappStatus.connectionState)}
                dot
              />
            </div>

            <div className="rounded-xl bg-[#FAF7EF] border border-[#EFE9D8] p-3 text-xs text-[#4B5A51] space-y-1">
              <p>
                <strong className="text-[#1E2B24]">Webhook Endpoint:</strong>{' '}
                <code className="font-mono text-[11px]">/api/integrations/whatsapp/webhook</code>
              </p>
              <p>
                <strong className="text-[#1E2B24]">Signature Verification:</strong>{' '}
                {whatsappStatus.signatureVerificationEnabled
                  ? 'HMAC-SHA256 (X-Hub-Signature-256) active'
                  : 'Set WHATSAPP_APP_SECRET to enforce signature checks'}
              </p>
              <p>
                <strong className="text-[#1E2B24]">Privacy Guard:</strong> Processes forwarded
                messages from verified household phone numbers only.
              </p>
            </div>
          </div>

          <div className="text-[11px] text-[#5E6E64] flex items-center gap-1.5">
            <ShieldCheck className="h-3.5 w-3.5 text-[#236B45]" />
            <span>
              {whatsappStatus.verifiedMemberPhones.length} verified member phone number(s) linked in{' '}
              {currentUser?.householdId}.
            </span>
          </div>
        </div>
      </div>

      {/* Link Verified WhatsApp Phone Numbers + Backend Status */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <form
          onSubmit={handleLinkPhone}
          className="lg:col-span-7 rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-4"
        >
          <div className="flex items-center gap-2">
            <PhoneCall className="h-4 w-4 text-[#236B45]" />
            <h3 className="text-base font-bold text-[#1E2B24]">
              Link Verified WhatsApp Phone Numbers
            </h3>
          </div>
          <p className="text-xs text-[#6A7970]">
            Incoming WhatsApp messages are matched strictly against verified household member phone
            numbers. Unknown senders are never attached to any household.
          </p>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <select
              value={linkMemberId}
              onChange={(e) => setLinkMemberId(e.target.value)}
              className="px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-xs font-semibold"
            >
              {members.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.displayName}
                </option>
              ))}
            </select>
            <input
              type="text"
              placeholder="+91-98200-11002"
              value={linkPhone}
              onChange={(e) => setLinkPhone(e.target.value)}
              className="px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-xs font-mono"
            />
            <button
              type="submit"
              className="px-4 py-2 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]"
            >
              Verify &amp; Link Phone
            </button>
          </div>

          {whatsappStatus.verifiedMemberPhones.length > 0 && (
            <div className="space-y-1.5 pt-1">
              {whatsappStatus.verifiedMemberPhones.map((vp) => (
                <div
                  key={vp.memberId}
                  className="flex items-center justify-between px-3 py-2 rounded-xl bg-[#F2F7F3] border border-[#CCE4D4] text-xs"
                >
                  <span className="font-bold text-[#1E2B24]">{vp.name}</span>
                  <span className="inline-flex items-center gap-1 font-mono text-[#236B45]">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    {vp.phone}
                  </span>
                </div>
              ))}
            </div>
          )}
        </form>

        {/* Backend & Environment Summary */}
        <div className="lg:col-span-5 rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-3">
          <div className="flex items-center gap-2">
            <Database className="h-4 w-4 text-[#236B45]" />
            <h3 className="text-sm font-bold text-[#1E2B24]">Integration Runtime &amp; Security</h3>
          </div>
          <div className="space-y-2 text-xs text-[#4B5A51]">
            <p className="flex justify-between">
              <span>Backend Connection:</span>
              <strong className="text-[#1E2B24]">{backendMode}</strong>
            </p>
            <p className="flex justify-between">
              <span>OAuth Token Storage:</span>
              <span>Encrypted server-side (Fernet)</span>
            </p>
            <p className="flex justify-between">
              <span>Gmail Access Mode:</span>
              <span>Read-only (gmail.readonly)</span>
            </p>
            <p className="flex justify-between">
              <span>WhatsApp Policy:</span>
              <span>Forwarded + Approved Templates</span>
            </p>
            <p className="flex justify-between items-center">
              <span className="inline-flex items-center gap-1">
                <BellRing className="h-3 w-3 text-[#236B45]" /> Confirmation Gate:
              </span>
              <span>Always Required</span>
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};
