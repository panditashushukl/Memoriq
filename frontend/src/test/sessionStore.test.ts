import { beforeEach, describe, expect, it } from "vitest";
import { useSessionStore } from "../stores/sessionStore";

describe("sessionStore fault-tolerant client queue", () => {
  beforeEach(() => {
    useSessionStore.setState({
      activeSessionId: null,
      interactions: {},
      requeuedCards: [],
      pendingReviews: [],
      lastCardDirection: "next",
    });
  });

  it("tracks pending offline review events idempotently", () => {
    const store = useSessionStore.getState();
    store.enqueueReview({
      clientEventId: "evt-1",
      sessionId: "sess-1",
      questionId: "q-1",
      rating: "again",
      createdAt: "2027-01-01T00:00:00Z",
    });
    // Re-enqueuing same event ID replaces rather than duplicating
    store.enqueueReview({
      clientEventId: "evt-1",
      sessionId: "sess-1",
      questionId: "q-1",
      rating: "again",
      createdAt: "2027-01-01T00:00:00Z",
    });
    expect(useSessionStore.getState().pendingReviews).toHaveLength(1);

    store.incrementReviewAttempt("evt-1");
    expect(useSessionStore.getState().pendingReviews[0].attempts).toBe(1);

    store.removePendingReview("evt-1");
    expect(useSessionStore.getState().pendingReviews).toHaveLength(0);
  });

  it("manages requeued short-interval timers and clears on session switch", () => {
    const store = useSessionStore.getState();
    store.setActiveSession("sess-a");
    store.setInteraction("q-1", { mcqState: "wrong_attempt", wrongOptionIds: ["b"] });
    store.scheduleRequeue({ questionId: "q-1", requeueAtMs: 999999, rating: "again" });

    expect(useSessionStore.getState().requeuedCards).toHaveLength(1);
    expect(useSessionStore.getState().interactions["q-1"].mcqState).toBe("wrong_attempt");

    // Switching sessions cleanly resets stale state
    store.setActiveSession("sess-b");
    expect(useSessionStore.getState().requeuedCards).toHaveLength(0);
    expect(useSessionStore.getState().interactions).toEqual({});
  });
});
