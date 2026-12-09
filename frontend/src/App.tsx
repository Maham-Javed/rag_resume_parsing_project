import { ReactNode } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ErrorBoundary } from './components/ErrorBoundary';
import { Navbar } from './components/Navbar';
import { Login } from './pages/Login';
import { HRDashboard } from './pages/HRDashboard';
import { CreateJob } from './pages/CreateJob';
import { JobCandidates } from './pages/JobCandidates';
import { CandidateDashboard } from './pages/CandidateDashboard';
import { ResumeResults } from './pages/ResumeResults';
import { UserRole } from './types';

/**
 * Role-based route guard: redirects unauthenticated users to /login
 * and redirects users with a different role to their own dashboard.
 */
function ProtectedRoute({
  allowedRole,
  children,
}: {
  allowedRole: UserRole;
  children: ReactNode;
}) {
  const { profile, loading } = useAuth();

  if (loading) {
    return <div style={{ padding: '2rem', fontFamily: 'system-ui, sans-serif' }}>Loading...</div>;
  }

  if (!profile) {
    return <Navigate to="/login" replace />;
  }

  if (profile.role !== allowedRole) {
    return <Navigate to={profile.role === 'HR' ? '/hr' : '/candidate'} replace />;
  }

  return (
    <div className="app-shell">
      <Navbar />
      <main className="app-main">{children}</main>
    </div>
  );
}

/** Redirects root and unknown paths to the user's role dashboard or /login. */
function HomeRedirect() {
  const { profile, loading } = useAuth();
  if (loading) {
    return <div style={{ padding: '2rem', fontFamily: 'system-ui, sans-serif' }}>Loading...</div>;
  }
  if (!profile) {
    return <Navigate to="/login" replace />;
  }
  return <Navigate to={profile.role === 'HR' ? '/hr' : '/candidate'} replace />;
}

/** Root application component configuring ErrorBoundary, AuthProvider, and role routes. */
function App() {
  return (
    <ErrorBoundary>
      <BrowserRouter>
        <AuthProvider>
          <Routes>
          <Route path="/login" element={<Login />} />
          <Route
            path="/hr"
            element={
              <ProtectedRoute allowedRole="HR">
                <HRDashboard />
              </ProtectedRoute>
            }
          />
          <Route
            path="/hr/jobs/new"
            element={
              <ProtectedRoute allowedRole="HR">
                <CreateJob />
              </ProtectedRoute>
            }
          />
          <Route
            path="/hr/jobs/:jobId/candidates"
            element={
              <ProtectedRoute allowedRole="HR">
                <JobCandidates />
              </ProtectedRoute>
            }
          />
          <Route
            path="/candidate"
            element={
              <ProtectedRoute allowedRole="Candidate">
                <CandidateDashboard />
              </ProtectedRoute>
            }
          />
          <Route
            path="/candidate/resumes/:resumeId/results"
            element={
              <ProtectedRoute allowedRole="Candidate">
                <ResumeResults />
              </ProtectedRoute>
            }
          />
          <Route path="*" element={<HomeRedirect />} />
          </Routes>
        </AuthProvider>
      </BrowserRouter>
    </ErrorBoundary>
  );
}

export default App;
