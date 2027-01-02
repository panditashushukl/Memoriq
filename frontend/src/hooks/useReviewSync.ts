import { useCallback, useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../lib/apiClient";
import { patchFolderAndDashboardDeltas } from "../lib/cachePatch";
import { useAuthStore } from "../stores/authStore";
import { useSessionStore } from "../stores/sessionStore";
import type { ReviewResponse } from "../types/api";

/**
 * Flushes persisted offline/failed review events idempotently on reconnect
 * with bounded exponential backoff (never duplicating reviews thanks to client_event_id).
 */
export function useReviewSync() {
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.user);
  const flushingRef = useRef(false);

  const flushPending = useCallback(async () => {
    if (flushingRef.current || !useAuthStore.getState().user) return;
    const queue = useSessionStore.getState().pendingReviews;
    if (queue.length === 0) return;

    flushingRef.current = true;
    try {
      for (const evt of [...queue]) {
        try {
          const res = await apiFetch<ReviewResponse>(
            `/sessions/${evt.sessionId}/review`,
            {
              method: "POST",
              body: {
                question_id: evt.questionId,
                rating: evt.rating,
                client_event_id: evt.clientEventId,
              },
            },
          );
          useSessionStore.getState().removePendingReview(evt.clientEventId);
          if (!res.idempotent_replay && res.folder_deltas.length > 0) {
            patchFolderAndDashboardDeltas(queryClient, res.folder_deltas, {
              directFolderId: res.folder_deltas[0]?.folder_id,
              reviewedDelta: 1,
            });
          }
        } catch {
          useSessionStore.getState().incrementReviewAttempt(evt.clientEventId);
          // Stop on first network failure; will retry on reconnect or next backoff tick
          break;
        }
      }
    } finally {
      flushingRef.current = false;
    }
  }, [queryClient]);

  useEffect(() => {
    if (!user) return;
    void flushPending();
    const onOnline = () => void flushPending();
    window.addEventListener("online", onOnline);
    const timer = window.setInterval(() => {
      if (useSessionStore.getState().pendingReviews.length > 0) {
        void flushPending();
      }
    }, 15_000);
    return () => {
      window.removeEventListener("online", onOnline);
      window.clearInterval(timer);
    };
  }, [user, flushPending]);

  return { flushPending };
}
