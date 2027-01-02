import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { m } from "motion/react";
import { CheckCircle2, FolderInput, Image as ImageIcon, Search, Sparkles } from "lucide-react";
import { SeoHead } from "../components/seo/SeoHead";
import { MoveToFolderDialog } from "../components/common/MoveToFolderDialog";
import { AiCompanionBubble } from "../components/study/AiCompanionBubble";
import { useAiEnabled, useFoldersQuery, useQuestionsQuery } from "../hooks/useQueries";
import { apiFetch } from "../lib/apiClient";
import { patchFolderAndDashboardDeltas } from "../lib/cachePatch";
import { stripImageMarkdown } from "../lib/images";
import { formatExactDueDate, formatIntervalSeconds, formatRelativeDue } from "../lib/srs";
import { useUiStore } from "../stores/uiStore";
import type { QuestionMutationResponse, QuestionOut } from "../types/api";

const RATING_BADGE: Record<string, string> = {
  again: "bg-rose-500/12 text-rose-700 dark:text-rose-200",
  hard: "bg-amber-500/12 text-amber-700 dark:text-amber-200",
  medium: "bg-sky-500/12 text-sky-700 dark:text-sky-200",
  easy: "bg-emerald-500/12 text-emerald-700 dark:text-emerald-200",
};

