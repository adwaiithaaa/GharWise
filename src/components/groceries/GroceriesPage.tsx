import React, { useMemo, useState } from 'react';
import {
  Check,
  Mic,
  Plus,
  RefreshCw,
  ShoppingCart,
  Trash2,
} from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { GroceryItem } from '../../types';
import { StatusBadge } from '../common/StatusBadge';

const CATEGORIES: Array<GroceryItem['category']> = [
  'Produce',
  'Dairy',
  'Pantry',
  'Festive',
  'Bakery',
  'Household',
];

export const GroceriesPage: React.FC = () => {
  const { groceries, members, addGroceryItem, toggleGroceryPurchased, deleteGroceryItem } =
    useGharWise();

  const [quickInput, setQuickInput] = useState('');
  const [name, setName] = useState('');
  const [quantity, setQuantity] = useState('1');
  const [category, setCategory] = useState<GroceryItem['category']>('Produce');
  const [notes, setNotes] = useState('');
  const [recurring, setRecurring] = useState(false);
  const [activeCat, setActiveCat] = useState<string>('All');

  const handleQuickTextAdd = (e: React.FormEvent) => {
    e.preventDefault();
    if (!quickInput.trim()) return;
    const parts = quickInput
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);

    parts.forEach((raw) => {
      const qtyMatch = raw.match(/^(\d+(?:\.\d+)?\s*(?:kg|g|l|litres?|packs?|boxes?|dozen)?)\s+(.*)$/i);
      const itemName = qtyMatch ? qtyMatch[2] : raw;
      const itemQty = qtyMatch ? qtyMatch[1] : '1';
      addGroceryItem({
        name: itemName,
        quantity: itemQty,
        category: 'Pantry',
        purchased: false,
        recurring: false,
      });
    });
    setQuickInput('');
  };

  const handleStructuredAdd = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    addGroceryItem({
      name: name.trim(),
      quantity: quantity.trim() || '1',
      category,
      notes: notes.trim() || undefined,
      purchased: false,
      recurring,
    });
    setName('');
    setNotes('');
  };

  const filtered = useMemo(
    () =>
      groceries.filter((g) => activeCat === 'All' || g.category === activeCat),
    [groceries, activeCat]
  );

  const pending = filtered.filter((g) => !g.purchased);
  const purchased = filtered.filter((g) => g.purchased);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold text-[#1E2B24]">Shared Grocery List</h1>
          <p className="text-xs sm:text-sm text-[#5E6E64]">
            Real-time family list with categories, recurring staples, voice/text entry &amp; duplicate prevention.
          </p>
        </div>
        <StatusBadge label={`${pending.length} to buy • ${purchased.length} bought`} tone="green" />
      </div>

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
            placeholder='Quick voice/text add (comma separated): e.g. "2L A2 Cow Milk, 1 kg Mangoes, Besan"'
            className="w-full text-sm bg-transparent focus:outline-none text-[#1E2B24]"
          />
        </div>
        <button
          type="submit"
          className="px-4 py-2.5 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537] shrink-0"
        >
          Parse &amp; Add Items
        </button>
      </form>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Structured Add Form */}
        <form
          onSubmit={handleStructuredAdd}
          className="lg:col-span-4 rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-3.5"
        >
          <h3 className="text-base font-bold text-[#1E2B24]">Add Grocery Item</h3>
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Item Name</label>
            <input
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
              <label className="block text-xs font-semibold text-[#415047] mb-1">Quantity</label>
              <input
                type="text"
                value={quantity}
                onChange={(e) => setQuantity(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-[#415047] mb-1">Category</label>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value as GroceryItem['category'])}
                className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] text-sm"
              >
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Notes</label>
            <input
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
            className="w-full inline-flex items-center justify-center gap-1.5 py-2.5 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]"
          >
            <Plus className="h-4 w-4" />
            Add Item (Duplicate-Safe)
          </button>
        </form>

        {/* Shopping List */}
        <div className="lg:col-span-8 space-y-4">
          <div className="flex flex-wrap gap-1.5">
            {['All', ...CATEGORIES].map((cat) => (
              <button
                key={cat}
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

          <div className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-3">
            {filtered.length === 0 ? (
              <div className="text-center py-10 text-sm text-[#6A7970]">
                <ShoppingCart className="h-8 w-8 mx-auto mb-2 text-[#85C09D]" />
                No items in this category.
              </div>
            ) : (
              [...pending, ...purchased].map((item) => {
                const adder = members.find((m) => m.id === item.addedById);
                return (
                  <div
                    key={item.id}
                    className={`flex items-center justify-between gap-3 p-3 rounded-2xl border transition-colors ${
                      item.purchased
                        ? 'bg-[#FAF7EF]/50 border-[#EFE9D8] opacity-70'
                        : 'bg-[#FAF7EF] border-[#E6DEC8]'
                    }`}
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <button
                        onClick={() => toggleGroceryPurchased(item.id)}
                        className={`h-5 w-5 rounded-md border flex items-center justify-center shrink-0 ${
                          item.purchased
                            ? 'bg-[#236B45] border-[#236B45] text-white'
                            : 'bg-white border-[#C9C1AE]'
                        }`}
                      >
                        {item.purchased && <Check className="h-3.5 w-3.5" />}
                      </button>
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span
                            className={`text-sm font-bold ${
                              item.purchased ? 'line-through text-[#78877D]' : 'text-[#1E2B24]'
                            }`}
                          >
                            {item.name}
                          </span>
                          <span className="text-xs font-semibold text-[#236B45]">
                            ({item.quantity})
                          </span>
                          {item.recurring && (
                            <span title="Recurring staple" className="text-[#236B45]">
                              <RefreshCw className="h-3 w-3" />
                            </span>
                          )}
                        </div>
                        <p className="text-[11px] text-[#6A7970]">
                          {item.category}
                          {item.notes ? ` • ${item.notes}` : ''} • Added by {adder?.name || 'Member'}
                        </p>
                      </div>
                    </div>

                    <button
                      onClick={() => deleteGroceryItem(item.id)}
                      className="p-1.5 rounded-lg text-[#8D9991] hover:text-[#B2432F] hover:bg-[#FCEBE7]"
                      aria-label="Remove grocery item"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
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
