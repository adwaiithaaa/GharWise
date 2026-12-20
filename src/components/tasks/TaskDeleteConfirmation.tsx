import React from 'react';
import { Modal } from '../common/Modal';

export const TaskDeleteConfirmation: React.FC<{
  open: boolean;
  taskTitle?: string;
  loading?: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}> = ({ open, taskTitle, loading = false, onCancel, onConfirm }) => (
  <Modal
    open={open && Boolean(taskTitle)}
    onClose={() => { if (!loading) onCancel(); }}
    title="Delete this task?"
    subtitle="This removes the task from this household. Related records are left unchanged."
  >
    <div className="space-y-4">
      <p className="text-sm text-[#405047]">Delete <strong>{taskTitle}</strong>? This can’t be undone.</p>
      <div className="flex justify-end gap-2">
        <button type="button" disabled={loading} onClick={onCancel} className="rounded-xl border border-[#DDD5C2] px-4 py-2 text-sm font-semibold text-[#5E6E64] disabled:opacity-50">Cancel</button>
        <button type="button" disabled={loading} onClick={onConfirm} className="rounded-xl bg-[#B2432F] px-4 py-2 text-sm font-bold text-white disabled:opacity-50">{loading ? 'Deleting…' : 'Delete task'}</button>
      </div>
    </div>
  </Modal>
);
