import React, { useMemo, useState } from 'react';
import {
  AlertCircle,
  Check,
  CheckSquare,
  Plus,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { getTodayISO } from '../../data/demoData';
import { MemberAvatar } from '../common/Illustrations';
import { StatusBadge } from '../common/StatusBadge';
import { QuickTaskModal } from '../dashboard/QuickModals';
import { TaskDeleteConfirmation } from './TaskDeleteConfirmation';
import { TaraCompanion } from '../tara/TaraExperience';

export const TasksPage: React.FC = () => {
  const {
    tasks,
    members,
    currentUser,
    toggleTaskStatus,
    acceptTaskAssignment,
    deleteTask,
    can,
    setActiveNav,
  } = useGharWise();

  const [tab, setTab] = useState<'all' | 'pending' | 'overdue' | 'completed'>('all');
  const [memberFilter, setMemberFilter] = useState<string>('all');
  const [modalOpen, setModalOpen] = useState(false);
  const [updatingTaskId, setUpdatingTaskId] = useState<string | null>(null);
  const [taskToDeleteId, setTaskToDeleteId] = useState<string | null>(null);
  const [deletingTask, setDeletingTask] = useState(false);

  const today = getTodayISO();
  const taskToDelete = tasks.find((task) => task.id === taskToDeleteId);
  const unassignedCount = tasks.filter((task) => task.status === 'Pending' && !task.assignedToId).length;
  const overdueCount = tasks.filter((task) => task.status === 'Pending' && task.dueDate < today).length;

  const counts = useMemo(() => {
    const pending = tasks.filter((t) => t.status === 'Pending');
    const overdue = pending.filter((t) => t.dueDate < today);
    const completed = tasks.filter((t) => t.status === 'Completed');
    return { all: tasks.length, pending: pending.length, overdue: overdue.length, completed: completed.length };
  }, [tasks, today]);

  const filtered = useMemo(() => {
    return tasks.filter((t) => {
      if (memberFilter !== 'all' && t.assignedToId !== memberFilter) return false;
      if (tab === 'pending') return t.status === 'Pending';
      if (tab === 'completed') return t.status === 'Completed';
      if (tab === 'overdue') return t.status === 'Pending' && t.dueDate < today;
      return true;
    });
  }, [tasks, tab, memberFilter, today]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold text-[#1E2B24]">Household Tasks</h1>
          <p className="text-xs sm:text-sm text-[#5E6E64]">
            Track pending, overdue, and completed responsibilities with explicit member acceptance.
          </p>
        </div>

        <TaraCompanion
          expression={overdueCount > 0 ? 'sassy' : unassignedCount > 0 ? 'curious' : 'happy'}
          message={overdueCount > 0 ? `${overdueCount} task${overdueCount === 1 ? ' has' : 's have'} passed its due date.` : unassignedCount > 0 ? `${unassignedCount} pending task${unassignedCount === 1 ? ' is' : 's are'} waiting for an owner.` : tasks.length === 0 ? 'No tasks yet. Add one whenever your household needs it.' : 'Your task list has no overdue or unassigned pending tasks.'}
          prompt={unassignedCount > 0 ? 'Help assign the unassigned household tasks' : 'Help me plan household responsibilities'}
          actionLabel="Plan tasks"
        />

        <div className="flex items-center gap-2.5">
          <button
            onClick={() => setActiveNav('assistant')}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#E6F2EA] text-[#1D5C3B] text-xs font-bold hover:bg-[#D8EBE0]"
          >
            <Sparkles className="h-3.5 w-3.5" />
            Ask AI Coordinator
          </button>
          {can('create_task') && (
            <button
              onClick={() => setModalOpen(true)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]"
            >
              <Plus className="h-4 w-4" />
              New Task
            </button>
          )}
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 bg-white rounded-2xl border border-[#EAE3D2] p-3.5 shadow-card">
        <div className="flex flex-wrap gap-1.5">
          {(
            [
              { id: 'all', label: `All (${counts.all})` },
              { id: 'pending', label: `Pending (${counts.pending})` },
              { id: 'overdue', label: `Overdue (${counts.overdue})` },
              { id: 'completed', label: `Completed (${counts.completed})` },
            ] as const
          ).map((item) => (
            <button
              key={item.id}
              onClick={() => setTab(item.id)}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-colors ${
                tab === item.id
                  ? 'bg-[#236B45] text-white'
                  : 'bg-[#FAF7EF] text-[#5E6E64] hover:bg-[#EFE9D8]'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        <select
          value={memberFilter}
          onChange={(e) => setMemberFilter(e.target.value)}
          className="px-3 py-1.5 rounded-xl border border-[#DDD5C2] bg-[#FAF7EF] text-xs font-semibold text-[#1E2B24]"
        >
          <option value="all">All Family Members</option>
          {members.map((m) => (
            <option key={m.id} value={m.id}>
              {m.displayName}
            </option>
          ))}
        </select>
      </div>

      {/* Task List */}
      <div className="space-y-3">
        {filtered.length === 0 ? (
          <div className="rounded-3xl bg-white border border-[#EAE3D2] p-10 text-center text-sm text-[#6A7970]">
            <CheckSquare className="h-8 w-8 mx-auto mb-2 text-[#85C09D]" />
            No tasks match this filter.
          </div>
        ) : (
          filtered.map((task) => {
            const assignee = members.find((m) => m.id === task.assignedToId);
            const isOverdue = task.status === 'Pending' && task.dueDate < today;
            const needsAcceptance = !task.accepted && task.assignedToId === currentUser?.id;

            return (
              <div
                key={task.id}
                className="rounded-2xl bg-white border border-[#EAE3D2] p-4 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-4"
              >
                <div className="flex items-start gap-3">
                  <button
                    type="button"
                    disabled={updatingTaskId === task.id}
                    aria-label={task.status === 'Completed' ? `Reopen ${task.title}` : `Complete ${task.title}`}
                    onClick={async () => {
                      setUpdatingTaskId(task.id);
                      try { await toggleTaskStatus(task.id); } finally { setUpdatingTaskId(null); }
                    }}
                    className={`mt-0.5 h-5 w-5 rounded-md border flex items-center justify-center shrink-0 transition-colors disabled:opacity-50 ${
                      task.status === 'Completed'
                        ? 'bg-[#236B45] border-[#236B45] text-white'
                        : 'bg-white border-[#C9C1AE] hover:border-[#236B45]'
                    }`}
                  >
                    {task.status === 'Completed' && <Check className="h-3.5 w-3.5" />}
                  </button>
                  <div>
                    <p
                      className={`text-sm font-bold ${
                        task.status === 'Completed'
                          ? 'line-through text-[#88948D]'
                          : 'text-[#1E2B24]'
                      }`}
                    >
                      {task.title}
                    </p>
                    <div className="flex flex-wrap items-center gap-2 mt-1.5">
                      <StatusBadge
                        label={task.priority}
                        tone={
                          task.priority === 'High'
                            ? 'rose'
                            : task.priority === 'Medium'
                            ? 'amber'
                            : 'neutral'
                        }
                      />
                      <span className="text-xs px-2 py-0.5 rounded-lg bg-[#FAF7EF] border border-[#EFE9D8] text-[#5E6E64]">
                        {task.category}
                      </span>
                      <span
                        className={`text-xs font-semibold inline-flex items-center gap-1 ${
                          isOverdue ? 'text-[#B2432F]' : 'text-[#6A7970]'
                        }`}
                      >
                        {isOverdue && <AlertCircle className="h-3.5 w-3.5" />}
                        Due {task.dueDate}
                      </span>
                      {!task.accepted && (
                        <StatusBadge label="Awaiting Acceptance" tone="blue" />
                      )}
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-3 self-end sm:self-center">
                  {needsAcceptance && (
                    <button
                      onClick={() => acceptTaskAssignment(task.id)}
                      className="px-3 py-1.5 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]"
                    >
                      Accept Task
                    </button>
                  )}
                  <div className="flex items-center gap-2">
                    <MemberAvatar member={assignee} size="sm" />
                    <span className="text-xs font-semibold text-[#4B5A51]">
                      {assignee?.name}
                    </span>
                  </div>
                  {can('create_task') && (
                    <button
                      onClick={() => setTaskToDeleteId(task.id)}
                      className="p-1.5 rounded-lg text-[#8D9991] hover:text-[#B2432F] hover:bg-[#FCEBE7]"
                      aria-label="Delete task"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>

      <QuickTaskModal open={modalOpen} onClose={() => setModalOpen(false)} />
      <TaskDeleteConfirmation
        open={Boolean(taskToDelete)}
        taskTitle={taskToDelete?.title}
        loading={deletingTask}
        onCancel={() => setTaskToDeleteId(null)}
        onConfirm={async () => {
          if (!taskToDelete) return;
          setDeletingTask(true);
          try {
            const deleted = await deleteTask(taskToDelete.id);
            if (deleted) setTaskToDeleteId(null);
          } finally { setDeletingTask(false); }
        }}
      />
    </div>
  );
};
