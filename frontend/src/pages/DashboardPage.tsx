import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAutoAnimate } from "@formkit/auto-animate/react";
import {
  ArrowRight,
  CheckCircle2,
  Clock,
  Folder,
  Play,
  PlusSquare,
  Shuffle,
  Sparkles,
  Zap,
} from "lucide-react";
import { SeoHead } from "../components/seo/SeoHead";
import { PageSkeleton } from "../components/common/Skeletons";
import { useDashboardQuery } from "../hooks/useQueries";
import { apiFetch } from "../lib/apiClient";
import { useSessionStore } from "../stores/sessionStore";
import { useUiStore } from "../stores/uiStore";
import { stripImageMarkdown } from "../lib/images";
import { formatExactDueDate, formatIntervalSeconds, formatRelativeDue } from "../lib/srs";
import type { SessionHydratedResponse } from "../types/api";

export default function DashboardPage() {
  const navigate = useNavigate();
  const pushToast = useUiStore((s) => s.pushToast);
  const { data, isLoading, isError, error } = useDashboardQuery();
  const [startingScope, setStartingScope] = useState<string | null>(null);
  const [foldersRef] = useAutoAnimate<HTMLDivElement>();

  const startSession = async (scope: "all" | "random_folder" | "folder", folderId?: string) => {
    setStartingScope(folderId ?? scope);
    try {
      const res = await apiFetch<SessionHydratedResponse>("/sessions", {
        method: "POST",
        body: {
          scope,
          target_folder_id: folderId ?? null,
          include_subfolders: true,
          resume_existing: scope !== "random_folder",
          batch_size: 20,
        },
      });
      useSessionStore.getState().setActiveSession(res.session.id);
      navigate(`/revise/${res.session.id}`);
    } catch (err) {
      pushToast({
        title: "Could not start revision session",
        description: err instanceof Error ? err.message : undefined,
        variant: "error",
      });
    } finally {
      setStartingScope(null);
    }
  };

  if (isLoading) return <PageSkeleton />;
  if (isError || !data) {
    return (
      <div className="mx-auto max-w-4xl p-6">
        <div role="alert" className="surface-card p-6 text-sm text-rose-600">
          Failed to load dashboard: {error instanceof Error ? error.message : "Unknown error"}
        </div>
      </div>
    );
  }

  const statCards = [
    {
      label: "Due Now",
      value: data.due_now,
      icon: Clock,
      accent: "text-indigo-600 dark:text-indigo-400",
      bg: "bg-indigo-500/10",
    },
    {
      label: "Practiced",
      value: data.practiced_count,
      icon: CheckCircle2,
      accent: "text-emerald-600 dark:text-emerald-400",
      bg: "bg-emerald-500/10",
    },
    {
      label: "Reviewed Today",
      value: data.reviewed_today,
      icon: Zap,
      accent: "text-amber-600 dark:text-amber-400",
      bg: "bg-amber-500/10",
    },
    {
      label: "Total Cards",
      value: data.total_questions,
      icon: Sparkles,
      accent: "text-violet-600 dark:text-violet-400",
      bg: "bg-violet-500/10",
    },
  ];

  const rb = data.rating_breakdown;
  const ratedTotal = Math.max(1, rb.again + rb.hard + rb.medium + rb.easy);

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 p-4 sm:p-6 lg:p-8">
      <SeoHead
        title="Dashboard — Memoriq"
        description="Your daily spaced-repetition queue, practiced cards, and folder mastery statistics."
        noIndex
      />

      {/* Header + Quick Launch Actions */}
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <h1 className="font-display text-2xl font-extrabold tracking-tight sm:text-3xl">
            Study Dashboard
          </h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            {data.due_now > 0
              ? `${data.due_now} card${data.due_now === 1 ? "" : "s"} ready in your dynamic revision queue.`
              : "You’re all caught up! Practice any folder or generate new cards."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            disabled={startingScope !== null || data.total_questions === 0}
            onClick={() => void startSession("all")}
            className="touch-target inline-flex items-center gap-2 rounded-xl bg-[var(--brand)] px-5 py-2.5 text-sm font-bold text-white shadow-sm transition hover:bg-[var(--brand-hover)] disabled:opacity-50"
          >
            <Play className="h-4 w-4" aria-hidden="true" />
            {startingScope === "all" ? "Launching…" : "Revise All Due"}
          </button>
          <button
            type="button"
            disabled={startingScope !== null || data.total_questions === 0}
            onClick={() => void startSession("random_folder")}
            className="touch-target inline-flex items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2.5 text-sm font-semibold text-[var(--text-primary)] transition hover:bg-[var(--bg-muted)] disabled:opacity-50"
          >
            <Shuffle className="h-4 w-4" aria-hidden="true" />
            {startingScope === "random_folder" ? "Picking…" : "Random Folder"}
          </button>
        </div>
      </div>

      {/* Resume Active Session Banner */}
      {data.active_session && data.active_session.remaining_count > 0 && (
        <div className="surface-elevated flex flex-col justify-between gap-4 border-indigo-400/40 bg-gradient-to-r from-indigo-500/10 via-[var(--bg-surface)] to-violet-500/10 p-5 sm:flex-row sm:items-center">
          <div>
            <span className="inline-flex items-center rounded-lg bg-[var(--brand-soft)] px-2.5 py-0.5 text-[11px] font-bold text-[var(--brand-text)] uppercase">
              Active Session Saved
            </span>
            <h2 className="mt-1.5 text-base font-bold text-[var(--text-primary)]">
              {data.active_session.scope === "all"
                ? "All Folders Queue"
                : data.active_session.target_folder_name || "Folder Session"}
            </h2>
            <p className="text-xs text-[var(--text-secondary)]">
              {data.active_session.completed_count} cleared ·{" "}
              {data.active_session.remaining_count} remaining in your saved queue
            </p>
          </div>
          <Link
            to={`/revise/${data.active_session.id}`}
            className="touch-target inline-flex items-center justify-center gap-2 rounded-xl bg-[var(--brand)] px-5 py-2.5 text-sm font-bold text-white hover:bg-[var(--brand-hover)]"
          >
            Resume Session
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Link>
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
        {statCards.map(({ label, value, icon: Icon, accent, bg }) => (
          <div key={label} className="surface-card p-4 sm:p-5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-[var(--text-muted)]">{label}</span>
              <span className={`inline-flex h-8 w-8 items-center justify-center rounded-xl ${bg} ${accent}`}>
                <Icon className="h-4 w-4" aria-hidden="true" />
              </span>
            </div>
            <p className="mt-2 font-display text-2xl font-extrabold tabular-nums sm:text-3xl">
              {value}
            </p>
          </div>
        ))}
      </div>

      {/* Main Split: Dynamic Due Preview + Rating Distribution */}
      <div className="grid gap-6 lg:grid-cols-12">
        <section className="surface-card min-w-0 p-5 lg:col-span-7 sm:p-6">
          <div className="mb-4 flex items-center justify-between gap-2">
            <h2 className="text-base font-bold text-[var(--text-primary)]">
              Dynamic Due Queue Preview
            </h2>
            <Link
              to="/practiced"
              className="text-xs font-semibold text-[var(--brand)] hover:underline"
            >
              View practiced ({data.practiced_count})
            </Link>
          </div>
          {data.due_preview.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-[var(--border-strong)] p-8 text-center">
              <CheckCircle2 className="mx-auto mb-2 h-7 w-7 text-emerald-500" />
              <p className="text-sm font-semibold">No cards overdue right now</p>
              <Link
                to="/create"
                className="mt-3 inline-flex items-center gap-1.5 text-xs font-bold text-[var(--brand)] hover:underline"
              >
                <PlusSquare className="h-4 w-4" />
                Add new cards
              </Link>
            </div>
          ) : (
            <ul className="space-y-2.5">
              {data.due_preview.slice(0, 6).map((q) => (
                <li
                  key={q.id}
                  className="flex items-start justify-between gap-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 py-3"
                >
                  <div className="min-w-0 flex-1">
                    <div className="mb-1 flex flex-wrap items-center gap-1.5">
                      <span className="rounded bg-[var(--brand-soft)] px-1.5 py-0.5 text-[10px] font-bold text-[var(--brand-text)] uppercase">
                        {q.type}
                      </span>
                      {q.folder_breadcrumb && (
                        <span className="truncate text-[11px] text-[var(--text-muted)]">
                          {q.folder_breadcrumb}
                        </span>
                      )}
                    </div>
                    <p className="truncate text-sm font-medium text-[var(--text-primary)]">
                      {stripImageMarkdown(q.type === "mcq" ? q.question_text : q.front) || "Image card"}
                    </p>
                    <p className="mt-0.5 text-[11px] text-[var(--text-muted)] tabular-nums">
                      {formatRelativeDue(q.srs.next_due_at)}
                      {q.srs.last_interval_seconds
                        ? ` · Last interval: ${formatIntervalSeconds(q.srs.last_interval_seconds)}`
                        : ""}
                      {" · "}
                      {formatExactDueDate(q.srs.next_due_at)}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => void startSession("folder", q.folder_id)}
                    className="min-h-[36px] shrink-0 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-xs font-semibold text-[var(--text-primary)] hover:bg-[var(--bg-muted)]"
                  >
                    Study
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="surface-card min-w-0 p-5 lg:col-span-5 sm:p-6">
          <h2 className="mb-4 text-base font-bold text-[var(--text-primary)]">
            Retention Breakdown
          </h2>
          <div className="space-y-3.5">
            {[
              { label: "Easy", count: rb.easy, color: "bg-emerald-500" },
              { label: "Medium", count: rb.medium, color: "bg-sky-500" },
              { label: "Hard", count: rb.hard, color: "bg-amber-500" },
              { label: "Again", count: rb.again, color: "bg-rose-500" },
            ].map((row) => (
              <div key={row.label} className="space-y-1">
                <div className="flex justify-between text-xs font-semibold">
                  <span className="text-[var(--text-secondary)]">{row.label}</span>
                  <span className="tabular-nums text-[var(--text-primary)]">{row.count}</span>
                </div>
                <div className="h-2.5 overflow-hidden rounded-full bg-[var(--bg-muted)]">
                  <div
                    className={`h-full rounded-full transition-all duration-300 ${row.color}`}
                    style={{ width: `${Math.round((row.count / ratedTotal) * 100)}%` }}
                  />
                </div>
              </div>
            ))}
            <p className="pt-2 text-xs text-[var(--text-muted)]">
              Unrated new cards: <strong className="tabular-nums">{rb.unrated}</strong>
            </p>
          </div>
        </section>
      </div>

      {/* Root Folders Grid */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-bold text-[var(--text-primary)]">
            Your Root Folders ({data.root_folders.length})
          </h2>
          <Link to="/folders" className="text-xs font-semibold text-[var(--brand)] hover:underline">
            Manage hierarchy
          </Link>
        </div>

        <div ref={foldersRef} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {data.root_folders.map((folder) => (
            <div
              key={folder.id}
              className="surface-card min-w-0 flex flex-col justify-between gap-4 p-5 transition hover:border-indigo-400/50"
            >
              <Link to={`/folders/${folder.id}`} className="group block space-y-1">
                <div className="flex items-center gap-2.5">
                  <span
                    className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[var(--bg-muted)]"
                    style={{ color: folder.color || "var(--brand)" }}
                  >
                    <Folder className="h-4.5 w-4.5" aria-hidden="true" />
                  </span>
                  <h3 className="truncate font-bold text-[var(--text-primary)] group-hover:text-[var(--brand)]">
                    {folder.name}
                  </h3>
                </div>
              </Link>
              <div className="flex items-center justify-between gap-2 text-xs">
                <div className="flex flex-wrap gap-2 tabular-nums">
                  <span className="rounded-lg bg-indigo-500/12 px-2 py-1 font-bold text-indigo-700 dark:text-indigo-200">
                    {folder.stats.subtree_due} due
                  </span>
                  <span className="rounded-lg bg-emerald-500/12 px-2 py-1 font-bold text-emerald-700 dark:text-emerald-200">
                    {folder.stats.subtree_practiced} done
                  </span>
                  <span className="rounded-lg bg-[var(--bg-muted)] px-2 py-1 font-semibold text-[var(--text-muted)]">
                    {folder.stats.subtree_total} total
                  </span>
                </div>
                <button
                  type="button"
                  disabled={folder.stats.subtree_total === 0 || startingScope !== null}
                  onClick={() => void startSession("folder", folder.id)}
                  className="min-h-[36px] rounded-lg bg-[var(--brand-soft)] px-3 font-bold text-[var(--brand-text)] hover:bg-indigo-500/20 disabled:opacity-40"
                >
                  Revise
                </button>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
