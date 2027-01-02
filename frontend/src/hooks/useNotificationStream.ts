import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { streamNotifications } from "../lib/apiClient";
import { useAuthStore } from "../stores/authStore";
import { useUiStore } from "../stores/uiStore";
import type { NotificationListResponse, NotificationOut } from "../types/api";

/**
 * Maintains a real-time authenticated notification stream with automatic reconnection
 * and lightweight fallback polling so AI generation completions toast immediately.
 */
export function useNotificationStream() {
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.user);

  useEffect(() => {
    if (!user) return;
    const ctrl = new AbortController();
    let reconnectTimer: number | undefined;
    let pollTimer: number | undefined;
    let retryMs = 2000;
    let stopped = false;

    const connect = async () => {
      if (stopped) return;
      try {
        await streamNotifications(
          {
            onReady: () => {
              retryMs = 2000;
            },
            onNotification: ({ notification, unread_count }) => {
              const item = notification as NotificationOut;
              queryClient.setQueryData<NotificationListResponse>(
                ["notifications", 1, 20],
                (old) => {
                  const prevItems = old?.items ?? [];
                  const deduped = prevItems.filter((n) => n.id !== item.id);
                  return {
                    items: [item, ...deduped].slice(0, 20),
                    total: (old?.total ?? 0) + (prevItems.some((n) => n.id === item.id) ? 0 : 1),
                    unread_count,
                    page: 1,
                    limit: 20,
                    total_pages: old?.total_pages ?? 1,
                  };
                },
              );
              void queryClient.invalidateQueries({ queryKey: ["notifications"] });

              useUiStore.getState().pushToast({
                title: item.title,
                description: item.message,
                variant:
                  item.type === "ai_batch_failed" || item.type === "anki_import_failed"
                    ? "error"
                    : "success",
                action: item.action_url
                  ? {
                      label:
                        item.type === "ai_batch_ready"
                          ? "View Questions"
                          : item.type === "anki_import_ready"
                            ? "Open Folder"
                            : "Open",
                      to: item.action_url,
                    }
                  : undefined,
              });
            },
            onAiJob: (jobEvent) => {
              void queryClient.invalidateQueries({ queryKey: ["ai-job", jobEvent.job_id] });
              window.dispatchEvent(new CustomEvent("memoriq:ai-job", { detail: jobEvent }));
            },
            onAnkiImport: (importEvent) => {
              window.dispatchEvent(new CustomEvent("memoriq:anki-import", { detail: importEvent }));
            },
          },
          ctrl.signal,
        );
      } catch {
        if (stopped) return;
      }

      if (!stopped) {
        reconnectTimer = window.setTimeout(() => {
          retryMs = Math.min(30_000, retryMs * 1.6);
          void connect();
        }, retryMs);
      }
    };

    void connect();

    // Lightweight fallback sync every 30s in case SSE proxies disconnect silently
    pollTimer = window.setInterval(() => {
      void queryClient.invalidateQueries({ queryKey: ["notifications"] });
    }, 30_000);

    return () => {
      stopped = true;
      ctrl.abort();
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (pollTimer) window.clearInterval(pollTimer);
    };
  }, [user, queryClient]);
}
