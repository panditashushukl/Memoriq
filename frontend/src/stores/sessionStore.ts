import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { SrsRating } from "../types/api";

export type McqCardState = "unanswered" | "wrong_attempt" | "resolved";

export interface CardInteraction {
  mcqState?: McqCardState;
  selectedOptionId?: string | null;
  wrongOptionIds?: string[];
  qaFlipped?: boolean;
  qaRevealed?: boolean;
}

export interface PendingReviewEvent {
  clientEventId: string;
  sessionId: string;
  questionId: string;
  rating: SrsRating;
  createdAt: string;
  attempts: number;
}

export interface RequeuedCardEntry {
  questionId: string;
  requeueAtMs: number;
  rating: SrsRating;
}

interface SessionClientState {
  activeSessionId: string | null;
  interactions: Record<string, CardInteraction>;
  requeuedCards: RequeuedCardEntry[];
  pendingReviews: PendingReviewEvent[];
  lastCardDirection: "next" | "loop";

  setActiveSession: (sessionId: string | null) => void;
  setInteraction: (questionId: string, patch: Partial<CardInteraction>) => void;
  resetInteraction: (questionId: string) => void;
  clearSessionInteractions: () => void;

  scheduleRequeue: (entry: RequeuedCardEntry) => void;
  removeRequeue: (questionId: string) => void;

  enqueueReview: (event: Omit<PendingReviewEvent, "attempts">) => void;
  removePendingReview: (clientEventId: string) => void;
  incrementReviewAttempt: (clientEventId: string) => void;
  setLastCardDirection: (dir: "next" | "loop") => void;
}

export const useSessionStore = create<SessionClientState>()(
  persist(
    (set) => ({
      activeSessionId: null,
      interactions: {},
      requeuedCards: [],
      pendingReviews: [],
      lastCardDirection: "next",

      setActiveSession: (activeSessionId) =>
        set((s) =>
          s.activeSessionId === activeSessionId
            ? s
            : { activeSessionId, interactions: {}, requeuedCards: [] },
        ),

      setInteraction: (questionId, patch) =>
        set((s) => ({
          interactions: {
            ...s.interactions,
            [questionId]: { ...s.interactions[questionId], ...patch },
          },
        })),

      resetInteraction: (questionId) =>
        set((s) => {
          const next = { ...s.interactions };
          delete next[questionId];
          return { interactions: next };
        }),

      clearSessionInteractions: () =>
        set({ interactions: {}, requeuedCards: [], lastCardDirection: "next" }),

      scheduleRequeue: (entry) =>
        set((s) => ({
          requeuedCards: [
            ...s.requeuedCards.filter((r) => r.questionId !== entry.questionId),
            entry,
          ],
        })),

      removeRequeue: (questionId) =>
        set((s) => ({
          requeuedCards: s.requeuedCards.filter((r) => r.questionId !== questionId),
        })),

      enqueueReview: (event) =>
        set((s) => ({
          pendingReviews: [
            ...s.pendingReviews.filter((r) => r.clientEventId !== event.clientEventId),
            { ...event, attempts: 0 },
          ],
        })),

      removePendingReview: (clientEventId) =>
        set((s) => ({
          pendingReviews: s.pendingReviews.filter((r) => r.clientEventId !== clientEventId),
        })),

      incrementReviewAttempt: (clientEventId) =>
        set((s) => ({
          pendingReviews: s.pendingReviews.map((r) =>
            r.clientEventId === clientEventId ? { ...r, attempts: r.attempts + 1 } : r,
          ),
        })),

      setLastCardDirection: (lastCardDirection) => set({ lastCardDirection }),
    }),
    {
      name: "memoriq-session",
      partialize: (state) => ({
        activeSessionId: state.activeSessionId,
        interactions: state.interactions,
        requeuedCards: state.requeuedCards,
        pendingReviews: state.pendingReviews,
      }),
    },
  ),
);
