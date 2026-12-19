import React, { useMemo, useState } from 'react';
import {
  Check,
  Edit3,
  Loader2,
  Mic,
  Plus,
  RefreshCw,
  ShoppingCart,
  Trash2,
  X,
} from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { GroceryCategory, GroceryItem, GroceryPriority } from '../../types';
import { MemberAvatar } from '../common/Illustrations';
import { StatusBadge } from '../common/StatusBadge';

const CATEGORIES: GroceryCategory[] = [
  'Produce',
  'Dairy',
  'Pantry',
  'Festive',
  'Bakery',
  'Household',
  'Beverages',
  'Other',
];

const PRIORITIES: GroceryPriority[] = ['High', 'Medium', 'Low'];

const UNITS = ['', 'kg', 'g', 'L', 'ml', 'packs', 'boxes', 'pieces', 'dozen', 'loaf'];

function formatQuantityDisplay(item: GroceryItem): string {
  return item.unit ? `${item.quantity} ${item.unit}` : item.quantity;
}

export const GroceriesPage: React.FC = () => {
  const {
    groceries,
    members,
    workspaceLoading,
    addGroceryItem,
    updateGroceryItem,
    toggleGroceryPurchased,
    deleteGroceryItem,
  } = useGharWise();

  const [quickInput, setQuickInput] = useState('');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [quantity, setQuantity] = useState('1');
  const [unit, setUnit] = useState('');
  const [category, setCategory] = useState<GroceryCategory>('Produce');
  const [priority, setPriority] = useState<GroceryPriority>('Medium');
  const [assignedToId, setAssignedToId] = useState<string>('');
  const [notes, setNotes] = useState('');
  const [recurring, setRecurring] = useState(false);

  // Filters
  const [activeCat, setActiveCat] = useState<string>('All');
  const [statusFilter, setStatusFilter] = useState<'all' | 'pending' | 'purchased'>('all');
  const [memberFilter, setMemberFilter] = useState<string>('all');

  // Async action & error states
  const [submitting, setSubmitting] = useState(false);
  const [quickSubmitting, setQuickSubmitting] = useState(false);
  const [busyItemId, setBusyItemId] = useState<string | null>(null);
  const [formError, setFormError] = useState('');

  const resetForm = () => {
    setEditingId(null);
    setName('');
    setQuantity('1');
    setUnit('');
    setCategory('Produce');
    setPriority('Medium');
    setAssignedToId('');
    setNotes('');
    setRecurring(false);
    setFormError('');
  };

  const startEdit = (item: GroceryItem) => {
    setEditingId(item.id);
    setName(item.name);
    setQuantity(item.quantity || '1');
    setUnit(item.unit || '');
    setCategory(item.category);
    setPriority(item.priority || 'Medium');
    setAssignedToId(item.assignedToId || '');
    setNotes(item.notes || '');
    setRecurring(Boolean(item.recurring));
    setFormError('');
  };

  const handleQuickTextAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!quickInput.trim()) return;
    const parts = quickInput
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);

    setQuickSubmitting(true);
    setFormError('');
    try {
      for (const raw of parts) {
        const qtyMatch = raw.match(
          /^(\d+(?:\.\d+)?)\s*(kg|g|l|litres?|ml|packs?|boxes?|pieces?|dozen|loaf)?\s+(.*)$/i
        );
        const itemName = qtyMatch ? qtyMatch[3].trim() : raw;
        const itemQty = qtyMatch ? qtyMatch[1] : '1';
        const itemUnit = qtyMatch && qtyMatch[2] ? qtyMatch[2] : '';
        const res = await addGroceryItem({
          name: itemName,
          quantity: itemQty,
          unit: itemUnit,
          category: 'Pantry',
          priority: 'Medium',
          assignedToId: null,
          purchased: false,
          recurring: false,
        });
        if (!res.ok && res.error) {
          setFormError(res.error);
          return;
        }
      }
      setQuickInput('');
    } finally {
      setQuickSubmitting(false);
    }
  };

  const handleStructuredSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setFormError('Item name is required.');
      return;
    }

    setSubmitting(true);
    setFormError('');
    try {
      if (editingId) {
        const res = await updateGroceryItem(editingId, {
          name: name.trim(),
          quantity: quantity.trim() || '1',
          unit: unit.trim(),
          category,
          priority,
          assignedToId: assignedToId || null,
          notes: notes.trim(),
          recurring,
        });
        if (!res.ok) {
          setFormError(res.error || 'Failed to update grocery item.');
          return;
        }
        resetForm();
      } else {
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
          setFormError(res.error || 'Failed to add grocery item.');
          return;
        }
        resetForm();
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleTogglePurchased = async (itemId: string) => {
    setBusyItemId(itemId);
    setFormError('');
    try {
      await toggleGroceryPurchased(itemId);
    } finally {
      setBusyItemId(null);
    }
  };

  const handleDelete = async (itemId: string) => {
    setBusyItemId(itemId);
    setFormError('');
    try {
      const res = await deleteGroceryItem(itemId);
      if (!res.ok && res.error) {
        setFormError(res.error);
      } else if (editingId === itemId) {
        resetForm();
      }
    } finally {
      setBusyItemId(null);
    }
  };

  const filtered = useMemo(() => {
    return groceries.filter((g) => {
      if (activeCat !== 'All' && g.category !== activeCat) return false;
      if (statusFilter === 'pending' && g.purchased) return false;
      if (statusFilter === 'purchased' && !g.purchased) return false;
      if (memberFilter === 'unassigned' && g.assignedToId) return false;
      if (
        memberFilter !== 'all' &&
        memberFilter !== 'unassigned' &&
        g.assignedToId !== memberFilter
      ) {
        return false;
      }
      return true;
    });
  }, [groceries, activeCat, statusFilter, memberFilter]);

  const pending = filtered.filter((g) => !g.purchased);
  const purchased = filtered.filter((g) => g.purchased);

  const priorityTone = (p?: GroceryPriority) =>
    p === 'High' ? 'rose' : p === 'Low' ? 'neutral' : 'amber';

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold text-[#1E2B24]">Shared Grocery List</h1>
          <p className="text-xs sm:text-sm text-[#5E6E64]">
            Shared household list with quantities, units, priorities, member assignment &amp;
            duplicate protection.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {workspaceLoading && (
            <span className="inline-flex items-center gap-1 text-xs font-semibold text-[#236B45]">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              Syncing...
            </span>
          )}
          <StatusBadge label={`${pending.length} to buy • ${purchased.length} bought`} tone="green" />
        </div>
      </div>

      {formError && (
        <div className="rounded-2xl bg-[#FCEBE7] border border-[#F4CBC3] px-4 py-3 text-xs font-semibold text-[#B2432F]">
          {formError}
        </div>
      )}

      {/* Voice / Multi-item Text Input */}
      <form
        onSubmit={handleQuickTextAdd}
        className="rounded-2xl bg-[#E7F2EA] border border-[#C6DFCD] p-4 flex flex-col sm:flex-row gap-2.5"
      >
        <div className="flex-1 flex items-center gap-2 bg-white rounded-xl px-3.5 py-2 border border-[#C6DFCD]">
          <Mic className="h-4 w-4 text-[#236B45] shrink-0" />
          <input
            type="text"
            value={quickInput}
            onChange={(e) => setQuickInput(e.target.value)}
            placeholder='Quick voice/text add (comma separated): e.g. "2 L A2 Cow Milk, 1 kg Mangoes, Besan"'
            className="w-full text-sm bg-transparent focus:outline-none text-[#1E2B24]"
          />
        </div>
        <button
          type="submit"
          disabled={quickSubmitting}
          className="px-4 py-2.5 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537] disabled:opacity-50 shrink-0"
        >
          {quickSubmitting ? 'Adding...' : 'Parse & Add Items'}
        </button>
      </form>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Structured Create / Edit Form */}
        <form
          onSubmit={handleStructuredSubmit}
          className="lg:col-span-4 rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-3.5"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-base font-bold text-[#1E2B24]">
              {editingId ? 'Edit Grocery Item' : 'Add Grocery Item'}
            </h3>
            {editingId && (
              <button
                type="button"
                onClick={resetForm}
                className="inline-flex items-center gap-1 text-xs font-semibold text-[#5E6E64] hover:text-[#1E2B24]"
              >
                <X className="h-3.5 w-3.5" />
                Cancel
              </button>
            )}
          </div>

          <div>
            <label htmlFor="grc-name" className="block text-xs font-semibold text-[#415047] mb-1">
              Item Name
            </label>
            <input
              id="grc-name"
              type="text"
              required
              placeholder="e.g. Organic Paneer"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] text-sm"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="grc-qty" className="block text-xs font-semibold text-[#415047] mb-1">
                Quantity
              </label>
              <input
                id="grc-qty"
                type="text"
                value={quantity}
                onChange={(e) => setQuantity(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] text-sm"
              />
            </div>
            <div>
              <label htmlFor="grc-unit" className="block text-xs font-semibold text-[#415047] mb-1">
                Unit
              </label>
              <select
                id="grc-unit"
                value={UNITS.includes(unit) ? unit : 'custom'}
                onChange={(e) => setUnit(e.target.value === 'custom' ? unit : e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] text-sm bg-white"
              >
                <option value="">None / in qty</option>
                {UNITS.filter(Boolean).map((u) => (
                  <option key={u} value={u}>
                    {u}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="grc-cat" className="block text-xs font-semibold text-[#415047] mb-1">
                Category
              </label>
              <select
                id="grc-cat"
                value={category}
                onChange={(e) => setCategory(e.target.value as GroceryCategory)}
                className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] text-sm bg-white"
              >
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label
                htmlFor="grc-priority"
                className="block text-xs font-semibold text-[#415047] mb-1"
              >
                Priority
              </label>
              <select
                id="grc-priority"
                value={priority}
                onChange={(e) => setPriority(e.target.value as GroceryPriority)}
                className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] text-sm bg-white"
              >
                {PRIORITIES.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label htmlFor="grc-assign" className="block text-xs font-semibold text-[#415047] mb-1">
              Assign to Member
            </label>
            <select
              id="grc-assign"
              value={assignedToId}
              onChange={(e) => setAssignedToId(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] text-sm bg-white"
            >
              <option value="">Unassigned (Anyone in household)</option>
              {members.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.displayName || m.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="grc-notes" className="block text-xs font-semibold text-[#415047] mb-1">
              Notes (Optional)
            </label>
            <input
              id="grc-notes"
              type="text"
              placeholder="Brand or preference"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] text-sm"
            />
          </div>

          <label className="flex items-center gap-2 text-xs font-medium text-[#415047]">
            <input
              type="checkbox"
              checked={recurring}
              onChange={(e) => setRecurring(e.target.checked)}
              className="rounded border-[#C6BEB0] text-[#236B45]"
            />
            Recurring weekly purchase
          </label>

          <button
            type="submit"
            disabled={submitting}
            className="w-full inline-flex items-center justify-center gap-1.5 py-2.5 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537] disabled:opacity-50"
          >
            <Plus className="h-4 w-4" />
            {submitting
              ? 'Saving...'
              : editingId
              ? 'Update Grocery Item'
              : 'Add Item (Duplicate-Safe)'}
          </button>
        </form>

        {/* Shopping List & Filters */}
        <div className="lg:col-span-8 space-y-4">
          {/* Category Chips */}
          <div className="flex flex-wrap gap-1.5">
            {['All', ...CATEGORIES].map((cat) => (
              <button
                key={cat}
                type="button"
                onClick={() => setActiveCat(cat)}
                className={`px-3 py-1.5 rounded-full text-xs font-bold border transition-colors ${
                  activeCat === cat
                    ? 'bg-[#236B45] text-white border-[#236B45]'
                    : 'bg-white text-[#4B5A51] border-[#E5DEC9]'
                }`}
              >
                {cat}
              </button>
            ))}
          </div>

          {/* Status & Assigned Member Filters */}
          <div className="rounded-2xl bg-white border border-[#EAE3D2] p-3 flex flex-wrap items-center justify-between gap-3">
            <div className="inline-flex rounded-xl bg-[#F3EDE0] p-1">
              {(
                [
                  { id: 'all', label: 'All Status' },
                  { id: 'pending', label: 'To Buy' },
                  { id: 'purchased', label: 'Purchased' },
                ] as const
              ).map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setStatusFilter(s.id)}
                  className={`px-3 py-1 rounded-lg text-xs font-bold transition-colors ${
                    statusFilter === s.id
                      ? 'bg-white text-[#236B45] shadow-sm'
                      : 'text-[#5E6E64]'
                  }`}
                >
                  {s.label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2">
              <label htmlFor="grc-filter-member" className="text-xs font-semibold text-[#5E6E64]">
                Assigned:
              </label>
              <select
                id="grc-filter-member"
                value={memberFilter}
                onChange={(e) => setMemberFilter(e.target.value)}
                className="px-3 py-1.5 rounded-xl border border-[#DDD5C2] bg-[#FAF7EF] text-xs font-semibold text-[#1E2B24]"
              >
                <option value="all">All Members</option>
                <option value="unassigned">Unassigned</option>
                {members.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.displayName || m.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-3">
            {filtered.length === 0 ? (
              <div className="text-center py-10 text-sm text-[#6A7970]">
                <ShoppingCart className="h-8 w-8 mx-auto mb-2 text-[#85C09D]" />
                No grocery items match the selected filters.
              </div>
            ) : (
              [...pending, ...purchased].map((item) => {
                const adder = members.find(
                  (m) => m.id === (item.createdById || item.addedById)
                );
                const assignee = members.find((m) => m.id === item.assignedToId);
                const isBusy = busyItemId === item.id;
                return (
                  <div
                    key={item.id}
                    className={`flex items-center justify-between gap-3 p-3.5 rounded-2xl border transition-colors ${
                      item.purchased
                        ? 'bg-[#FAF7EF]/50 border-[#EFE9D8] opacity-70'
                        : 'bg-[#FAF7EF] border-[#E6DEC8]'
                    }`}
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleTogglePurchased(item.id)}
                        aria-label={`Mark ${item.name} as ${
                          item.purchased ? 'unpurchased' : 'purchased'
                        }`}
                        className={`h-5 w-5 rounded-md border flex items-center justify-center shrink-0 ${
                          item.purchased
                            ? 'bg-[#236B45] border-[#236B45] text-white'
                            : 'bg-white border-[#C9C1AE] hover:border-[#236B45]'
                        }`}
                      >
                        {isBusy ? (
                          <Loader2 className="h-3 w-3 animate-spin" />
                        ) : (
                          item.purchased && <Check className="h-3.5 w-3.5" />
                        )}
                      </button>

                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span
                            className={`text-sm font-bold ${
                              item.purchased ? 'line-through text-[#78877D]' : 'text-[#1E2B24]'
                            }`}
                          >
                            {item.name}
                          </span>
                          <span className="text-xs font-semibold text-[#236B45]">
                            ({formatQuantityDisplay(item)})
                          </span>
                          <StatusBadge
                            label={item.priority || 'Medium'}
                            tone={priorityTone(item.priority)}
                          />
                          {item.purchased && <StatusBadge label="Purchased" tone="green" />}
                          {item.recurring && (
                            <span title="Recurring staple" className="text-[#236B45]">
                              <RefreshCw className="h-3 w-3" />
                            </span>
                          )}
                        </div>
                        <p className="text-[11px] text-[#6A7970] mt-0.5">
                          {item.category}
                          {item.notes ? ` • ${item.notes}` : ''} • Added by{' '}
                          {adder?.name || 'Member'}
                          {assignee ? ` • Assigned to ${assignee.name}` : ''}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      {assignee && <MemberAvatar member={assignee} size="sm" />}
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => startEdit(item)}
                        className="p-1.5 rounded-lg text-[#5E6E64] hover:text-[#236B45] hover:bg-[#E6F2EA]"
                        aria-label={`Edit ${item.name}`}
                      >
                        <Edit3 className="h-4 w-4" />
                      </button>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleDelete(item.id)}
                        className="p-1.5 rounded-lg text-[#8D9991] hover:text-[#B2432F] hover:bg-[#FCEBE7]"
                        aria-label={`Remove ${item.name}`}
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
