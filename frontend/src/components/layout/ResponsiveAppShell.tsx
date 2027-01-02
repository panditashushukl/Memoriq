import { type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { AnimatePresence, m } from "motion/react";
import {
  Bell,
  CheckCircle2,
  FolderTree as FolderTreeIcon,
  LayoutDashboard,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Play,
  PlusSquare,
  Settings,
  ShieldCheck,
  X,
} from "lucide-react";
import { Logo } from "../brand/Logo";
import { ThemeToggleButton } from "../common/ThemeToggleButton";
import { FolderTree } from "./FolderTree";
import { NotificationsDrawer } from "./NotificationsDrawer";
import { SidebarTooltip } from "./SidebarTooltip";
import { useFoldersQuery, useNotificationsQuery } from "../../hooks/useQueries";
import { useNotificationStream } from "../../hooks/useNotificationStream";
import { useReviewSync } from "../../hooks/useReviewSync";
import { apiFetch } from "../../lib/apiClient";
import { useAuthStore } from "../../stores/authStore";
import { useSessionStore } from "../../stores/sessionStore";
import { useUiStore } from "../../stores/uiStore";

const NAV_ITEMS = [
  { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { to: "/folders", label: "Folders", icon: FolderTreeIcon },
  { to: "/revise", label: "Revise", icon: Play },
  { to: "/create", label: "Create", icon: PlusSquare },
  { to: "/practiced", label: "Practiced", icon: CheckCircle2 },
];

function getInitials(name: string | undefined, email: string | undefined): string {
  const source = (name || email || "U").trim();
  const parts = source.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return source.slice(0, 2).toUpperCase();
}

function UserAvatar({
  initials,
  isAdmin,
  size = "md",
}: {
  initials: string;
  isAdmin: boolean;
  size?: "sm" | "md";
}) {
  return (
    <div
      className={`relative flex shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 via-indigo-600 to-violet-600 font-display font-bold text-white shadow-sm ring-1 ring-white/20 ${
        size === "sm" ? "h-8 w-8 text-[11px]" : "h-9 w-9 text-xs"
      }`}
    >
      {initials}
      <span
        aria-hidden="true"
        className={`absolute -right-0.5 -bottom-0.5 h-2.5 w-2.5 rounded-full ring-2 ring-[var(--bg-surface)] ${
          isAdmin ? "bg-amber-400" : "bg-emerald-500"
        }`}
      />
    </div>
  );
}

export function ResponsiveAppShell({ children }: { children: ReactNode }) {
  useReviewSync();
  useNotificationStream();

  const location = useLocation();
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.user);
  const clearSession = useAuthStore((s) => s.clearSession);
  const pendingCount = useSessionStore((s) => s.pendingReviews.length);

  const sidebarCollapsed = useUiStore((s) => s.sidebarCollapsed);
  const toggleSidebar = useUiStore((s) => s.toggleSidebar);
  const mobileDrawerOpen = useUiStore((s) => s.mobileFolderDrawerOpen);
  const setMobileDrawerOpen = useUiStore((s) => s.setMobileFolderDrawerOpen);
  const setNotificationsOpen = useUiStore((s) => s.setNotificationsDrawerOpen);
  const notificationsOpen = useUiStore((s) => s.notificationsDrawerOpen);

  const { data: foldersData } = useFoldersQuery();
  const { data: notifData } = useNotificationsQuery(1, 20);
  const unreadCount = notifData?.unread_count ?? 0;
  const isAdmin = user?.role === "admin";
  const isSettingsActive = location.pathname.startsWith("/settings");
  const isAdminActive = location.pathname.startsWith("/admin");
  const initials = getInitials(user?.name, user?.email);

  const handleLogout = async () => {
    try {
      await apiFetch("/auth/logout", { method: "POST", skipAuth: true });
    } catch {
      // clear local session regardless
    }
    clearSession();
    useSessionStore.getState().setActiveSession(null);
    navigate("/login");
  };

  const currentTitle =
    (isAdminActive ? "Admin" : null) ??
    NAV_ITEMS.find((i) => location.pathname.startsWith(i.to))?.label ??
    (isSettingsActive ? "Settings" : "Memoriq");

  return (
    <div className="flex h-dvh w-full overflow-hidden bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <a href="#main-content" className="skip-link">
        Skip to content
      </a>

      {/* Desktop Viewport-Locked Spring-Animated Sidebar (lg+) */}
      <m.aside
        data-testid="desktop-sidebar"
        aria-label="Primary navigation"
        initial={false}
        animate={{ width: sidebarCollapsed ? 76 : 272 }}
        transition={{ type: "spring", stiffness: 360, damping: 32, mass: 0.85 }}
        className="hidden h-full shrink-0 flex-col overflow-hidden border-r border-[var(--border-subtle)] bg-[var(--bg-surface)] lg:flex"
      >
        {/* Pinned Brand Header — zero clipping in both expanded and collapsed modes */}
        <div
          className={`flex shrink-0 border-b border-[var(--border-subtle)] transition-all ${
            sidebarCollapsed
              ? "flex-col items-center gap-2 px-2 py-3"
              : "h-16 items-center justify-between px-4"
          }`}
        >
          <SidebarTooltip label="Memoriq Dashboard" enabled={sidebarCollapsed}>
            <Link
              to="/dashboard"
              className="inline-flex items-center justify-center rounded-xl transition-transform hover:scale-[1.03] active:scale-[0.97]"
            >
              <Logo compact={sidebarCollapsed} />
            </Link>
          </SidebarTooltip>

          <SidebarTooltip label="Expand sidebar" enabled={sidebarCollapsed}>
            <m.button
              type="button"
              onClick={toggleSidebar}
              aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
              title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
              whileHover={{ scale: 1.06 }}
              whileTap={{ scale: 0.92 }}
              className={`inline-flex shrink-0 items-center justify-center rounded-lg text-[var(--text-muted)] transition-colors hover:bg-[var(--bg-muted)] hover:text-[var(--text-primary)] ${
                sidebarCollapsed
                  ? "h-7 w-10 border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/70"
                  : "h-8 w-8"
              }`}
            >
              {sidebarCollapsed ? (
                <PanelLeftOpen className="h-4 w-4" aria-hidden="true" />
              ) : (
                <PanelLeftClose className="h-4 w-4" aria-hidden="true" />
              )}
            </m.button>
          </SidebarTooltip>
        </div>

        {/* Scrollable middle region: nav items + folder tree scroll together smoothly */}
        <div
          data-testid="sidebar-scroll-region"
          className="thin-scroll flex min-h-0 flex-1 flex-col overflow-x-hidden overflow-y-auto"
        >
          <nav
            className={`shrink-0 space-y-1 ${sidebarCollapsed ? "px-2.5 py-3" : "p-3"}`}
            aria-label="App sections"
          >
            {NAV_ITEMS.map(({ to, label, icon: Icon }) => {
              const isActive = location.pathname.startsWith(to);
              return (
                <SidebarTooltip key={to} label={label} enabled={sidebarCollapsed}>
                  <NavLink
                    to={to}
                    className={`group relative flex h-10 w-full items-center rounded-xl text-sm font-semibold transition-colors ${
                      sidebarCollapsed ? "justify-center px-0" : "gap-3 px-3"
                    } ${
                      isActive
                        ? "text-[var(--brand-text)]"
                        : "text-[var(--text-secondary)] hover:bg-[var(--bg-muted)]/75 hover:text-[var(--text-primary)]"
                    }`}
                  >
                    {isActive && (
                      <m.span
                        layoutId="sidebar-active-pill"
                        transition={{ type: "spring", stiffness: 420, damping: 32 }}
                        className="absolute inset-0 rounded-xl bg-[var(--brand-soft)] shadow-[inset_0_0_0_1px_rgba(99,102,241,0.18)]"
                      />
                    )}
                    {isActive && !sidebarCollapsed && (
                      <m.span
                        layoutId="sidebar-active-bar"
                        transition={{ type: "spring", stiffness: 420, damping: 32 }}
                        className="absolute top-2 bottom-2 left-0 w-[3px] rounded-r-full bg-[var(--brand)]"
                      />
                    )}
                    <m.span
                      whileHover={{ scale: 1.1 }}
                      transition={{ type: "spring", stiffness: 500, damping: 24 }}
                      className="relative z-10 inline-flex shrink-0 items-center justify-center"
                    >
                      <Icon className="h-[18px] w-[18px]" aria-hidden="true" />
                    </m.span>
                    <AnimatePresence initial={false}>
                      {!sidebarCollapsed && (
                        <m.span
                          initial={{ opacity: 0, x: -6 }}
                          animate={{ opacity: 1, x: 0 }}
                          exit={{ opacity: 0, x: -6 }}
                          transition={{ duration: 0.14 }}
                          className="relative z-10 truncate"
                        >
                          {label}
                        </m.span>
                      )}
                    </AnimatePresence>
                  </NavLink>
                </SidebarTooltip>
              );
            })}

            {/* Notifications Entry */}
            <SidebarTooltip
              label="Notifications"
              badge={unreadCount > 99 ? "99+" : unreadCount}
              enabled={sidebarCollapsed}
            >
              <button
                type="button"
                data-testid="sidebar-notifications-btn"
                onClick={() => setNotificationsOpen(true)}
                className={`group relative flex h-10 w-full items-center rounded-xl text-sm font-semibold transition-colors ${
                  sidebarCollapsed ? "justify-center px-0" : "gap-3 px-3"
                } ${
                  notificationsOpen
                    ? "bg-[var(--brand-soft)] text-[var(--brand-text)]"
                    : "text-[var(--text-secondary)] hover:bg-[var(--bg-muted)]/75 hover:text-[var(--text-primary)]"
                }`}
              >
                <m.span
                  whileHover={{ rotate: [0, -12, 12, -6, 0] }}
                  transition={{ duration: 0.4 }}
                  className="relative inline-flex shrink-0 items-center justify-center"
                >
                  <Bell className="h-[18px] w-[18px]" aria-hidden="true" />
                  {sidebarCollapsed && unreadCount > 0 && (
                    <m.span
                      initial={{ scale: 0 }}
                      animate={{ scale: 1 }}
                      transition={{ type: "spring", stiffness: 500, damping: 20 }}
                      className="absolute -top-1 -right-1 h-2.5 w-2.5 rounded-full bg-[var(--brand)] ring-2 ring-[var(--bg-surface)]"
                    />
                  )}
                </m.span>
                <AnimatePresence initial={false}>
                  {!sidebarCollapsed && (
                    <m.span
                      initial={{ opacity: 0, x: -6 }}
                      animate={{ opacity: 1, x: 0 }}
                      exit={{ opacity: 0, x: -6 }}
                      transition={{ duration: 0.14 }}
                      className="flex flex-1 items-center justify-between gap-2"
                    >
                      <span className="truncate">Notifications</span>
                      {unreadCount > 0 && (
                        <m.span
                          key={unreadCount}
                          initial={{ scale: 0.75 }}
                          animate={{ scale: 1 }}
                          transition={{ type: "spring", stiffness: 460, damping: 18 }}
                          data-testid="sidebar-unread-badge"
                          className="rounded-full bg-[var(--brand)] px-2 py-0.5 text-[10px] font-bold text-white tabular-nums shadow-xs"
                        >
                          {unreadCount > 99 ? "99+" : unreadCount}
                        </m.span>
                      )}
                    </m.span>
                  )}
                </AnimatePresence>
              </button>
            </SidebarTooltip>

            {/* Exclusive Admin Link (only rendered when role === "admin") */}
            {isAdmin && (
              <SidebarTooltip label="Admin Console" enabled={sidebarCollapsed}>
                <NavLink
                  to="/admin"
                  data-testid="sidebar-admin-link"
                  className={`group relative flex h-10 w-full items-center rounded-xl text-sm font-semibold transition-colors ${
                    sidebarCollapsed ? "justify-center px-0" : "gap-3 px-3"
                  } ${
                    isAdminActive
                      ? "bg-amber-500/15 text-amber-800 shadow-[inset_0_0_0_1px_rgba(245,158,11,0.28)] dark:text-amber-200"
                      : "text-amber-700 hover:bg-amber-500/10 dark:text-amber-300"
                  }`}
                >
                  <m.span
                    whileHover={{ scale: 1.1 }}
                    className="relative z-10 inline-flex shrink-0 items-center justify-center"
                  >
                    <ShieldCheck className="h-[18px] w-[18px]" aria-hidden="true" />
                  </m.span>
                  <AnimatePresence initial={false}>
                    {!sidebarCollapsed && (
                      <m.span
                        initial={{ opacity: 0, x: -6 }}
                        animate={{ opacity: 1, x: 0 }}
                        exit={{ opacity: 0, x: -6 }}
                        transition={{ duration: 0.14 }}
                        className="relative z-10 truncate"
                      >
                        Admin
                      </m.span>
                    )}
                  </AnimatePresence>
                </NavLink>
              </SidebarTooltip>
            )}
          </nav>

          {/* Nested folder tree scrolls seamlessly with the nav items above when expanded */}
          <AnimatePresence initial={false}>
            {!sidebarCollapsed && (
              <m.div
                key="folder-section"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.16 }}
                className="shrink-0 border-t border-[var(--border-subtle)] px-3 py-3"
              >
                <div className="mb-2 flex items-center justify-between px-2">
                  <span className="text-[11px] font-bold tracking-wider text-[var(--text-muted)] uppercase">
                    Folders
                  </span>
                  <span className="rounded-md bg-[var(--bg-muted)] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--text-muted)]">
                    Due / Done
                  </span>
                </div>
                <FolderTree nodes={foldersData?.tree ?? []} />
              </m.div>
            )}
          </AnimatePresence>
        </div>

        {/* Polished Pinned Footer: Uniform Segmented Controls + User Profile Card */}
        <div
          className={`shrink-0 space-y-2.5 border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] ${
            sidebarCollapsed ? "px-2.5 py-3" : "p-3"
          }`}
        >
          {pendingCount > 0 && !sidebarCollapsed && (
            <m.div
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              className="flex items-center gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs font-medium text-amber-800 dark:text-amber-200"
            >
              <span className="h-2 w-2 animate-pulse rounded-full bg-amber-500" />
              Syncing {pendingCount} review{pendingCount > 1 ? "s" : ""}…
            </m.div>
          )}

          {/* Uniform Icon Control Tray (identical h-9 geometry & 18px icon stroke everywhere) */}
          <div
            className={`rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/70 p-1 ${
              sidebarCollapsed ? "flex flex-col items-center gap-1" : "grid grid-cols-3 gap-1"
            }`}
          >
            <SidebarTooltip label="Switch theme" enabled={sidebarCollapsed}>
              <ThemeToggleButton compact />
            </SidebarTooltip>

            <SidebarTooltip label="Settings" enabled={sidebarCollapsed}>
              <NavLink
                to="/settings"
                aria-label="Settings"
                title="Settings"
                className={`inline-flex h-9 w-full items-center justify-center rounded-lg transition-all ${
                  isSettingsActive
                    ? "bg-[var(--bg-surface)] text-[var(--brand)] shadow-xs ring-1 ring-[var(--border-subtle)]"
                    : "text-[var(--text-secondary)] hover:bg-[var(--bg-surface)] hover:text-[var(--text-primary)] hover:shadow-xs"
                }`}
              >
                <m.span
                  whileHover={{ rotate: 45 }}
                  whileTap={{ scale: 0.9 }}
                  transition={{ type: "spring", stiffness: 360, damping: 20 }}
                  className="inline-flex items-center justify-center"
                >
                  <Settings className="h-[18px] w-[18px]" aria-hidden="true" />
                </m.span>
              </NavLink>
            </SidebarTooltip>

            <SidebarTooltip label="Sign out" enabled={sidebarCollapsed}>
              <m.button
                type="button"
                onClick={handleLogout}
                aria-label="Sign out"
                title="Sign out"
                whileTap={{ scale: 0.9 }}
                whileHover={{ scale: 1.04 }}
                className="inline-flex h-9 w-full items-center justify-center rounded-lg text-[var(--text-secondary)] transition-colors hover:bg-rose-500/12 hover:text-rose-600 dark:hover:text-rose-400"
              >
                <LogOut className="h-[18px] w-[18px]" aria-hidden="true" />
              </m.button>
            </SidebarTooltip>
          </div>

          {/* Crisp User Profile Card */}
          {user && (
            <SidebarTooltip
              label={user.name}
              subtitle={user.email}
              enabled={sidebarCollapsed}
            >
              <Link
                to="/settings"
                className={`group flex items-center rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/60 transition-colors hover:border-[var(--border-strong)] hover:bg-[var(--bg-muted)]/60 ${
                  sidebarCollapsed
                    ? "h-11 w-full justify-center border-transparent bg-transparent p-0 hover:border-transparent"
                    : "w-full gap-2.5 px-2.5 py-2"
                }`}
              >
                <UserAvatar initials={initials} isAdmin={isAdmin} />
                <AnimatePresence initial={false}>
                  {!sidebarCollapsed && (
                    <m.div
                      initial={{ opacity: 0, x: -4 }}
                      animate={{ opacity: 1, x: 0 }}
                      exit={{ opacity: 0, x: -4 }}
                      transition={{ duration: 0.14 }}
                      className="min-w-0 flex-1 text-left"
                    >
                      <p className="truncate text-[13px] leading-tight font-bold text-[var(--text-primary)]">
                        {user.name}
                      </p>
                      <p className="mt-0.5 truncate text-[11px] leading-tight text-[var(--text-muted)]">
                        {user.email}
                      </p>
                    </m.div>
                  )}
                </AnimatePresence>
              </Link>
            </SidebarTooltip>
          )}
        </div>
      </m.aside>

      {/* Main Content Viewport Column */}
      <div className="flex h-full min-w-0 flex-1 flex-col overflow-hidden">
        {/* Mobile Sticky Top Header (< lg) */}
        <header
          data-testid="mobile-header"
          className="z-30 flex h-14 shrink-0 items-center justify-between gap-2 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]/95 px-3 backdrop-blur-md lg:hidden"
        >
          <div className="flex min-w-0 items-center gap-2">
            <button
              type="button"
              onClick={() => setMobileDrawerOpen(true)}
              aria-label="Open menu and folders"
              className="touch-target inline-flex items-center justify-center rounded-xl text-[var(--text-primary)] hover:bg-[var(--bg-muted)]"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>
            <Link to="/dashboard" className="inline-flex min-w-0 items-center gap-2">
              <Logo compact />
              <span className="truncate font-display text-base font-bold">
                {currentTitle}
              </span>
            </Link>
          </div>

          <div className="flex items-center gap-0.5">
            <button
              type="button"
              onClick={() => setNotificationsOpen(true)}
              aria-label="Open notifications"
              className="touch-target relative inline-flex items-center justify-center rounded-xl text-[var(--text-secondary)] hover:bg-[var(--bg-muted)]"
            >
              <Bell className="h-5 w-5" aria-hidden="true" />
              {unreadCount > 0 && (
                <span className="absolute top-2 right-2 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-[var(--brand)] px-1 text-[10px] font-bold text-white tabular-nums">
                  {unreadCount > 9 ? "9+" : unreadCount}
                </span>
              )}
            </button>
            <ThemeToggleButton />
            <Link
              to="/settings"
              aria-label="Account settings"
              className="touch-target inline-flex items-center justify-center rounded-xl text-[var(--text-secondary)] hover:bg-[var(--bg-muted)]"
            >
              <Settings className="h-5 w-5" aria-hidden="true" />
            </Link>
          </div>
        </header>

        {/* Independently Scrolling Main Workspace */}
        <main
          id="main-content"
          className="thin-scroll min-h-0 min-w-0 flex-1 overflow-y-auto pb-24 lg:pb-8"
        >
          {children}
        </main>

        {/* Mobile Bottom Navigation Bar (< lg) */}
        <nav
          data-testid="mobile-bottom-nav"
          aria-label="Mobile navigation"
          className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-[var(--border-subtle)] bg-[var(--bg-surface)]/95 px-1 pb-[env(safe-area-inset-bottom)] backdrop-blur-md lg:hidden"
        >
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                `relative flex min-h-[56px] flex-col items-center justify-center gap-0.5 rounded-xl px-1 text-[11px] font-semibold transition ${
                  isActive
                    ? "text-[var(--brand)]"
                    : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                }`
              }
            >
              {({ isActive }) => (
                <>
                  {isActive && (
                    <m.span
                      layoutId="mobile-nav-pill"
                      transition={{ type: "spring", stiffness: 420, damping: 32 }}
                      className="absolute inset-x-2 top-1 h-0.5 rounded-full bg-[var(--brand)]"
                    />
                  )}
                  <Icon className="h-5 w-5" aria-hidden="true" />
                  <span className="truncate">{label}</span>
                </>
              )}
            </NavLink>
          ))}
        </nav>
      </div>

      {/* Mobile Slide-Over Folder & Notifications Drawer */}
      <AnimatePresence>
        {mobileDrawerOpen && (
          <div
            className="fixed inset-0 z-50 lg:hidden"
            role="dialog"
            aria-modal="true"
            aria-label="Navigation and folders drawer"
          >
            <m.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setMobileDrawerOpen(false)}
              className="absolute inset-0 bg-slate-950/50 backdrop-blur-xs"
            />
            <m.aside
              initial={{ x: "-100%" }}
              animate={{ x: 0 }}
              exit={{ x: "-100%" }}
              transition={{ type: "spring", stiffness: 360, damping: 34 }}
              className="relative z-10 flex h-full w-[min(86vw,320px)] flex-col bg-[var(--bg-surface)] shadow-2xl"
            >
              <div className="flex h-14 shrink-0 items-center justify-between border-b border-[var(--border-subtle)] px-4">
                <Logo />
                <button
                  type="button"
                  onClick={() => setMobileDrawerOpen(false)}
                  aria-label="Close navigation menu"
                  className="touch-target inline-flex items-center justify-center rounded-xl text-[var(--text-secondary)] hover:bg-[var(--bg-muted)]"
                >
                  <X className="h-5 w-5" aria-hidden="true" />
                </button>
              </div>

              <div className="shrink-0 space-y-1 border-b border-[var(--border-subtle)] p-3">
                <button
                  type="button"
                  onClick={() => {
                    setMobileDrawerOpen(false);
                    setNotificationsOpen(true);
                  }}
                  className="touch-target flex w-full items-center gap-3 rounded-xl px-3 text-sm font-semibold text-[var(--text-secondary)] hover:bg-[var(--bg-muted)]"
                >
                  <Bell className="h-4.5 w-4.5" aria-hidden="true" />
                  <span className="flex-1 text-left">Notifications</span>
                  {unreadCount > 0 && (
                    <span className="rounded-full bg-[var(--brand)] px-2 py-0.5 text-[11px] font-bold text-white tabular-nums">
                      {unreadCount}
                    </span>
                  )}
                </button>
                {isAdmin && (
                  <Link
                    to="/admin"
                    onClick={() => setMobileDrawerOpen(false)}
                    className="touch-target flex w-full items-center gap-3 rounded-xl px-3 text-sm font-semibold text-amber-700 hover:bg-amber-500/10 dark:text-amber-300"
                  >
                    <ShieldCheck className="h-4.5 w-4.5" aria-hidden="true" />
                    <span>Admin Console</span>
                  </Link>
                )}
              </div>

              <div className="thin-scroll min-h-0 flex-1 overflow-y-auto p-3">
                <div className="mb-2 flex items-center justify-between px-2">
                  <span className="text-[11px] font-bold tracking-wider text-[var(--text-muted)] uppercase">
                    Folders
                  </span>
                  <span className="rounded-md bg-[var(--bg-muted)] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--text-muted)]">
                    Due / Done
                  </span>
                </div>
                <FolderTree
                  nodes={foldersData?.tree ?? []}
                  onNavigate={() => setMobileDrawerOpen(false)}
                />
              </div>

              <div className="shrink-0 space-y-2.5 border-t border-[var(--border-subtle)] p-3">
                {user && (
                  <Link
                    to="/settings"
                    onClick={() => setMobileDrawerOpen(false)}
                    className="flex items-center gap-2.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/70 px-3 py-2.5"
                  >
                    <UserAvatar initials={initials} isAdmin={isAdmin} size="sm" />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[13px] font-bold text-[var(--text-primary)]">
                        {user.name}
                      </p>
                      <p className="truncate text-[11px] text-[var(--text-muted)]">
                        {user.email}
                      </p>
                    </div>
                  </Link>
                )}
                <button
                  type="button"
                  onClick={handleLogout}
                  className="touch-target flex w-full items-center justify-center gap-2 rounded-xl border border-[var(--border-subtle)] text-sm font-semibold text-rose-600 hover:bg-rose-500/10 dark:text-rose-400"
                >
                  <LogOut className="h-4 w-4" aria-hidden="true" />
                  Sign out
                </button>
              </div>
            </m.aside>
          </div>
        )}
      </AnimatePresence>

      {/* Global Slide-Over Notifications Center */}
      <NotificationsDrawer />
    </div>
  );
}
