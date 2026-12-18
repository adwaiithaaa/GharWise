import React, { useState } from 'react';
import { Check, PartyPopper, Plus, Sparkles, Users } from 'lucide-react';
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';
import { useGharWise } from '../../context/GharWiseContext';
import { getTodayISO } from '../../data/demoData';
import { addDaysISO } from '../../services/coordinatorEngine';
import { FestivePlan } from '../../types';
import { MemberAvatar } from '../common/Illustrations';
import { StatusBadge } from '../common/StatusBadge';

const OCCASIONS: Array<FestivePlan['occasion']> = [
  'Diwali',
  'Lohri',
  'Christmas',
  'Eid',
  'Birthday',
  'Anniversary',
  'Family Gathering',
  'Custom',
];

export const FestivePlannerPage: React.FC = () => {
  const {
    festivePlans,
    members,
    createFestivePlan,
    toggleFestiveChecklistItem,
    assignFestiveChecklistItem,
  } = useGharWise();

  const [title, setTitle] = useState('Diwali Celebration');
  const [occasion, setOccasion] = useState<FestivePlan['occasion']>('Diwali');
  const [date, setDate] = useState(addDaysISO(getTodayISO(), 7));
  const [guests, setGuests] = useState(15);
  const [budget, setBudget] = useState(15000);

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    createFestivePlan(title, occasion, date, guests, budget);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold text-[#1E2B24]">Events &amp; Festive Planner</h1>
          <p className="text-xs sm:text-sm text-[#5E6E64]">
            Plan Diwali, Lohri, Eid, Christmas, Birthdays &amp; family gatherings with schedule-aware checklists.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Generator Form */}
        <form
          onSubmit={handleCreate}
          className="lg:col-span-4 rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-4"
        >
          <div className="flex items-center gap-2">
            <Sparkles className="h-5 w-5 text-[#236B45]" />
            <h3 className="text-base font-bold text-[#1E2B24]">Generate Celebration Plan</h3>
          </div>

          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Occasion</label>
            <select
              value={occasion}
              onChange={(e) => {
                const val = e.target.value as FestivePlan['occasion'];
                setOccasion(val);
                setTitle(`${val} Gathering`);
              }}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] text-sm"
            >
              {OCCASIONS.map((o) => (
                <option key={o} value={o}>
                  {o}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Event Title</label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] text-sm"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-[#415047] mb-1">Date</label>
              <input
                type="date"
                value={date}
                onChange={(e) => setDate(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-[#415047] mb-1">
                Expected Guests
              </label>
              <input
                type="number"
                min={1}
                value={guests}
                onChange={(e) => setGuests(Number(e.target.value) || 1)}
                className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] text-sm"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-[#415047] mb-1">Budget (₹)</label>
            <input
              type="number"
              min={500}
              step={500}
              value={budget}
              onChange={(e) => setBudget(Number(e.target.value) || 0)}
              className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] text-sm"
            />
          </div>

          <button
            type="submit"
            className="w-full inline-flex items-center justify-center gap-1.5 py-2.5 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]"
          >
            <Plus className="h-4 w-4" />
            Generate Checklist &amp; Calendar Event
          </button>
        </form>

        {/* Active Festive Plans */}
        <div className="lg:col-span-8 space-y-6">
          {festivePlans.map((plan) => {
            const done = plan.checklist.filter((c) => c.completed).length;
            const total = plan.checklist.length;
            const pct = total ? Math.round((done / total) * 100) : 0;
            const pieData = [
              { name: 'Completed', value: done },
              { name: 'Remaining', value: Math.max(0, total - done) },
            ];

            return (
              <div
                key={plan.id}
                className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-4"
              >
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-[#EFE9D8]">
                  <div className="flex items-start gap-3">
                    <div className="h-11 w-11 rounded-2xl bg-[#FCF3D2] text-[#8F6408] flex items-center justify-center shrink-0">
                      <PartyPopper className="h-5 w-5" />
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <h3 className="text-lg font-extrabold text-[#1E2B24]">{plan.title}</h3>
                        <StatusBadge label={plan.occasion} tone="amber" />
                      </div>
                      <p className="text-xs text-[#6A7970] mt-0.5 flex items-center gap-3">
                        <span>Date: {plan.date}</span>
                        <span className="inline-flex items-center gap-1">
                          <Users className="h-3.5 w-3.5" /> {plan.guests} guests
                        </span>
                        <span>Budget: ₹{plan.budget.toLocaleString('en-IN')}</span>
                      </p>
                    </div>
                  </div>

                  {/* Mini Progress Chart */}
                  <div className="flex items-center gap-3">
                    <div className="h-14 w-14">
                      <ResponsiveContainer width="100%" height="100%">
                        <PieChart>
                          <Pie
                            data={pieData}
                            dataKey="value"
                            innerRadius={16}
                            outerRadius={24}
                            stroke="none"
                          >
                            <Cell fill="#236B45" />
                            <Cell fill="#EFE9D8" />
                          </Pie>
                          <Tooltip />
                        </PieChart>
                      </ResponsiveContainer>
                    </div>
                    <div>
                      <p className="text-sm font-extrabold text-[#236B45]">{pct}% Ready</p>
                      <p className="text-[11px] text-[#6A7970]">
                        {done} of {total} tasks
                      </p>
                    </div>
                  </div>
                </div>

                <div className="space-y-2.5">
                  {plan.checklist.map((item) => {
                    const assignee = members.find((m) => m.id === item.assigneeId);
                    return (
                      <div
                        key={item.id}
                        className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-3 rounded-2xl bg-[#FAF7EF] border border-[#E6DEC8]"
                      >
                        <div className="flex items-center gap-3">
                          <button
                            onClick={() => toggleFestiveChecklistItem(plan.id, item.id)}
                            className={`h-5 w-5 rounded-md border flex items-center justify-center shrink-0 ${
                              item.completed
                                ? 'bg-[#236B45] border-[#236B45] text-white'
                                : 'bg-white border-[#C9C1AE]'
                            }`}
                          >
                            {item.completed && <Check className="h-3.5 w-3.5" />}
                          </button>
                          <div>
                            <p
                              className={`text-xs sm:text-sm font-semibold ${
                                item.completed
                                  ? 'line-through text-[#88948D]'
                                  : 'text-[#1E2B24]'
                              }`}
                            >
                              {item.title}
                            </p>
                            <p className="text-[10px] text-[#6A7970]">Deadline: {item.dueDate}</p>
                          </div>
                        </div>

                        <div className="flex items-center gap-2 self-end sm:self-center">
                          <MemberAvatar member={assignee} size="sm" />
                          <select
                            value={item.assigneeId}
                            onChange={(e) =>
                              assignFestiveChecklistItem(plan.id, item.id, e.target.value)
                            }
                            className="px-2.5 py-1 rounded-xl border border-[#DDD5C2] bg-white text-xs font-semibold text-[#1E2B24]"
                          >
                            {members.map((m) => (
                              <option key={m.id} value={m.id}>
                                {m.name}
                              </option>
                            ))}
                          </select>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
