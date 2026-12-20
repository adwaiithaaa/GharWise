import React from 'react';
import { Bell, CheckCheck, Sparkles, Receipt, Calendar, CheckSquare, X } from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { TaraCompanion } from '../tara/TaraExperience';

export const NotificationDrawer: React.FC<{ open: boolean; onClose: () => void }> = ({
  open,
  onClose,
}) => {
  const { notifications, markAllNotificationsRead, unreadCount } = useGharWise();

  if (!open) return null;

  const iconForType = (type: string) => {
    if (type === 'ai' || type === 'coordination') return <Sparkles className="h-4 w-4 text-[#236B45]" />;
    if (type === 'bill') return <Receipt className="h-4 w-4 text-[#D97B48]" />;
    if (type === 'task') return <CheckSquare className="h-4 w-4 text-[#4A8BB8]" />;
    return <Calendar className="h-4 w-4 text-[#7C6BA8]" />;
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="fixed inset-0 bg-[#1C2A22]/30 backdrop-blur-[1px]" onClick={onClose} />
      <div className="relative z-10 w-full max-w-md bg-[#FDFCF9] h-full shadow-2xl border-l border-[#E5DEC9] flex flex-col">
        <div className="px-6 py-4 border-b border-[#EFE9D8] bg-[#FAF7EF] flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <Bell className="h-5 w-5 text-[#236B45]" />
            <div>
              <h3 className="text-base font-bold text-[#1E2B24]">Notification Centre</h3>
              <p className="text-xs text-[#6A7970]">
                EventBridge schedules & SNS delivery status ({unreadCount} unread)
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {unreadCount > 0 && (
              <button
                onClick={markAllNotificationsRead}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold text-[#236B45] hover:bg-[#E6F2EA]"
              >
                <CheckCheck className="h-3.5 w-3.5" />
                Mark read
              </button>
            )}
            <button
              onClick={onClose}
              className="p-1.5 rounded-lg text-[#5E6E64] hover:bg-[#EAE3D2]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          {notifications.length === 0 ? (
            <div className="text-center py-12 text-sm text-[#6A7970]">
              <TaraCompanion message="All caught up! There are no household notifications right now." prompt="Help me review household plans" actionLabel="Review plans" />
            </div>
          ) : (
            notifications.map((n) => (
              <div
                key={n.id}
                className={`p-4 rounded-2xl border transition-colors ${
                  n.read
                    ? 'bg-white border-[#EFE9D8]'
                    : 'bg-[#F2F7F3] border-[#CCE4D4]'
                }`}
              >
                <div className="flex items-start gap-3">
                  <div className="mt-0.5 p-2 rounded-xl bg-white border border-[#EAE3D2]">
                    {iconForType(n.type)}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-sm font-bold text-[#1E2B24]">{n.title}</p>
                      {!n.read && <span className="h-2 w-2 rounded-full bg-[#236B45] shrink-0" />}
                    </div>
                    <p className="text-xs text-[#4B5A51] mt-1 leading-relaxed">{n.message}</p>
                    <div className="mt-2 flex items-center justify-between text-[11px] text-[#78877D]">
                      <span>{n.channel}</span>
                      <span>{n.createdAt}</span>
                    </div>
                  </div>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