export default function PracticedPage() {
  const [search, setSearch] = useState("");
  const [ratingFilter, setRatingFilter] = useState<"" | "again" | "hard" | "medium" | "easy">("");
  const [typeFilter, setTypeFilter] = useState<"" | "mcq" | "qa">("");
  const [folderId, setFolderId] = useState("");
  const [page, setPage] = useState(1);
  const queryClient = useQueryClient();
  const pushToast = useUiStore((s) => s.pushToast);
  const [aiQuestion, setAiQuestion] = useState<QuestionOut | null>(null);
  const [moveTarget, setMoveTarget] = useState<QuestionOut | null>(null);
  const [busyMove, setBusyMove] = useState(false);
  const [moveError, setMoveError] = useState<string | null>(null);

  const handleMoveCardConfirm = async (destinationId: string | null) => {
    if (!moveTarget || !destinationId) return;
    setBusyMove(true);
    setMoveError(null);
    try {
      const res = await apiFetch<QuestionMutationResponse>(`/questions/${moveTarget.id}`, {
        method: "PATCH",
        body: { folder_id: destinationId },
      });
      patchFolderAndDashboardDeltas(queryClient, res.folder_deltas);
      void queryClient.invalidateQueries({ queryKey: ["folders"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      void queryClient.invalidateQueries({ queryKey: ["questions"] });
      const destFolder = foldersData?.folders.find((f) => f.id === destinationId);
      setMoveTarget(null);
      pushToast({
        title: "Card moved",
        description: destFolder ? `Moved to ${destFolder.breadcrumb}.` : undefined,
        variant: "success",
        action: { label: "Open Folder", to: `/folders/${destinationId}` },
      });
    } catch (err) {
      setMoveError(err instanceof Error ? err.message : "Could not move card.");
    } finally {
      setBusyMove(false);
    }
  };

  const { data: foldersData } = useFoldersQuery();
  const aiEnabled = useAiEnabled();
  const { data, isLoading } = useQuestionsQuery({
    practicedOnly: true,
    search,
    lastRating: ratingFilter,
    type: typeFilter,
    folderId: folderId || undefined,
    includeSubfolders: Boolean(folderId),
    page,
    pageSize: 20,
  });

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 p-4 sm:p-6 lg:p-8">
      <SeoHead
        title="Practiced Cards — Memoriq"
        description="Browse and filter practiced flashcards with last ratings and next due countdowns."
        noIndex
      />

      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-extrabold tracking-tight sm:text-3xl">
            Practiced Questions
          </h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            {data ? `${data.total} practiced card${data.total === 1 ? "" : "s"} tracked.` : "Loading history…"}
          </p>
        </div>
      </div>

      {/* Filters */}
      <div className="surface-card grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]" />
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search cards…"
            aria-label="Search practiced cards"
            className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] pr-3 pl-9 text-sm focus:border-[var(--brand)] focus:outline-none"
          />
        </div>

        <select
          value={ratingFilter}
          onChange={(e) => {
            setRatingFilter(e.target.value as "" | "again" | "hard" | "medium" | "easy");
            setPage(1);
          }}
          aria-label="Filter by last rating"
          className="min-h-[44px] rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
        >
          <option value="">All ratings</option>
          <option value="again">Again</option>
          <option value="hard">Hard</option>
          <option value="medium">Medium</option>
          <option value="easy">Easy</option>
        </select>

        <select
          value={typeFilter}
          onChange={(e) => {
            setTypeFilter(e.target.value as "" | "mcq" | "qa");
            setPage(1);
          }}
          aria-label="Filter by question type"
          className="min-h-[44px] rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
        >
          <option value="">All types</option>
          <option value="mcq">MCQ</option>
          <option value="qa">Q/A</option>
        </select>

        <select
          value={folderId}
          onChange={(e) => {
            setFolderId(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by folder"
          className="min-h-[44px] rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
        >
          <option value="">All folders</option>
          {(foldersData?.folders ?? []).map((f) => (
            <option key={f.id} value={f.id}>
              {f.breadcrumb}
            </option>
          ))}
        </select>
      </div>

      {/* Results */}
      {isLoading ? (
        <div className="surface-card h-56 animate-pulse" />
      ) : !data || data.items.length === 0 ? (
        <div className="surface-card p-10 text-center">
          <CheckCircle2 className="mx-auto mb-2 h-8 w-8 text-[var(--text-muted)]" />
          <p className="text-sm font-semibold">No practiced cards match these filters</p>
        </div>
      ) : (
        <div className="space-y-2.5">
          {data.items.map((q) => (
            <div
              key={q.id}
              className="surface-card flex flex-col justify-between gap-3 p-4 sm:flex-row sm:items-center"
            >
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex flex-wrap items-center gap-2 text-[11px]">
                  <span className="rounded bg-[var(--brand-soft)] px-2 py-0.5 font-bold text-[var(--brand-text)] uppercase">
                    {q.type}
                  </span>
                  {q.srs.last_rating && (
                    <span
                      className={`rounded px-2 py-0.5 font-bold capitalize ${RATING_BADGE[q.srs.last_rating] ?? ""}`}
                    >
                      {q.srs.last_rating}
                    </span>
                  )}
                  <span className="font-semibold text-[var(--text-muted)] tabular-nums">
                    Next: {formatRelativeDue(q.srs.next_due_at)} ({formatExactDueDate(q.srs.next_due_at)})
                  </span>
                  {q.srs.last_interval_seconds && (
                    <span className="rounded bg-[var(--bg-muted)] px-1.5 py-0.5 font-semibold text-[var(--text-secondary)] tabular-nums">
                      Interval: {formatIntervalSeconds(q.srs.last_interval_seconds)}
                    </span>
                  )}
                  <span className="text-[var(--text-muted)] tabular-nums">
                    Reviewed {q.srs.times_practiced}×
                  </span>
                </div>
                <p className="text-sm font-semibold text-[var(--text-primary)]">
                  {stripImageMarkdown(q.type === "mcq" ? q.question_text : q.front) || "Image card"}
                </p>
                {(q.image_ids?.length ?? 0) > 0 && (
                  <span className="inline-flex items-center gap-1 rounded bg-indigo-500/10 px-1.5 py-0.5 text-[10px] font-bold text-indigo-700 dark:text-indigo-200">
                    <ImageIcon className="h-3 w-3" aria-hidden="true" />
                    {q.image_ids!.length} {q.image_ids!.length === 1 ? "image" : "images"}
                  </span>
                )}
                {q.folder_breadcrumb && (
                  <p className="truncate text-xs text-[var(--text-muted)]">
                    {q.folder_breadcrumb}
                  </p>
                )}
              </div>

              <div className="flex shrink-0 items-center justify-end gap-1.5">
                {aiEnabled && (
                  <m.button
                    type="button"
                    whileHover={{ scale: 1.04 }}
                    whileTap={{ scale: 0.96 }}
                    onClick={() => setAiQuestion(q)}
                    className="min-h-[40px] inline-flex shrink-0 items-center justify-center gap-1.5 rounded-xl border border-indigo-400/40 bg-indigo-500/10 px-3.5 text-xs font-bold text-indigo-700 hover:bg-indigo-500/20 dark:text-indigo-200"
                  >
                    <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                    AI Notes
                  </m.button>
                )}
                <m.button
                  type="button"
                  whileHover={{ scale: 1.08 }}
                  whileTap={{ scale: 0.92 }}
                  title="Move card to folder"
                  aria-label="Move card to folder"
                  onClick={() => {
                    setMoveError(null);
                    setMoveTarget(q);
                  }}
                  className="touch-target inline-flex items-center justify-center rounded-xl text-[var(--text-muted)] transition hover:bg-[var(--brand-soft)] hover:text-[var(--brand)] focus-visible:outline-2 focus-visible:outline-[var(--brand)]"
                >
                  <FolderInput className="h-4 w-4" aria-hidden="true" />
                </m.button>
              </div>
            </div>
          ))}

          {data.total_pages > 1 && (
            <div className="flex items-center justify-between pt-2 text-xs font-semibold">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
                className="touch-target rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 disabled:opacity-40"
              >
                Previous
              </button>
              <span className="text-[var(--text-muted)] tabular-nums">
                Page {data.page} of {data.total_pages}
              </span>
              <button
                type="button"
                disabled={page >= data.total_pages}
                onClick={() => setPage((p) => p + 1)}
                className="touch-target rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 disabled:opacity-40"
              >
                Next
              </button>
            </div>
          )}
        </div>
      )}

      <MoveToFolderDialog
        open={Boolean(moveTarget)}
        mode="cards"
        itemLabel={
          moveTarget
            ? (moveTarget.type === "mcq" ? moveTarget.question_text : moveTarget.front) || "1 card"
            : ""
        }
        folders={foldersData?.folders ?? []}
        currentFolderId={moveTarget?.folder_id ?? null}
        loading={busyMove}
        error={moveError}
        onConfirm={(destId) => void handleMoveCardConfirm(destId)}
        onCancel={() => {
          setMoveTarget(null);
          setMoveError(null);
        }}
      />

      {aiEnabled && aiQuestion && (
        <AiCompanionBubble
          open={Boolean(aiQuestion)}
          onOpenChange={(next) => {
            if (!next) setAiQuestion(null);
          }}
          question={aiQuestion}
        />
      )}
    </div>
  );
}
