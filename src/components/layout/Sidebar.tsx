import React from 'react';
import {
  Home,
  Calendar,
  Sparkles,
  Inbox,
  CheckSquare,
  ShoppingCart,
  FileText,
  Users,
  Settings,
  X,
} from 'lucide-react';
import { NavSection } from '../../types';
import { useGharWise } from '../../context/GharWiseContext';
import { GharWiseLogo, SidebarHomeIllustration } from '../common/Illustrations';

const NAV_ITEMS: Array<{
  id: NavSection;
  label: string;
  icon: React.FC<{ className?: string }>;
  badgeKey?: 'tasks' | 'suggestions' | 'review';
  featured?: boolean;
}> = [
  { id: 'home', label: 'Home', icon: Home },
  { id: 'assistant', label: 'AI Coordinator', icon: Sparkles, badgeKey: 'suggestions', featured: true },
  { id: 'calendar', label: 'Calendar', icon: Calendar },
  { id: 'inbox', label: 'Inbox', icon: Inbox, badgeKey: 'review' },
  { id: 'tasks', label: 'Tasks', icon: CheckSquare, badgeKey: 'tasks' },
  { id: 'groceries', label: 'Groceries', icon: ShoppingCart },
  { id: 'bills', label: 'Bills & Documents', icon: FileText },
  { id: 'family', label: 'Family', icon: Users },
  { id: 'settings', label: 'Settings', icon: Settings },
];

interface SidebarProps {
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({ mobileOpen, onCloseMobile }) => {
  const { activeNav, setActiveNav, tasks, suggestions, reviewQueue } = useGharWise();

  const pendingTasksCount = tasks.filter((t) => t.status === 'Pending').length;
  const pendingSugCount = suggestions.filter((s) => s.status === 'pending').length;
  const pendingReviewCount = reviewQueue.filter((r) => r.status === 'pending').length;

  const getBadge = (key?: 'tasks' | 'suggestions' | 'review') => {
    if (key === 'tasks' && pendingTasksCount > 0) return pendingTasksCount;
    if (key === 'suggestions' && pendingSugCount > 0) return pendingSugCount;
    if (key === 'review' && pendingReviewCount > 0) return pendingReviewCount;
    return null;
  };

  const navContent = (
    <div className="flex h-full flex-col justify-between bg-[#FDFCF8] border-r border-[#EAE3D2] px-3.5 py-5">
      <div>
        <div className="flex items-center justify-between px-2 mb-6">
          <GharWiseLogo />
          <button
            onClick={onCloseMobile}
            className="lg:hidden p-1.5 rounded-lg text-[#5E6E64] hover:bg-[#EFE9D8]"
            aria-label="Close navigation"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="space-y-1" aria-label="Primary Navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeNav === item.id;
            const badge = getBadge(item.badgeKey);

            return (
              <button
                key={item.id}
                onClick={() => {
                  setActiveNav(item.id);
                  onCloseMobile();
                }}
                className={`w-full flex items-center justify-between px-3 py-2.5 rounded-xl text-sm font-medium transition-all ${
                  active
                    ? 'bg-[#E5F2E9] text-[#1D5C3B] font-semibold shadow-sm border border-[#CCE4D4]'
                    : item.featured
                    ? 'bg-[#F2F8F4] text-[#1D5C3B] font-semibold border border-[#D8EBDF] hover:bg-[#E5F2E9]'
                    : 'text-[#4B5A51] hover:bg-[#F4EFE3] hover:text-[#1E2B24]'
                }`}
              >
                <span className="flex items-center gap-3">
                  <Icon
                    className={`h-[18px] w-[18px] ${
                      active ? 'text-[#236B45]' : 'text-[#6A7970]'
                    }`}
                  />
                  <span>{item.label}</span>
                </span>
                {badge !== null && (
                  <span
                    className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${
                      active
                        ? 'bg-[#236B45] text-white'
                        : 'bg-[#EFE9D8] text-[#4B5A51]'
                    }`}
                  >
                    {badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>
      </div>

      <div className="mt-6 rounded-2xl bg-[#F6F2E7] border border-[#E8E0CC] p-3.5">
        <SidebarHomeIllustration />
        <p className="mt-2 text-xs font-semibold text-[#1E2B24]">
          A more organised, happier home.
        </p>
        <p className="mt-0.5 text-[11px] text-[#617066] leading-relaxed">
          AI suggestions always wait for family confirmation before updating schedules.
        </p>
      </div>
    </div>
  );

  return (
    <>
      <aside className="hidden lg:block w-64 shrink-0 h-screen sticky top-0">
        {navContent}
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-[#1C2A22]/40 backdrop-blur-[1px]"
            onClick={onCloseMobile}
          />
          <aside className="relative z-10 w-68 max-w-[82vw] h-full shadow-2xl">
            {navContent}
          </aside>
        </div>
      )}
    </>
  );
};
