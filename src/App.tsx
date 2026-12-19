import React, { useEffect, useState } from 'react';
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { AuthProvider, useAuth } from './context/AuthContext';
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
import { FamilyPage } from './components/family/FamilyPage';
import { SettingsPage } from './components/settings/SettingsPage';
import { ToastContainer } from './components/common/Toast';
import { Modal } from './components/common/Modal';
import { GharWiseLogo } from './components/common/Illustrations';
import { HouseholdRole, NavSection } from './types';

const NAV_TO_PATH: Record<NavSection, string> = {
  home: '/',
  assistant: '/coordinator',
  calendar: '/calendar',
  inbox: '/inbox',
  tasks: '/tasks',
  groceries: '/groceries',
  bills: '/bills',
  family: '/family',
  settings: '/settings',
};

const PATH_TO_NAV: Record<string, NavSection> = {
  '/': 'home',
  '/coordinator': 'assistant',
  '/assistant': 'assistant',
  '/calendar': 'calendar',
  '/inbox': 'inbox',
  '/tasks': 'tasks',
  '/groceries': 'groceries',
  '/bills': 'bills',
  '/family': 'family',
  '/settings': 'settings',
};

const AuthLoadingScreen: React.FC = () => (
  <div className="min-h-screen bg-[#FAF7EF] flex flex-col items-center justify-center p-6 text-center gap-4">
    <GharWiseLogo />
    <div className="flex items-center gap-2.5 text-sm font-semibold text-[#236B45]">
      <Loader2 className="h-5 w-5 animate-spin" />
      <span>Restoring your secure GharWise session...</span>
    </div>
  </div>
);

const ProtectedRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { authStatus } = useAuth();
  const location = useLocation();

  if (authStatus === 'loading') {
    return <AuthLoadingScreen />;
  }

  if (authStatus !== 'authenticated') {
    return <Navigate to="/signin" replace state={{ from: location }} />;
  }

  return <>{children}</>;
};

const PublicSignInRoute: React.FC = () => {
  const { authStatus } = useAuth();
  const location = useLocation();
  const fromPath = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname;

  if (authStatus === 'loading') {
    return <AuthLoadingScreen />;
  }

  if (authStatus === 'authenticated') {
    return <Navigate to={fromPath && fromPath !== '/signin' ? fromPath : '/'} replace />;
  }

  return (
    <>
      <AuthOnboarding />
      <ToastContainer />
    </>
  );
};

const CreateOrJoinHouseholdForm: React.FC<{
  onSuccess: () => void;
}> = ({ onSuccess }) => {
  const { createHousehold, joinHouseholdByCode, authUser } = useGharWise();
  const [mode, setMode] = useState<'create' | 'join'>('create');
  const [hhName, setHhName] = useState('');
  const [founderName, setFounderName] = useState(authUser?.name || '');
  const [code, setCode] = useState('');
  const [joinName, setJoinName] = useState(authUser?.name || '');
  const [role, setRole] = useState<HouseholdRole>('Member');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const submitCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!hhName.trim() || !founderName.trim()) {
      setError('Both household name and your name are required.');
      return;
    }
    setError('');
    setSubmitting(true);
    try {
      const res = await createHousehold(hhName, founderName, authUser?.email || '');
      if (!res.ok) {
        setError(res.error || 'Could not create household.');
        return;
      }
      setHhName('');
      onSuccess();
    } finally {
      setSubmitting(false);
    }
  };

  const submitJoin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!code.trim()) {
      setError('Invitation code is required.');
      return;
    }
    setError('');
    setSubmitting(true);
    try {
      const res = await joinHouseholdByCode(
        code,
        joinName || authUser?.name || 'Member',
        authUser?.email || '',
        role
      );
      if (!res.ok) {
        setError(res.error || 'Invalid invite code.');
        return;
      }
      setCode('');
      onSuccess();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2 p-1 rounded-xl bg-[#F3EDE0]">
        <button
          type="button"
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
          type="button"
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

      {error && (
        <p className="text-xs font-semibold text-[#B2432F] bg-[#FCEBE7] px-3 py-2 rounded-xl">
          {error}
        </p>
      )}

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
            disabled={submitting}
            className="w-full py-2.5 rounded-xl bg-[#236B45] text-white text-xs font-bold disabled:opacity-50"
          >
            {submitting ? 'Creating...' : 'Create Workspace'}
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
            disabled={submitting}
            className="w-full py-2.5 rounded-xl bg-[#236B45] text-white text-xs font-bold disabled:opacity-50"
          >
            {submitting ? 'Joining...' : 'Join Household'}
          </button>
        </form>
      )}
    </div>
  );
};

const CreateOrJoinHouseholdModal: React.FC<{ open: boolean; onClose: () => void }> = ({
  open,
  onClose,
}) => (
  <Modal open={open} onClose={onClose} title="Create or Join Household">
    <CreateOrJoinHouseholdForm onSuccess={onClose} />
  </Modal>
);

