import React, { useState } from 'react';
import { AlertTriangle, Plus } from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { getTodayISO } from '../../data/demoData';
import { CalendarEvent, GroceryItem, HouseholdTask } from '../../types';
import { detectConflicts } from '../../services/coordinatorEngine';
import { Modal } from '../common/Modal';

export const QuickEventModal: React.FC<{ open: boolean; onClose: () => void }> = ({
  open,
  onClose,
}) => {
  const { members, currentUser, allHouseholdEvents, allHouseholdSchedules, addEvent } =
    useGharWise();
  const [title, setTitle] = useState('');
  const [memberId, setMemberId] = useState(currentUser?.id || '');
  const [date, setDate] = useState(getTodayISO());
  const [startTime, setStartTime] = useState('17:00');
  const [endTime, setEndTime] = useState('18:00');
  const [category, setCategory] = useState<CalendarEvent['category']>('Family');
  const [location, setLocation] = useState('');
  const [recurrence, setRecurrence] = useState<CalendarEvent['recurrence']>('none');
  const [error, setError] = useState('');

  const liveConflicts = memberId
    ? detectConflicts(
        allHouseholdEvents,
        memberId,
        date,
        startTime,
        endTime,
        15,
        undefined,
        allHouseholdSchedules
      )
    : [];

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) {
      setError('Event title is required.');
      return;
    }
    if (startTime >= endTime) {
      setError('End time must be after start time.');
      return;
    }
    const res = await addEvent({
      title: title.trim(),
      memberId,
      assignedToId: memberId,
      date,
      startTime,
      endTime,
      category,
      location: location.trim() || undefined,
      recurrence,
      reminderMinutes: 30,
      visibility: 'full',
      status: 'Confirmed',
    });
    if (res.error) {
      setError(res.error);
      return;
    }
    setTitle('');
    setLocation('');
    setError('');
    onClose();
  };

  return (
    <Modal open={open} onClose={onClose} title="Add Household Event" subtitle="Checks member schedules & travel buffers automatically">
      <form onSubmit={handleSubmit} className="space-y-4">
        {error && <p className="text-xs font-semibold text-[#B2432F] bg-[#FCEBE7] px-3 py-2 rounded-xl">{error}</p>}
        {liveConflicts.length > 0 && (
          <div className="p-3 rounded-xl bg-[#FCF3D2] border border-[#EFE0A5] flex items-start gap-2 text-xs text-[#7D5706]">
            <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
            <div>
              <p className="font-bold">Conflict Detected</p>
              <p>{liveConflicts[0].reason}</p>
            </div>
          </div>
        )}
        <div>
          <label className="block text-xs font-semibold text-[#415047] mb-1">Event Title</label>
          <input
            type="text"
            placeholder="e.g. Aarav — Cricket Practice"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
          />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Family Member</label>
            <select
              value={memberId}
              onChange={(e) => setMemberId(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            >
              {members.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.displayName}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Category</label>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value as CalendarEvent['category'])}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            >
              <option value="Family">Family</option>
              <option value="Class">Class</option>
              <option value="Work">Work</option>
              <option value="Appointment">Appointment</option>
              <option value="Festival">Festival</option>
              <option value="Errand">Errand</option>
            </select>
          </div>
        </div>
        <div className="grid grid-cols-3 gap-3">
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Date</label>
            <input
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Start</label>
            <input
              type="time"
              value={startTime}
              onChange={(e) => setStartTime(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">End</label>
            <input
              type="time"
              value={endTime}
              onChange={(e) => setEndTime(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            />
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Location</label>
            <input
              type="text"
              placeholder="Optional"
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Recurrence</label>
            <select
              value={recurrence}
              onChange={(e) => setRecurrence(e.target.value as CalendarEvent['recurrence'])}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            >
              <option value="none">One-time</option>
              <option value="daily">Daily</option>
              <option value="weekdays">Weekdays</option>
              <option value="weekly">Weekly</option>
              <option value="monthly">Monthly</option>
            </select>
          </div>
        </div>
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" onClick={onClose} className="px-4 py-2 rounded-xl text-xs font-semibold text-[#5E6E64]">
            Cancel
          </button>
          <button type="submit" className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]">
            <Plus className="h-3.5 w-3.5" />
            Save Event
          </button>
        </div>
      </form>
    </Modal>
  );
};

export const QuickTaskModal: React.FC<{ open: boolean; onClose: () => void }> = ({
  open,
  onClose,
}) => {
  const { members, currentUser, addTask } = useGharWise();
  const [title, setTitle] = useState('');
  const [assignedToId, setAssignedToId] = useState(currentUser?.id || '');
  const [dueDate, setDueDate] = useState(getTodayISO());
  const [priority, setPriority] = useState<HouseholdTask['priority']>('Medium');
  const [category, setCategory] = useState('Household');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    const res = await addTask({
      title: title.trim(),
      assignedToId,
      dueDate,
      priority,
      category,
      status: 'Pending',
      accepted: assignedToId === currentUser?.id,
    });
    if (!res.ok) return;
    setTitle('');
    onClose();
  };

  return (
    <Modal open={open} onClose={onClose} title="Add Household Task">
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="block text-xs font-semibold text-[#415047] mb-1">Task Title</label>
          <input
            type="text"
            required
            placeholder="e.g. Pick up dry cleaning"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
          />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Assign To</label>
            <select
              value={assignedToId}
              onChange={(e) => setAssignedToId(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            >
              {members.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.displayName}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Due Date</label>
            <input
              type="date"
              value={dueDate}
              onChange={(e) => setDueDate(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            />
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Priority</label>
            <select
              value={priority}
              onChange={(e) => setPriority(e.target.value as HouseholdTask['priority'])}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            >
              <option value="High">High</option>
              <option value="Medium">Medium</option>
              <option value="Low">Low</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Category</label>
            <input
              type="text"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            />
          </div>
        </div>
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" onClick={onClose} className="px-4 py-2 rounded-xl text-xs font-semibold text-[#5E6E64]">
            Cancel
          </button>
          <button type="submit" className="px-4 py-2 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]">
            Create Task
          </button>
        </div>
      </form>
    </Modal>
  );
};

export const QuickGroceryModal: React.FC<{ open: boolean; onClose: () => void }> = ({
  open,
  onClose,
}) => {
  const { members, addGroceryItem } = useGharWise();
  const [name, setName] = useState('');
  const [quantity, setQuantity] = useState('1');
  const [unit, setUnit] = useState('');
  const [category, setCategory] = useState<GroceryItem['category']>('Produce');
  const [priority, setPriority] = useState<NonNullable<GroceryItem['priority']>>('Medium');
  const [assignedToId, setAssignedToId] = useState('');
  const [notes, setNotes] = useState('');
  const [recurring, setRecurring] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setSubmitting(true);
    setError('');
    try {
      const res = await addGroceryItem({
        name: name.trim(),
        quantity: quantity.trim() || '1',
        unit: unit.trim(),
        category,
        priority,
        assignedToId: assignedToId || null,
        notes: notes.trim() || undefined,
        purchased: false,
        recurring,
      });
      if (!res.ok) {
        setError(res.error || 'Failed to add grocery item.');
        return;
      }
      setName('');
      setQuantity('1');
      setUnit('');
      setNotes('');
      setAssignedToId('');
      onClose();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} title="Add Grocery Item" subtitle="Duplicate items are automatically merged">
      <form onSubmit={handleSubmit} className="space-y-4">
        {error && (
          <p className="text-xs font-semibold text-[#B2432F] bg-[#FCEBE7] px-3 py-2 rounded-xl">
            {error}
          </p>
        )}
        <div>
          <label className="block text-xs font-semibold text-[#415047] mb-1">Item Name</label>
          <input
            type="text"
            required
            placeholder="e.g. Organic Alphonso Mangoes"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
          />
        </div>
        <div className="grid grid-cols-3 gap-3">
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Quantity</label>
            <input
              type="text"
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Unit</label>
            <input
              type="text"
              placeholder="kg, L, packs"
              value={unit}
              onChange={(e) => setUnit(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Category</label>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value as GroceryItem['category'])}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            >
              <option value="Produce">Produce</option>
              <option value="Dairy">Dairy</option>
              <option value="Pantry">Pantry</option>
              <option value="Festive">Festive</option>
              <option value="Bakery">Bakery</option>
              <option value="Household">Household</option>
              <option value="Beverages">Beverages</option>
              <option value="Other">Other</option>
            </select>
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Priority</label>
            <select
              value={priority}
              onChange={(e) => setPriority(e.target.value as NonNullable<GroceryItem['priority']>)}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            >
              <option value="High">High</option>
              <option value="Medium">Medium</option>
              <option value="Low">Low</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Assign Member</label>
            <select
              value={assignedToId}
              onChange={(e) => setAssignedToId(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
            >
              <option value="">Unassigned</option>
              {members.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.displayName || m.name}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div>
          <label className="block text-xs font-semibold text-[#415047] mb-1">Notes (Optional)</label>
          <input
            type="text"
            placeholder="Brand or preference"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] bg-white text-sm"
          />
        </div>
        <label className="flex items-center gap-2 text-xs font-medium text-[#415047]">
          <input
            type="checkbox"
            checked={recurring}
            onChange={(e) => setRecurring(e.target.checked)}
            className="rounded border-[#C6BEB0] text-[#236B45]"
          />
          Recurring weekly household item
        </label>
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="px-4 py-2 rounded-xl text-xs font-semibold text-[#5E6E64]">
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537] disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" />
            {submitting ? 'Saving...' : 'Add Grocery'}
          </button>
        </div>
      </form>
    </Modal>
  );
};
