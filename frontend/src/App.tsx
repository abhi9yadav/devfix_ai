import React, { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes, useParams } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "sonner";
import { Loader2 } from "lucide-react";
import { AuthProvider } from "@/context/AuthContext";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { RouteErrorBoundary } from "@/components/shared/RouteErrorBoundary";
import { PublicLayout } from "@/layouts/PublicLayout";
import { AppLayout } from "@/layouts/AppLayout";
import { SettingsLayout } from "@/layouts/SettingsLayout";

const LandingPage = lazy(() =>
  import("@/pages/LandingPage").then((m) => ({ default: m.LandingPage }))
);
const LoginPage = lazy(() =>
  import("@/pages/LoginPage").then((m) => ({ default: m.LoginPage }))
);
const AuthCallbackPage = lazy(() =>
  import("@/pages/PublicExtras").then((m) => ({ default: m.AuthCallbackPage }))
);
const PrivacyPage = lazy(() =>
  import("@/pages/PublicExtras").then((m) => ({ default: m.PrivacyPage }))
);
const UnauthorizedPage = lazy(() =>
  import("@/pages/PublicExtras").then((m) => ({ default: m.UnauthorizedPage }))
);
const NotFoundPage = lazy(() =>
  import("@/pages/PublicExtras").then((m) => ({ default: m.NotFoundPage }))
);

const DashboardPage = lazy(() =>
  import("@/pages/DashboardPage").then((m) => ({ default: m.DashboardPage }))
);
const RepositoriesPage = lazy(() =>
  import("@/pages/RepositoriesPage").then((m) => ({ default: m.RepositoriesPage }))
);
const RepositoryOverviewPage = lazy(() =>
  import("@/pages/RepositoryOverviewPage").then((m) => ({ default: m.RepositoryOverviewPage }))
);
const WorkspacePage = lazy(() =>
  import("@/pages/WorkspacePage").then((m) => ({ default: m.WorkspacePage }))
);
const IssuesPage = lazy(() =>
  import("@/pages/IssuesPage").then((m) => ({ default: m.IssuesPage }))
);
const AgentSessionsPage = lazy(() =>
  import("@/pages/AgentSessionsPage").then((m) => ({ default: m.AgentSessionsPage }))
);
const AgentExecutionPage = lazy(() =>
  import("@/pages/AgentExecutionPage").then((m) => ({ default: m.AgentExecutionPage }))
);
const FixReviewPage = lazy(() =>
  import("@/pages/FixReviewPage").then((m) => ({ default: m.FixReviewPage }))
);
const PullRequestsPage = lazy(() =>
  import("@/pages/PullRequestsPage").then((m) => ({ default: m.PullRequestsPage }))
);
const HistoryPage = lazy(() =>
  import("@/pages/HistoryPage").then((m) => ({ default: m.HistoryPage }))
);

const ProfileSettingsPage = lazy(() =>
  import("@/pages/settings/SettingsSubPages").then((m) => ({ default: m.ProfileSettingsPage }))
);
const GitHubSettingsPage = lazy(() =>
  import("@/pages/settings/SettingsSubPages").then((m) => ({ default: m.GitHubSettingsPage }))
);
const AIProvidersPage = lazy(() =>
  import("@/pages/AIProvidersPage").then((m) => ({ default: m.AIProvidersPage }))
);
const AppearanceSettingsPage = lazy(() =>
  import("@/pages/settings/SettingsSubPages").then((m) => ({ default: m.AppearanceSettingsPage }))
);
const PrivacySettingsPage = lazy(() =>
  import("@/pages/settings/SettingsSubPages").then((m) => ({ default: m.PrivacySettingsPage }))
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

function RouteLoader() {
  return (
    <div className="flex min-h-[50vh] items-center justify-center text-xs text-ink-secondary">
      <Loader2 className="mr-2 h-4 w-4 animate-spin text-primary" />
      Loading workspace...
    </div>
  );
}

function LegacyRepoRedirect() {
  const { id } = useParams();
  return <Navigate to={`/app/repositories/${id}/workspace`} replace />;
}

function LegacySessionRedirect() {
  const { id } = useParams();
  return <Navigate to={`/app/agents/${id}`} replace />;
}

function LegacyFixRedirect() {
  const { id } = useParams();
  return <Navigate to={`/app/fixes/${id}`} replace />;
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <RouteErrorBoundary>
            <Suspense fallback={<RouteLoader />}>
              <Routes>
                {/* Public Routes */}
                <Route element={<PublicLayout />}>
                  <Route path="/" element={<LandingPage />} />
                  <Route path="/login" element={<LoginPage />} />
                  <Route path="/auth/callback" element={<AuthCallbackPage />} />
                  <Route path="/privacy" element={<PrivacyPage />} />
                </Route>

                {/* Legacy Public Redirects */}
                <Route path="/auth" element={<Navigate to="/login" replace />} />

                {/* Authenticated App Shell */}
                <Route
                  path="/app"
                  element={
                    <ProtectedRoute>
                      <AppLayout />
                    </ProtectedRoute>
                  }
                >
                  <Route index element={<Navigate to="dashboard" replace />} />
                  <Route path="dashboard" element={<DashboardPage />} />
                  <Route path="repositories" element={<RepositoriesPage />} />
                  <Route path="repositories/:repositoryId" element={<RepositoryOverviewPage />} />
                  <Route
                    path="repositories/:repositoryId/workspace"
                    element={<WorkspacePage />}
                  />
                  <Route
                    path="repositories/:repositoryId/issues"
                    element={<IssuesPage />}
                  />
                  <Route path="issues" element={<IssuesPage />} />
                  <Route path="issues/:issueId" element={<IssuesPage />} />
                  <Route path="agents" element={<AgentSessionsPage />} />
                  <Route path="agents/:sessionId" element={<AgentExecutionPage />} />
                  <Route path="fixes/:fixId" element={<FixReviewPage />} />
                  <Route path="pull-requests" element={<PullRequestsPage />} />
                  <Route path="history" element={<HistoryPage />} />

                  <Route path="settings" element={<SettingsLayout />}>
                    <Route index element={<Navigate to="profile" replace />} />
                    <Route path="profile" element={<ProfileSettingsPage />} />
                    <Route path="github" element={<GitHubSettingsPage />} />
                    <Route path="ai-providers" element={<AIProvidersPage />} />
                    <Route path="appearance" element={<AppearanceSettingsPage />} />
                    <Route path="privacy" element={<PrivacySettingsPage />} />
                  </Route>
                </Route>

                {/* Legacy Authenticated Redirects */}
                <Route path="/dashboard" element={<Navigate to="/app/dashboard" replace />} />
                <Route path="/repositories" element={<Navigate to="/app/repositories" replace />} />
                <Route path="/repositories/:id" element={<LegacyRepoRedirect />} />
                <Route path="/issues" element={<Navigate to="/app/issues" replace />} />
                <Route path="/sessions/:id" element={<LegacySessionRedirect />} />
                <Route path="/fixes/:id" element={<LegacyFixRedirect />} />
                <Route path="/history" element={<Navigate to="/app/history" replace />} />
                <Route path="/settings" element={<Navigate to="/app/settings/profile" replace />} />
                <Route
                  path="/ai-providers"
                  element={<Navigate to="/app/settings/ai-providers" replace />}
                />

                <Route path="/unauthorized" element={<UnauthorizedPage />} />
                <Route path="*" element={<NotFoundPage />} />
              </Routes>
            </Suspense>
          </RouteErrorBoundary>
          <Toaster richColors position="bottom-right" />
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

export default App;
