import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, m } from "motion/react";
import {
  ArrowLeft,
  CheckCircle2,
  Clock,
  Play,
  Shuffle,
  WifiOff,
} from "lucide-react";
import { SeoHead } from "../components/seo/SeoHead";
import { CardSkeleton } from "../components/common/Skeletons";
import { ErrorBoundary } from "../components/common/ErrorBoundary";
import { McqQuestionCard } from "../components/study/McqQuestionCard";
import { QaFlashcard } from "../components/study/QaFlashcard";
import { SrsRatingBar } from "../components/study/SrsRatingBar";
import { AiCompanionBubble } from "../components/study/AiCompanionBubble";
import { useAiEnabled, useFoldersQuery } from "../hooks/useQueries";
import { apiFetch } from "../lib/apiClient";
import { patchFolderAndDashboardDeltas } from "../lib/cachePatch";
import {
  formatDurationCompact,
  formatIntervalSeconds,
  rollClientScheduleOptions,
} from "../lib/srs";
import { useSessionStore } from "../stores/sessionStore";
import { useUiStore } from "../stores/uiStore";
import type {
  AssistMode,
  QuestionOut,
  ReviewResponse,
  ScheduleOptions,
  SessionHydratedResponse,
  SessionOut,
  SrsRating,
} from "../types/api";

function makeClientEventId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `evt_${Date.now()}_${Math.random().toString(36).slice(2, 11)}`;
}

