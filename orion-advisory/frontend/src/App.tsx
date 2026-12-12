import AcceptedPage from './features/accepted/AcceptedPage';
import { useState } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { WorkspaceProvider } from './context/workspace';
import OverviewPage from './features/overview/OverviewPage';
import ReviewWorkspacePage from './features/review/ReviewWorkspacePage';
import RulesPage from './features/rules/RulesPage';
import SecurityReferencePage from './features/reference/SecurityReferencePage';
import TracesPage from './features/traces/TracesPage';
import StatsPage from './features/stats/StatsPage';
import TransactionsPage from './features/transactions/TransactionsPage';
import UploadPage from './features/uploads/UploadPage';
import { AppLayout } from './layouts/AppLayout';
import ClientsPage from './pages/ClientsPage';
import LoginPage from './pages/LoginPage';
import { getSession, setSession } from './services/api';

export default function App() {
  const [session, update] = useState(getSession());
  if (!session) return <LoginPage onSignIn={(s) => { sessionStorage.removeItem('reconciliation.client'); setSession(s); update(s); history.replaceState(null, '', `${import.meta.env.BASE_URL}clients`); }} />;
  const signOut = () => { sessionStorage.removeItem('reconciliation.client'); setSession(null); update(null); };
  return (
    <WorkspaceProvider>
      <Routes>
        <Route path="clients" element={<ClientsPage session={session} onSignOut={signOut} />} />
        <Route element={<AppLayout session={session} onSignOut={signOut} />}>
          <Route index element={<OverviewPage />} />
          <Route path="review" element={<ReviewWorkspacePage />} />
          <Route path="accepted" element={<AcceptedPage />} />
          <Route path="transactions" element={<TransactionsPage />} />
          <Route path="uploads" element={<UploadPage />} />
          <Route path="rules" element={<RulesPage />} />
          <Route path="securities" element={<SecurityReferencePage />} />
          <Route path="traces" element={<TracesPage />} />
          <Route path="stats" element={<StatsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </WorkspaceProvider>
  );
}
