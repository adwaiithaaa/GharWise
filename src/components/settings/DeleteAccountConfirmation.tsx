import React, { useState } from 'react';
import { Modal } from '../common/Modal';

export const DeleteAccountConfirmation: React.FC<{
  open: boolean;
  loading?: boolean;
  error?: string | null;
  onCancel: () => void;
  onConfirm: () => void;
}> = ({ open, loading = false, error, onCancel, onConfirm }) => {
  const [confirmation, setConfirmation] = useState('');

  React.useEffect(() => {
    if (open) setConfirmation('');
  }, [open]);

  const confirmed = confirmation.trim() === 'DELETE';

  return (
    <Modal
      open={open}
      onClose={() => { if (!loading) onCancel(); }}
      title="Delete your account?"
      subtitle="This action is permanent and cannot be undone."
    >
      <div className="space-y-4">
        <div className="rounded-xl border border-[#F4CBC3] bg-[#FCEBE7] p-3 text-xs text-[#8F2F1D] space-y-1.5">
          <p className="font-bold">What happens when you delete your account:</p>
          <ul className="list-disc pl-4 space-y-1">
            <li>Your profile, preferences and personal schedules are permanently removed.</li>
            <li>Your household memberships are removed and you will be signed out everywhere.</li>
            <li>Shared household data — events, tasks, bills and documents — is preserved for the remaining members.</li>
            <li>If you are the only administrator of a household, you must transfer the Admin role first.</li>
          </ul>
        </div>
        <label className="block text-xs font-bold text-[#53645A]">
          Type <span className="font-mono text-[#B2432F]">DELETE</span> to confirm
          <input
            value={confirmation}
            onChange={(e) => setConfirmation(e.target.value)}
            placeholder="DELETE"
            autoComplete="off"
            disabled={loading}
            className="mt-1 block w-full rounded-xl border border-[#DDD5C2] bg-white px-3 py-2 text-sm font-medium text-[#1E2B24] focus:border-[#B2432F] focus:outline-none"
          />
        </label>
        {error && (
          <p className="rounded-xl border border-[#F4CBC3] bg-[#FCEBE7] px-3 py-2 text-xs font-semibold text-[#B2432F]">
            {error}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <button
            type="button"
            disabled={loading}
            onClick={onCancel}
            className="rounded-xl border border-[#DDD5C2] px-4 py-2 text-sm font-semibold text-[#5E6E64] disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={loading || !confirmed}
            onClick={onConfirm}
            className="rounded-xl bg-[#B2432F] px-4 py-2 text-sm font-bold text-white disabled:opacity-50"
          >
            {loading ? 'Deleting…' : 'Delete my account'}
          </button>
        </div>
      </div>
    </Modal>
  );
};