const GharWiseShell: React.FC = () => {
  const {
    activeNav,
    setActiveNav,
    isApiMode,
    workspaceLoading,
    workspaceError,
    needsHouseholdSetup,
    retryWorkspaceLoad,
    signOut,
    authUser,
  } = useGharWise();
  const location = useLocation();
  const navigate = useNavigate();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [householdModalOpen, setHouseholdModalOpen] = useState(false);

  // Sync URL pathname -> activeNav
  useEffect(() => {
    const mapped = PATH_TO_NAV[location.pathname];
    if (mapped && mapped !== activeNav) {
      setActiveNav(mapped);
    }
    // Strip OAuth PKCE query params (?code=&state=) once authenticated
    const params = new URLSearchParams(location.search);
    if (params.has('code') && params.has('state')) {
      navigate(location.pathname, { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.pathname, location.search]);

  // Sync activeNav -> URL pathname when triggered from sidebar/quick actions
  useEffect(() => {
    const expectedPath = NAV_TO_PATH[activeNav];
    if (expectedPath && location.pathname !== expectedPath) {
      navigate(expectedPath);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeNav]);

  if (isApiMode && workspaceLoading) {
    return (
      <div className="min-h-screen bg-[#FAF7EF] flex flex-col items-center justify-center p-6 text-center gap-4">
        <GharWiseLogo />
        <div className="flex items-center gap-2.5 text-sm font-semibold text-[#236B45]">
          <Loader2 className="h-5 w-5 animate-spin" />
          <span>Loading your household workspace...</span>
        </div>
        <ToastContainer />
      </div>
    );
  }

  if (isApiMode && workspaceError) {
    return (
      <div className="min-h-screen bg-[#FAF7EF] flex flex-col items-center justify-center p-6">
        <div className="max-w-md w-full rounded-3xl bg-[#FDFCF9] border border-[#E5DEC9] shadow-soft p-6 sm:p-8 space-y-4 text-center">
          <GharWiseLogo />
          <h2 className="text-lg font-bold text-[#1E2B24]">Unable to load household workspace</h2>
          <p className="text-xs text-[#B2432F] bg-[#FCEBE7] border border-[#F4CBC3] rounded-xl px-4 py-3">
            {workspaceError}
          </p>
          <div className="flex gap-2.5 justify-center pt-1">
            <button
              onClick={retryWorkspaceLoad}
              className="px-4 py-2 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]"
            >
              Retry
            </button>
            <button
              onClick={signOut}
              className="px-4 py-2 rounded-xl border border-[#DDD5C2] bg-white text-xs font-semibold text-[#4B5A51] hover:bg-[#FAF7EF]"
            >
              Sign Out
            </button>
          </div>
        </div>
        <ToastContainer />
      </div>
    );
  }

  if (isApiMode && needsHouseholdSetup) {
    return (
      <div className="min-h-screen bg-[#FAF7EF] flex flex-col items-center justify-center p-6">
        <div className="max-w-md w-full rounded-3xl bg-[#FDFCF9] border border-[#E5DEC9] shadow-soft p-6 sm:p-8 space-y-5">
          <div className="flex items-center justify-between">
            <GharWiseLogo />
            <button
              onClick={signOut}
              className="text-xs font-semibold text-[#B2432F] hover:underline"
            >
              Sign Out
            </button>
          </div>
          <div>
            <h2 className="text-lg font-bold text-[#1E2B24]">
              Welcome, {authUser?.name || 'Member'}!
            </h2>
            <p className="text-xs text-[#5E6E64] mt-1">
              You don&apos;t belong to a household yet. Create a new household workspace or join an
              existing one using an invitation code.
            </p>
          </div>
          <CreateOrJoinHouseholdForm onSuccess={() => {}} />
        </div>
        <ToastContainer />
      </div>
    );
  }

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
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/coordinator" element={<AIAssistantPage />} />
            <Route path="/assistant" element={<Navigate to="/coordinator" replace />} />
            <Route path="/calendar" element={<CalendarPage />} />
            <Route path="/inbox" element={<InboxPage />} />
            <Route path="/tasks" element={<TasksPage />} />
            <Route path="/groceries" element={<GroceriesPage />} />
            <Route path="/bills" element={<BillsDocumentsPage />} />
            <Route path="/events" element={<Navigate to="/calendar" replace />} />
            <Route path="/family" element={<FamilyPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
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
    <BrowserRouter>
      <AuthProvider>
        <GharWiseProvider>
          <Routes>
            <Route path="/signin" element={<PublicSignInRoute />} />
            <Route
              path="/*"
              element={
                <ProtectedRoute>
                  <GharWiseShell />
                </ProtectedRoute>
              }
            />
          </Routes>
        </GharWiseProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}
