import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, m } from "motion/react";
import {
  AlertCircle,
  Bell,
  CheckCheck,
  PackageCheck,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { useNotificationsQuery } from "../../hooks/useQueries";
import { apiFetch } from "../../lib/apiClient";
import { useUiStore } from "../../stores/uiStore";
import type { NotificationListResponse, NotificationOut } from "../../types/api";

function formatTimestamp(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const diffMin = Math.round((Date.now() - d.getTime()) / 60000);
  if (diffMin < 1) return "Just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.round(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function NotificationsDrawer() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const open = useUiStore((s) => s.notificationsDrawerOpen);
  const setOpen = useUiStore((s) => s.setNotificationsDrawerOpen);
  const pushToast = useUiStore((s) => s.pushToast);
  const { data } = useNotificationsQuery(1, 20);

  const items = data?.items ?? [];
  const unreadCount = data?.unread_count ?? 0;

  const markRead = async (notif: NotificationOut) => {
    if (!notif.is_read) {
      try {
        await apiFetch<NotificationOut>(`/notifications/${notif.id}/read`, {
          method: "PATCH",
        });
        queryClient.setQueryData<NotificationListResponse>(
          ["notifications", 1, 20],
          (old) =>
            old
              ? {
                  ...old,
                  unread_count: Math.max(0, old.unread_count - 1),
                  items: old.items.map((i) =>
                    i.id === notif.id ? { ...i, is_read: true } : i,
                  ),
                }
              : old,
        );
      } catch {
        // non-fatal
      }
    }
    if (notif.action_url) {
      setOpen(false);
      navigate(notif.action_url);
    }
  };

  const markAllRead = async () => {
    try {
      await apiFetch("/notifications/read-all", { method: "POST" });
      queryClient.setQueryData<NotificationListResponse>(
        ["notifications", 1, 20],
        (old) =>
          old
            ? {
                ...old,
                unread_count: 0,
                items: old.items.map((i) => ({ ...i, is_read: true })),
              }
            : old,
      );
      pushToast({ title: "All notifications marked as read", variant: "success" });
    } catch {
      pushToast({ title: "Couldn't update notifications", variant: "error" });
    }
  };

  const handleDelete = async (notifId: string, wasUnread: boolean) => {
    try {
      await apiFetch(`/notifications/${notifId}`, { method: "DELETE" });
      queryClient.setQueryData<NotificationListResponse>(
        ["notifications", 1, 20],
        (old) =>
          old
            ? {
                ...old,
                total: Math.max(0, old.total - 1),
                unread_count: wasUnread ? Math.max(0, old.unread_count - 1) : old.unread_count,
                items: old.items.filter((i) => i.id !== notifId),
              }
            : old,
      );
    } catch {
      pushToast({ title: "Couldn't remove notification", variant: "error" });
    }
  };

  return (
    <AnimatePresence>
      {open && (
        <div
          className="fixed inset-0 z-50 flex justify-end"
          role="dialog"
          aria-modal="true"
          aria-label="Notifications"
          data-testid="notifications-drawer"
        >
          <m.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setOpen(false)}
            className="absolute inset-0 bg-slate-950/45 backdrop-blur-xs"
          />

          <m.aside
            initial={{ x: "100%" }}
            animate={{ x: 0 }}
            exit={{ x: "100%" }}
            transition={{ type: "spring", stiffness: 360, damping: 34 }}
            className="relative z-10 flex h-full w-[min(92vw,390px)] flex-col border-l border-[var(--border-subtle)] bg-[var(--bg-surface)] shadow-2xl"
          >
            <div className="flex h-16 shrink-0 items-center justify-between border-b border-[var(--border-subtle)] px-5">
              <div className="flex items-center gap-2.5">
                <Bell className="h-4.5 w-4.5 text-[var(--brand)]" aria-hidden="true" />
                <h2 className="font-display text-base font-bold">Notifications</h2>
                {unreadCount > 0 && (
                  <span className="rounded-full bg-[var(--brand)] px-2 py-0.5 text-[11px] font-bold text-white tabular-nums">
                    {unreadCount}
                  </span>
                )}
              </div>
              <div className="flex items-center gap-1">
                {unreadCount > 0 && (
                  <button
                    type="button"
                    onClick={() => void markAllRead()}
                    className="inline-flex min-h-[36px] items-center gap-1 rounded-xl px-2.5 text-xs font-semibold text-[var(--brand)] hover:bg-[var(--brand-soft)]"
                  >
                    <CheckCheck className="h-3.5 w-3.5" aria-hidden="true" />
                    Mark all read
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  aria-label="Close notifications"
                  className="touch-target inline-flex items-center justify-center rounded-xl text-[var(--text-muted)] hover:bg-[var(--bg-muted)]"
                >
                  <X className="h-5 w-5" aria-hidden="true" />
                </button>
              </div>
            </div>

            <div className="thin-scroll flex-1 space-y-2.5 overflow-y-auto p-4">
              {items.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-[var(--border-strong)] p-8 text-center">
                  <Bell className="mx-auto mb-2 h-6 w-6 text-[var(--text-muted)]" aria-hidden="true" />
                  <p className="text-sm font-semibold text-[var(--text-primary)]">
                    All caught up
                  </p>
                  <p className="mt-1 text-xs text-[var(--text-muted)]">
                    Updates about your account and study activity will show up here.
                  </p>
                </div>
              ) : (
                items.map((item) => {
                  const isError =
                    item.type === "ai_batch_failed" || item.type === "anki_import_failed";
                  const isAnki =
                    item.type === "anki_import_ready" || item.type === "anki_import_failed";
                  return (
                    <div
                      key={item.id}
                      data-testid={`notification-item-${item.id}`}
                      className={`group rounded-2xl border p-3.5 transition ${
                        item.is_read
                          ? "border-[var(--border-subtle)] bg-[var(--bg-canvas)]/60"
                          : "border-indigo-400/45 bg-[var(--brand-soft)]/50"
                      }`}
                    >
                      <div className="flex items-start gap-3">
                        <span
                          className={`mt-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl ${
                            isError
                              ? "bg-rose-500/15 text-rose-600 dark:text-rose-300"
                              : isAnki
                                ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-300"
                                : "bg-indigo-500/15 text-indigo-600 dark:text-indigo-300"
                          }`}
                        >
                          {isError ? (
                            <AlertCircle className="h-4 w-4" aria-hidden="true" />
                          ) : isAnki ? (
                            <PackageCheck className="h-4 w-4" aria-hidden="true" />
                          ) : (
                            <Sparkles className="h-4 w-4" aria-hidden="true" />
                          )}
                        </span>
                        <button
                          type="button"
                          onClick={() => void markRead(item)}
                          className="min-w-0 flex-1 text-left"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <p className="truncate text-sm font-bold text-[var(--text-primary)]">
                              {item.title}
                            </p>
                            {!item.is_read && (
                              <span
                                className="h-2 w-2 shrink-0 rounded-full bg-[var(--brand)]"
                                aria-label="Unread"
                              />
                            )}
                          </div>
                          <p className="mt-0.5 text-xs leading-relaxed text-[var(--text-secondary)]">
                            {item.message}
                          </p>
                          <div className="mt-2 flex items-center justify-between text-[11px]">
                            <span className="text-[var(--text-muted)]">
                              {formatTimestamp(item.created_at)}
                            </span>
                            {item.action_url && (
                              <span className="font-bold text-[var(--brand)]">
                                {item.type === "ai_batch_ready"
                                  ? "View Questions →"
                                  : item.type === "anki_import_ready"
                                    ? "Open Folder →"
                                    : "Open →"}
                              </span>
                            )}
                          </div>
                        </button>
                        <button
                          type="button"
                          aria-label="Delete notification"
                          onClick={() => void handleDelete(item.id, !item.is_read)}
                          className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[var(--text-muted)] opacity-70 hover:bg-rose-500/10 hover:text-rose-600 hover:opacity-100"
                        >
                          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                        </button>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </m.aside>
        </div>
      )}
    </AnimatePresence>
  );
}
