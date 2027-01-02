import { Suspense, lazy, useEffect } from "react";
import { BrowserRouter, Outlet, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { LazyMotion, MotionConfig, domMax } from "motion/react";
import { ErrorBoundary } from "./components/common/ErrorBoundary";
import { PageSkeleton } from "./components/common/Skeletons";
import { ToastHost } from "./components/common/ToastHost";
import { AdminRoute, GuestRoute, ProtectedRoute } from "./components/layout/RouteGuards";
import { ResponsiveAppShell } from "./components/layout/ResponsiveAppShell";
import { apiFetch } from "./lib/apiClient";
import { useAuthStore } from "./stores/authStore";
import { applyThemeToDom, useUiStore } from "./stores/uiStore";
import type { UserOut } from "./types/api";

const LandingPage = lazy(() => import("./pages/LandingPage"));
const LoginPage = lazy(() => import("./pages/LoginPage"));
const SignupPage = lazy(() => import("./pages/SignupPage"));
const ForgotPasswordPage = lazy(() => import("./pages/ForgotPasswordPage"));
const ResetPasswordPage = lazy(() => import("./pages/ResetPasswordPage"));
const DashboardPage = lazy(() => import("./pages/DashboardPage"));
const FoldersPage = lazy(() => import("./pages/FoldersPage"));
const CreatePage = lazy(() => import("./pages/CreatePage"));
const RevisePage = lazy(() => import("./pages/RevisePage"));
const PracticedPage = lazy(() => import("./pages/PracticedPage"));
const SettingsPage = lazy(() => import("./pages/SettingsPage"));
const AdminOverviewPage = lazy(() => import("./pages/admin/AdminOverviewPage"));
const AdminUsersPage = lazy(() => import("./pages/admin/AdminUsersPage"));
const AdminUserDetailPage = lazy(() => import("./pages/admin/AdminUserDetailPage"));
const AdminQuestionsPage = lazy(() => import("./pages/admin/AdminQuestionsPage"));
const NotFoundPage = lazy(() => import("./pages/NotFoundPage"));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

function AppShellLayout() {
  return (
    <ResponsiveAppShell>
      <ErrorBoundary>
        <Suspense fallback={<PageSkeleton />}>
          <Outlet />
        </Suspense>
      </ErrorBoundary>
    </ResponsiveAppShell>
  );
}

export function App() {
  const theme = useUiStore((s) => s.theme);
  const reducedMotion = useUiStore((s) => s.reducedMotion);
  const setUser = useAuthStore((s) => s.setUser);
  const clearSession = useAuthStore((s) => s.clearSession);

  // Hydrate authenticated user strictly from HttpOnly cookies on startup (auto-refreshing on 401)
  useEffect(() => {
    let cancelled = false;
    apiFetch<UserOut>("/auth/me")
      .then((user) => {
        if (!cancelled) setUser(user);
      })
      .catch(() => {
        if (!cancelled) clearSession();
      });
    return () => {
      cancelled = true;
    };
  }, [setUser, clearSession]);

  useEffect(() => {
    applyThemeToDom(theme);
    const mq = window.matchMedia?.("(prefers-color-scheme: dark)");
    if (!mq || theme !== "system") return;
    const listener = () => applyThemeToDom("system");
    mq.addEventListener("change", listener);
    return () => mq.removeEventListener("change", listener);
  }, [theme]);

  return (
    <QueryClientProvider client={queryClient}>
      <LazyMotion features={domMax} strict>
        <MotionConfig reducedMotion={reducedMotion ? "always" : "user"}>
          <BrowserRouter>
            <ErrorBoundary fallbackTitle="Memoriq encountered an unexpected error">
              <Suspense fallback={<PageSkeleton />}>
                <Routes>
                  {/* Public Marketing Route */}
                  <Route path="/" element={<LandingPage />} />

                  {/* Guest-Only Auth Routes */}
                  <Route element={<GuestRoute />}>
                    <Route path="/login" element={<LoginPage />} />
                    <Route path="/signup" element={<SignupPage />} />
                    <Route path="/forgot-password" element={<ForgotPasswordPage />} />
                  </Route>

                  {/* Password reset link route (works whether signed in or signed out) */}
                  <Route path="/reset-password" element={<ResetPasswordPage />} />

                  {/* Protected App Routes */}
                  <Route element={<ProtectedRoute />}>
                    <Route element={<AppShellLayout />}>
                      <Route path="/dashboard" element={<DashboardPage />} />
                      <Route path="/folders" element={<FoldersPage />} />
                      <Route path="/folders/:folderId" element={<FoldersPage />} />
                      <Route path="/create" element={<CreatePage />} />
                      <Route path="/revise" element={<RevisePage />} />
                      <Route path="/revise/:sessionId" element={<RevisePage />} />
                      <Route path="/practiced" element={<PracticedPage />} />
                      <Route path="/settings" element={<SettingsPage />} />

                      {/* Admin-Only Routes */}
                      <Route element={<AdminRoute />}>
                        <Route path="/admin" element={<AdminOverviewPage />} />
                        <Route path="/admin/users" element={<AdminUsersPage />} />
                        <Route path="/admin/users/:userId" element={<AdminUserDetailPage />} />
                        <Route path="/admin/questions" element={<AdminQuestionsPage />} />
                      </Route>
                    </Route>
                  </Route>

                  {/* Branded 404 Fallback */}
                  <Route path="*" element={<NotFoundPage />} />
                </Routes>
              </Suspense>
            </ErrorBoundary>
            <ToastHost />
          </BrowserRouter>
        </MotionConfig>
      </LazyMotion>
    </QueryClientProvider>
  );
}

export default App;