export default function RevisePage() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const pushToast = useUiStore((s) => s.pushToast);

  const { data: foldersData } = useFoldersQuery();
  const aiEnabled = useAiEnabled();

  const [session, setSession] = useState<SessionOut | null>(null);
  const [buffer, setBuffer] = useState<QuestionOut[]>([]);
  const [scheduleMap, setScheduleMap] = useState<Record<string, ScheduleOptions>>({});
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(Boolean(sessionId));
  const [loadError, setLoadError] = useState<string | null>(null);
  const [launchingScope, setLaunchingScope] = useState(false);
  const [selectedScopeFolder, setSelectedScopeFolder] = useState("");
  const [includeSubfolders, setIncludeSubfolders] = useState(true);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [isOnline, setIsOnline] = useState(
    typeof navigator !== "undefined" ? navigator.onLine : true,
  );
  const [feedbackPill, setFeedbackPill] = useState<{ text: string; key: number } | null>(null);

  const [aiOpen, setAiOpen] = useState(false);
  const [aiInitialReq, setAiInitialReq] = useState<{
    mode: AssistMode;
    selectedOptionId?: string | null;
    nonce: number;
  } | null>(null);

  const prefetchingRef = useRef(false);
  const celebratedRef = useRef<string | null>(null);
  const pillTimerRef = useRef<number | null>(null);
  const fallbackScheduleRef = useRef<Record<string, ScheduleOptions>>({});
  const resyncedSessionRef = useRef<string | null>(null);

  const interactions = useSessionStore((s) => s.interactions);
  const requeuedCards = useSessionStore((s) => s.requeuedCards);
  const lastDirection = useSessionStore((s) => s.lastCardDirection);
  const pendingCount = useSessionStore((s) => s.pendingReviews.length);

  // Track connectivity status
  useEffect(() => {
    const up = () => setIsOnline(true);
    const down = () => setIsOnline(false);
    window.addEventListener("online", up);
    window.addEventListener("offline", down);
    return () => {
      window.removeEventListener("online", up);
      window.removeEventListener("offline", down);
    };
  }, []);

  // Live clock for short-interval requeue countdowns (30s–1m / 5m–10m)
  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    return () => {
      if (pillTimerRef.current) window.clearTimeout(pillTimerRef.current);
    };
  }, []);

  const showFeedbackPill = useCallback((text: string) => {
    if (pillTimerRef.current) window.clearTimeout(pillTimerRef.current);
    setFeedbackPill({ text, key: Date.now() });
    pillTimerRef.current = window.setTimeout(() => setFeedbackPill(null), 2800);
  }, []);

  const mergeScheduleOptions = useCallback(
    (res: SessionHydratedResponse) => {
      setScheduleMap((prev) => {
        const next = { ...prev, ...(res.schedule_options_by_question ?? {}) };
        for (const item of res.session.queue) {
          if (item.schedule_options) {
            next[item.question_id] = item.schedule_options;
          }
        }
        return next;
      });
    },
    [],
  );

  // Load hydrated session by URL param (seamless refresh/resume with cursor!)
  useEffect(() => {
    if (!sessionId) {
      setSession(null);
      setBuffer([]);
      setScheduleMap({});
      setLoading(false);
      return;
    }

    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    apiFetch<SessionHydratedResponse>(`/sessions/${sessionId}?batch_size=20`)
      .then((res) => {
        if (cancelled) return;
        setSession(res.session);
        setBuffer(res.questions);
        setHasMore(res.has_more);
        mergeScheduleOptions(res);
        useSessionStore.getState().setActiveSession(res.session.id);
        for (const qi of res.session.queue) {
          if (qi.status === "requeued") {
            useSessionStore.getState().scheduleRequeue({
              questionId: qi.question_id,
              requeueAtMs: new Date(qi.scheduled_for).getTime(),
              rating: qi.last_rating ?? "again",
            });
          }
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setLoadError(err instanceof Error ? err.message : "Could not load this session.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [sessionId, mergeScheduleOptions]);

  // Continuous background batch prefetching — never stops early on 25+ card sessions!
  useEffect(() => {
    if (!sessionId || prefetchingRef.current) return;
    const serverRemaining = session?.remaining_count ?? 0;
    const needsBatch = (hasMore || serverRemaining > buffer.length) && buffer.length <= 5;
    if (!needsBatch) return;

    prefetchingRef.current = true;
    const exclude = buffer.map((q) => q.id).join(",");
    apiFetch<SessionHydratedResponse>(
      `/sessions/${sessionId}/batch?limit=20&exclude=${encodeURIComponent(exclude)}`,
    )
      .then((res) => {
        setHasMore(res.has_more);
        setSession(res.session);
        mergeScheduleOptions(res);
        setBuffer((prev) => {
          const seen = new Set(prev.map((p) => p.id));
          const additions = res.questions.filter((q) => !seen.has(q.id));
          return [...prev, ...additions];
        });
      })
      .catch(() => {
        // silent retry on next advance
      })
      .finally(() => {
        prefetchingRef.current = false;
      });
  }, [sessionId, hasMore, buffer, session?.remaining_count, mergeScheduleOptions]);

  // Determine active card: elapsed requeued short-interval cards first, then ready pending cards
  const { activeCard, nextWaitingEntry } = useMemo(() => {
    if (buffer.length === 0) {
      return { activeCard: null, nextWaitingEntry: null };
    }
    const waitMap = new Map(requeuedCards.map((r) => [r.questionId, r]));

    const dueRequeued = buffer.find((q) => {
      const entry = waitMap.get(q.id);
      return entry && entry.requeueAtMs <= nowMs;
    });
    if (dueRequeued) return { activeCard: dueRequeued, nextWaitingEntry: null };

    const normalReady = buffer.find((q) => !waitMap.has(q.id));
    if (normalReady) return { activeCard: normalReady, nextWaitingEntry: null };

    const soonest =
      [...requeuedCards]
        .filter((r) => buffer.some((q) => q.id === r.questionId))
        .sort((a, b) => a.requeueAtMs - b.requeueAtMs)[0] ?? null;
    return { activeCard: null, nextWaitingEntry: soonest };
  }, [buffer, requeuedCards, nowMs]);

  // Ensure every active card ALWAYS shows exact calculated durations (never raw ranges!)
  const activeCardId = activeCard?.id ?? null;
  const activeScheduleOptions = useMemo(() => {
    if (!activeCardId) return null;
    if (scheduleMap[activeCardId]) return scheduleMap[activeCardId];
    if (!fallbackScheduleRef.current[activeCardId]) {
      fallbackScheduleRef.current[activeCardId] = rollClientScheduleOptions();
    }
    return fallbackScheduleRef.current[activeCardId];
  }, [activeCardId, scheduleMap]);

  // If a card is missing server-provided schedule_options (e.g., stale session), sync once silently
  useEffect(() => {
    if (!sessionId || !activeCardId || scheduleMap[activeCardId]) return;
    if (resyncedSessionRef.current === `${sessionId}:${activeCardId}`) return;
    resyncedSessionRef.current = `${sessionId}:${activeCardId}`;
    apiFetch<SessionHydratedResponse>(`/sessions/${sessionId}?batch_size=20`)
      .then((res) => mergeScheduleOptions(res))
      .catch(() => {
        // fallback exact options remain visible
      });
  }, [sessionId, activeCardId, scheduleMap, mergeScheduleOptions]);

  // STRICT completion guarantee: ONLY complete when ZERO unrevealed and ZERO pending queued cards remain!
  const isComplete =
    Boolean(session) &&
    !loading &&
    session!.status === "completed" &&
    session!.remaining_count === 0 &&
    buffer.length === 0 &&
    !hasMore;

  useEffect(() => {
    if (isComplete && session && celebratedRef.current !== session.id) {
      celebratedRef.current = session.id;
      import("canvas-confetti")
        .then((mod) => {
          mod.default({
            particleCount: 85,
            spread: 70,
            origin: { y: 0.65 },
          });
        })
        .catch(() => {
          // optional celebration
        });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      void queryClient.invalidateQueries({ queryKey: ["folders"] });
    }
  }, [isComplete, session, queryClient]);

  const startNewSession = async (scope: "all" | "random_folder" | "folder") => {
    setLaunchingScope(true);
    try {
      const res = await apiFetch<SessionHydratedResponse>("/sessions", {
        method: "POST",
        body: {
          scope,
          target_folder_id: scope === "folder" ? selectedScopeFolder : null,
          include_subfolders: includeSubfolders,
          resume_existing: scope !== "random_folder",
          batch_size: 20,
        },
      });
      useSessionStore.getState().setActiveSession(res.session.id);
      navigate(`/revise/${res.session.id}`);
    } catch (err) {
      pushToast({
        title: "Unable to start session",
        description: err instanceof Error ? err.message : undefined,
        variant: "error",
      });
    } finally {
      setLaunchingScope(false);
    }
  };

  // Server-authoritative randomized interval submission with strict reveal-before-clear
  const handleRate = useCallback(
    (rating: SrsRating) => {
      if (!activeCard || !session) return;
      const card = activeCard;
      const interaction = useSessionStore.getState().interactions[card.id];
      const revealed =
        card.type === "mcq"
          ? interaction?.mcqState === "resolved"
          : Boolean(interaction?.qaRevealed);
      if (!revealed) return;

      const store = useSessionStore.getState();
      const clientEventId = makeClientEventId();
      const rolledOpts = activeScheduleOptions ?? scheduleMap[card.id];
      const intervalSec =
        rolledOpts?.[rating]?.seconds ??
        (rating === "again" ? 45 : rating === "hard" ? 420 : rating === "medium" ? 64800 : 345600);
      const intervalLabel = rolledOpts?.[rating]?.label ?? formatIntervalSeconds(intervalSec);
      const nextDueIso = new Date(Date.now() + intervalSec * 1000).toISOString();
      const shouldRequeue = rating === "again" || rating === "hard";

      // Immediate feedback pill displaying exact scheduled duration
      showFeedbackPill(
        shouldRequeue
          ? `Rescheduled in ${intervalLabel}`
          : `Next review in ${intervalLabel}`,
      );

      store.setLastCardDirection(shouldRequeue ? "loop" : "next");
      store.resetInteraction(card.id);

      const updatedCard: QuestionOut = {
        ...card,
        srs: {
          next_due_at: nextDueIso,
          last_rating: rating,
          times_practiced: card.srs.times_practiced + 1,
          last_practiced_at: new Date().toISOString(),
          last_interval_seconds: intervalSec,
          is_practiced: true,
        },
      };

      if (shouldRequeue) {
        delete fallbackScheduleRef.current[card.id];
        store.scheduleRequeue({
          questionId: card.id,
          requeueAtMs: Date.now() + intervalSec * 1000,
          rating,
        });
        setBuffer((prev) => [...prev.filter((q) => q.id !== card.id), updatedCard]);
      } else {
        store.removeRequeue(card.id);
        setBuffer((prev) => prev.filter((q) => q.id !== card.id));
        setSession((prev) =>
          prev
            ? {
                ...prev,
                completed_count: prev.completed_count + 1,
                remaining_count: Math.max(0, prev.remaining_count - 1),
              }
            : prev,
        );
      }

      store.enqueueReview({
        clientEventId,
        sessionId: session.id,
        questionId: card.id,
        rating,
        createdAt: new Date().toISOString(),
      });

      apiFetch<ReviewResponse>(`/sessions/${session.id}/review`, {
        method: "POST",
        body: {
          question_id: card.id,
          rating,
          client_event_id: clientEventId,
          revealed: true,
        },
      })
        .then((res) => {
          useSessionStore.getState().removePendingReview(clientEventId);
          setSession(res.session);
          if (res.next_schedule_options) {
            setScheduleMap((prev) => ({
              ...prev,
              [card.id]: res.next_schedule_options!,
            }));
          }
          if (res.interval_label && res.interval_label !== intervalLabel) {
            showFeedbackPill(
              res.requeued
                ? `Rescheduled in ${res.interval_label}`
                : `Next review in ${res.interval_label}`,
            );
          }
          if (res.folder_deltas.length > 0) {
            patchFolderAndDashboardDeltas(queryClient, res.folder_deltas, {
              directFolderId: card.folder_id,
              reviewedDelta: res.idempotent_replay ? 0 : 1,
            });
          }
        })
        .catch(() => {
          pushToast({
            title: "Saved offline",
            description: "Will sync automatically when you're back online.",
            variant: "warning",
          });
        });
    },
    [activeCard, activeScheduleOptions, session, scheduleMap, pushToast, queryClient, showFeedbackPill],
  );

  // Scope Picker view when visiting `/revise` without `:sessionId`
  if (!sessionId) {
    const folders = foldersData?.folders ?? [];
    return (
      <div className="mx-auto w-full max-w-3xl space-y-6 p-4 sm:p-6 lg:p-8">
        <SeoHead
          title="Start Revision — Memoriq"
          description="Choose a folder, random deck, or all due cards to start studying."
          noIndex
        />
        <div>
          <h1 className="font-display text-2xl font-extrabold tracking-tight sm:text-3xl">
            Start a Revision Session
          </h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Your progress saves automatically so you can refresh or return anytime without losing a card.
          </p>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <button
            type="button"
            disabled={launchingScope}
            onClick={() => void startNewSession("all")}
            className="surface-card flex flex-col items-start gap-3 p-6 text-left transition hover:border-indigo-400/60 disabled:opacity-60"
          >
            <span className="inline-flex h-11 w-11 items-center justify-center rounded-2xl bg-[var(--brand-soft)] text-[var(--brand)]">
              <Play className="h-5 w-5" aria-hidden="true" />
            </span>
            <div>
              <h2 className="text-base font-bold">Revise All Due</h2>
              <p className="mt-1 text-xs text-[var(--text-secondary)]">
                Continuous shuffled queue across every folder until every card is cleared.
              </p>
            </div>
          </button>

          <button
            type="button"
            disabled={launchingScope}
            onClick={() => void startNewSession("random_folder")}
            className="surface-card flex flex-col items-start gap-3 p-6 text-left transition hover:border-indigo-400/60 disabled:opacity-60"
          >
            <span className="inline-flex h-11 w-11 items-center justify-center rounded-2xl bg-violet-500/12 text-violet-600 dark:text-violet-300">
              <Shuffle className="h-5 w-5" aria-hidden="true" />
            </span>
            <div>
              <h2 className="text-base font-bold">Revise Random Folder</h2>
              <p className="mt-1 text-xs text-[var(--text-secondary)]">
                Jump into a random folder with due cards for focused recall.
              </p>
            </div>
          </button>
        </div>

        <div className="surface-card space-y-4 p-6">
          <h2 className="text-base font-bold">Specific Folder</h2>
          <select
            value={selectedScopeFolder}
            onChange={(e) => setSelectedScopeFolder(e.target.value)}
            aria-label="Select folder to revise"
            className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 text-sm"
          >
            <option value="">Choose a folder…</option>
            {folders.map((f) => (
              <option key={f.id} value={f.id}>
                {f.breadcrumb} ({f.stats.subtree_due} due)
              </option>
            ))}
          </select>
          <label className="inline-flex min-h-[40px] cursor-pointer items-center gap-2 text-sm text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={includeSubfolders}
              onChange={(e) => setIncludeSubfolders(e.target.checked)}
              className="h-4 w-4 accent-indigo-600"
            />
            Include nested subfolders
          </label>
          <div>
            <button
              type="button"
              disabled={!selectedScopeFolder || launchingScope}
              onClick={() => void startNewSession("folder")}
              className="touch-target inline-flex items-center gap-2 rounded-xl bg-[var(--brand)] px-5 py-2.5 text-sm font-bold text-white hover:bg-[var(--brand-hover)] disabled:opacity-50"
            >
              <Play className="h-4 w-4" aria-hidden="true" />
              Launch Folder Session
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="mx-auto flex min-h-[calc(100dvh-7rem)] w-full max-w-3xl items-center p-4 sm:p-6">
        <CardSkeleton />
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="mx-auto max-w-xl p-6 text-center">
        <div role="alert" className="surface-card space-y-4 p-8">
          <p className="text-sm font-semibold text-rose-600">{loadError}</p>
          <Link
            to="/revise"
            className="touch-target inline-flex items-center gap-2 rounded-xl bg-[var(--brand)] px-5 py-2.5 text-sm font-bold text-white"
          >
            Back to scope selector
          </Link>
        </div>
      </div>
    );
  }

  const cardInteraction = activeCard ? interactions[activeCard.id] : undefined;
  const isCardResolved = activeCard
    ? activeCard.type === "mcq"
      ? cardInteraction?.mcqState === "resolved"
      : Boolean(cardInteraction?.qaRevealed)
    : false;

  const progressTotal = Math.max(1, session?.total_initial_count ?? 1);
  const progressDone = Math.min(progressTotal, session?.completed_count ?? 0);
  const progressPct = Math.round((progressDone / progressTotal) * 100);
  const remainingTotal = Math.max(buffer.length, session?.remaining_count ?? 0);

  return (
    <ErrorBoundary fallbackTitle="Revision player encountered an error">
      <div className="mx-auto flex min-h-[calc(100dvh-8.5rem)] w-full max-w-3xl flex-col gap-5 p-4 sm:p-6 lg:min-h-[calc(100dvh-2rem)] lg:py-8">
        <SeoHead
          title="Active Revision — Memoriq"
          description="Focused spaced-repetition revision player."
          noIndex
        />

        {/* Top Session Progress Chrome */}
        <div className="flex flex-col gap-3">
          <div className="flex items-center justify-between gap-2">
            <Link
              to="/dashboard"
              className="touch-target inline-flex items-center gap-1.5 rounded-xl px-2 text-xs font-bold text-[var(--text-secondary)] hover:bg-[var(--bg-muted)] hover:text-[var(--text-primary)]"
            >
              <ArrowLeft className="h-4 w-4" aria-hidden="true" />
              Dashboard
            </Link>

            <div className="flex items-center gap-2 text-xs font-semibold tabular-nums">
              {(!isOnline || pendingCount > 0) && (
                <span className="inline-flex items-center gap-1 rounded-lg bg-amber-500/15 px-2 py-1 text-amber-800 dark:text-amber-200">
                  <WifiOff className="h-3.5 w-3.5" aria-hidden="true" />
                  {pendingCount > 0 ? `${pendingCount} syncing` : "Offline"}
                </span>
              )}
              <span className="text-[var(--text-muted)]">
                {progressDone}/{progressTotal} cleared · {remainingTotal} remaining
              </span>
            </div>
          </div>

          <div
            className="h-2 overflow-hidden rounded-full bg-[var(--bg-muted)]"
            role="progressbar"
            aria-valuenow={progressPct}
            aria-valuemin={0}
            aria-valuemax={100}
          >
            <div
              className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-emerald-500 transition-all duration-300"
              style={{ width: `${progressPct}%` }}
            />
          </div>

          {/* Immediate Non-Blocking Reschedule Feedback Pill */}
          <div className="flex min-h-[28px] items-center justify-center">
            <AnimatePresence mode="wait">
              {feedbackPill && (
                <m.div
                  key={feedbackPill.key}
                  data-testid="srs-feedback-pill"
                  initial={{ opacity: 0, y: -6, scale: 0.96 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: -6, scale: 0.96 }}
                  transition={{ duration: 0.18 }}
                  className="inline-flex items-center gap-1.5 rounded-full border border-indigo-400/35 bg-[var(--brand-soft)] px-3.5 py-1 text-xs font-bold text-[var(--brand-text)]"
                >
                  <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                  {feedbackPill.text}
                </m.div>
              )}
            </AnimatePresence>
          </div>
        </div>

        {/* Session Complete Screen — strictly only when 0 remaining cards */}
        {isComplete && (
          <m.div
            initial={{ opacity: 0, scale: 0.96 }}
            animate={{ opacity: 1, scale: 1 }}
            className="surface-elevated my-auto space-y-5 p-8 text-center"
            data-testid="session-complete"
          >
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-emerald-500/12 text-emerald-600 dark:text-emerald-400">
              <CheckCircle2 className="h-8 w-8" />
            </div>
            <div>
              <h1 className="font-display text-2xl font-extrabold">Session Complete!</h1>
              <p className="mt-1.5 text-sm text-[var(--text-secondary)]">
                Every card in this session has been revealed and cleared ({session?.completed_count ?? 0} total).
              </p>
            </div>
            <div className="flex flex-wrap justify-center gap-3 pt-2">
              <Link
                to="/dashboard"
                className="touch-target inline-flex items-center justify-center rounded-xl bg-[var(--brand)] px-6 py-2.5 text-sm font-bold text-white"
              >
                Back to Dashboard
              </Link>
              <Link
                to="/revise"
                className="touch-target inline-flex items-center justify-center rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-5 py-2.5 text-sm font-semibold hover:bg-[var(--bg-muted)]"
              >
                Start another session
              </Link>
            </div>
          </m.div>
        )}

        {/* Waiting on short-interval requeued card (30s–1m / 5m–10m) */}
        {!isComplete && !activeCard && nextWaitingEntry && (
          <div
            className="surface-card my-auto space-y-4 p-8 text-center"
            data-testid="requeue-wait-panel"
          >
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-amber-500/15 text-amber-600 dark:text-amber-300">
              <Clock className="h-6 w-6" />
            </div>
            <div>
              <h1 className="font-display text-xl font-extrabold">
                Due soon — next card waiting
              </h1>
              <p className="mt-1 text-sm text-[var(--text-secondary)]">
                Your next {nextWaitingEntry.rating} card comes back in{" "}
                <strong className="font-mono tabular-nums">
                  {formatDurationCompact(nextWaitingEntry.requeueAtMs - nowMs)}
                </strong>
                . Keep going until every card is cleared!
              </p>
            </div>
            <div className="flex flex-wrap justify-center gap-3">
              <button
                type="button"
                data-testid="review-now-btn"
                onClick={() => useSessionStore.getState().removeRequeue(nextWaitingEntry.questionId)}
                className="touch-target rounded-xl bg-[var(--brand)] px-5 py-2.5 text-sm font-bold text-white hover:bg-[var(--brand-hover)]"
              >
                Due soon — Review now
              </button>
            </div>
          </div>
        )}

        {/* Active Study Card with Directional Deck Stack Transitions */}
        {!isComplete && activeCard && (
          <div className="flex flex-1 flex-col justify-center gap-5">
            <AnimatePresence mode="popLayout" initial={false}>
              <m.div
                key={activeCard.id}
                initial={{ opacity: 0, scale: 0.96, y: 18 }}
                animate={{ opacity: 1, scale: 1, y: 0 }}
                exit={
                  lastDirection === "loop"
                    ? { opacity: 0, scale: 0.88, y: 36, transition: { duration: 0.24 } }
                    : { opacity: 0, x: -48, rotate: -2, transition: { duration: 0.22 } }
                }
                transition={{ type: "spring", stiffness: 320, damping: 28 }}
                className="w-full"
              >
                {activeCard.type === "mcq" ? (
                  <McqQuestionCard
                    question={activeCard}
                    state={cardInteraction?.mcqState ?? "unanswered"}
                    selectedOptionId={cardInteraction?.selectedOptionId ?? null}
                    wrongOptionIds={cardInteraction?.wrongOptionIds ?? []}
                    disableHotkeys={aiEnabled && aiOpen}
                    onStateChange={(patch) =>
                      useSessionStore.getState().setInteraction(activeCard.id, patch)
                    }
                    onAskWhyWrong={
                      aiEnabled
                        ? (optId) => {
                            setAiInitialReq({
                              mode: "why_wrong",
                              selectedOptionId: optId,
                              nonce: Date.now(),
                            });
                            setAiOpen(true);
                          }
                        : undefined
                    }
                  />
                ) : (
                  <QaFlashcard
                    question={activeCard}
                    isFlipped={Boolean(cardInteraction?.qaFlipped)}
                    disableHotkeys={aiEnabled && aiOpen}
                    onFlip={() => {
                      const nextFlipped = !cardInteraction?.qaFlipped;
                      useSessionStore.getState().setInteraction(activeCard.id, {
                        qaFlipped: nextFlipped,
                        qaRevealed: cardInteraction?.qaRevealed || nextFlipped,
                      });
                    }}
                  />
                )}
              </m.div>
            </AnimatePresence>

            {/* Strict reveal-before-clear: SRS rating buttons appear ONLY after reveal */}
            {isCardResolved && (
              <div className="pb-16 lg:pb-0">
                <SrsRatingBar
                  scheduleOptions={activeScheduleOptions}
                  onRate={handleRate}
                  disableHotkeys={aiEnabled && aiOpen}
                />
              </div>
            )}
          </div>
        )}

        {/* Floating AI Bubble Overlay + Full-Screen Detailed Reader (only when AI key is configured) */}
        {aiEnabled && activeCard && (
          <AiCompanionBubble
            open={aiOpen}
            onOpenChange={setAiOpen}
            question={activeCard}
            selectedOptionId={cardInteraction?.selectedOptionId ?? null}
            initialRequest={aiInitialReq}
            showFloatingTrigger
          />
        )}
      </div>
    </ErrorBoundary>
  );
}
