import React, { useState } from 'react';
import { GharWiseProvider, useGharWise } from './context/GharWiseContext';
import { AuthOnboarding } from './components/auth/AuthOnboarding';
import { Sidebar } from './components/layout/Sidebar';
import { TopBar } from './components/layout/TopBar';
import { NotificationDrawer } from './components/layout/NotificationDrawer';
import { DashboardPage } from './components/dashboard/DashboardPage';
import { CalendarPage } from './components/calendar/CalendarPage';
import { AIAssistantPage } from './components/assistant/AIAssistantPage';
import { InboxPage } from './components/inbox/InboxPage';
import { TasksPage } from './components/tasks/TasksPage';
import { GroceriesPage } from './components/groceries/GroceriesPage';
import { BillsDocumentsPage } from './components/bills/BillsDocumentsPage';
import { FestivePlannerPage } from './components/events/FestivePlannerPage';
import { FamilyPage } from './components/family/FamilyPage';
import { SettingsPage } from './components/settings/SettingsPage';
import { ToastContainer } from './components/common/Toast';
import { Modal } from './components/common/Modal';
import { HouseholdRole } from './types';

const CreateOrJoinHouseholdModal: React.FC<{ open: boolean; onClose: () => void }> = ({
  open,
  onClose,
}) => {
  const { createHousehold, joinHouseholdByCode } = useGharWise();
  const [mode, setMode] = useState<'create' | 'join'>('create');
  const [hhName, setHhName] = useState('');
  const [founderName, setFounderName] = useState('');
  const [code, setCode] = useState('');
  const [joinName, setJoinName] = useState('');
  const [role, setRole] = useState<HouseholdRole>('Member');
  const [error, setError] = useState('');

  const submitCreate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!hhName.trim() || !founderName.trim()) {
      setError('Both household name and your name are required.');
      return;
    }
    createHousehold(hhName, founderName, '');
    setHhName('');
    setFounderName('');
    onClose();
  };

  const submitJoin = (e: React.FormEvent) => {
    e.preventDefault();
    const res = joinHouseholdByCode(code, joinName, '', role);
    if (!res.ok) {
      setError(res.error || 'Invalid invite code.');
      return;
    }
    setCode('');
    setJoinName('');
    onClose();
  };

  return (
    <Modal open={open} onClose={onClose} title="Create or Join Household">
      <div className="space-y-4">
        <div className="grid grid-cols-2 gap-2 p-1 rounded-xl bg-[#F3EDE0]">
          <button
            onClick={() => {
              setMode('create');
              setError('');
            }}
            className={`py-1.5 rounded-lg text-xs font-bold ${
              mode === 'create' ? 'bg-white text-[#236B45] shadow-sm' : 'text-[#5E6E64]'
            }`}
          >
            Create Household
          </button>
          <button
            onClick={() => {
              setMode('join');
              setError('');
            }}
            className={`py-1.5 rounded-lg text-xs font-bold ${
              mode === 'join' ? 'bg-white text-[#236B45] shadow-sm' : 'text-[#5E6E64]'
            }`}
          >
            Join with Code
          </button>
        </div>

        {error && <p className="text-xs font-semibold text-[#B2432F]">{error}</p>}

        {mode === 'create' ? (
          <form onSubmit={submitCreate} className="space-y-3">
            <input
              type="text"
              placeholder="Household Name (e.g. Kapoor Home)"
              value={hhName}
              onChange={(e) => setHhName(e.target.value)}
              className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] text-sm"
            />
            <input
              type="text"
              placeholder="Your Name"
              value={founderName}
              onChange={(e) => setFounderName(e.target.value)}
              className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] text-sm"
            />
            <button
              type="submit"
              className="w-full py-2.5 rounded-xl bg-[#236B45] text-white text-xs font-bold"
            >
              Create Workspace
            </button>
          </form>
        ) : (
          <form onSubmit={submitJoin} className="space-y-3">
            <input
              type="text"
              placeholder="Invite Code (e.g. PATEL-8842)"
              value={code}
              onChange={(e) => setCode(e.target.value)}
              className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] text-sm font-mono uppercase"
            />
            <input
              type="text"
              placeholder="Your Name"
              value={joinName}
              onChange={(e) => setJoinName(e.target.value)}
              className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] text-sm"
            />
            <select
              value={role}
              onChange={(e) => setRole(e.target.value as HouseholdRole)}
              className="w-full px-3 py-2 rounded-xl border border-[#DDD5C2] text-sm"
            >
              <option value="Parent">Parent</option>
              <option value="Member">Member</option>
              <option value="Child">Child</option>
            </select>
            <button
              type="submit"
              className="w-full py-2.5 rounded-xl bg-[#236B45] text-white text-xs font-bold"
            >
              Join Household
            </button>
          </form>
        )}
      </div>
    </Modal>
  );
};

const GharWiseShell: React.FC = () => {
  const { isAuthenticated, activeNav } = useGharWise();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [householdModalOpen, setHouseholdModalOpen] = useState(false);

  if (!isAuthenticated) {
    return (
      <>
        <AuthOnboarding />
        <ToastContainer />
      </>
    );
  }

  const renderPage = () => {
    switch (activeNav) {
      case 'home':
        return <DashboardPage />;
      case 'calendar':
        return <CalendarPage />;
      case 'assistant':
        return <AIAssistantPage />;
      case 'inbox':
        return <InboxPage />;
      case 'tasks':
        return <TasksPage />;
      case 'groceries':
        return <GroceriesPage />;
      case 'bills':
        return <BillsDocumentsPage />;
      case 'events':
        return <FestivePlannerPage />;
      case 'family':
        return <FamilyPage />;
      case 'settings':
        return <SettingsPage />;
      default:
        return <DashboardPage />;
    }
  };

  return (
    <div className="min-h-screen flex bg-[#FAF7EF] text-[#1E2B24]">
      <Sidebar
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />
      <div className="flex-1 flex flex-col min-w-0">
        <TopBar
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
          onOpenNotifications={() => setNotificationsOpen(true)}
          onOpenCreateHousehold={() => setHouseholdModalOpen(true)}
        />
        <main className="flex-1 px-4 sm:px-6 lg:px-8 py-6 max-w-[1440px] w-full mx-auto">
          {renderPage()}
        </main>
      </div>

      <NotificationDrawer
        open={notificationsOpen}
        onClose={() => setNotificationsOpen(false)}
      />
      <CreateOrJoinHouseholdModal
        open={householdModalOpen}
        onClose={() => setHouseholdModalOpen(false)}
      />
      <ToastContainer />
    </div>
  );
};

export default function App() {
  return (
    <GharWiseProvider>
      <GharWiseShell />
    </GharWiseProvider>
  );
}
