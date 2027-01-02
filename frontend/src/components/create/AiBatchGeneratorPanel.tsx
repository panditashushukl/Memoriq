import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Check,
  Loader2,
  Save,
  Sparkles,
  Trash2,
} from "lucide-react";
import { ImageFieldToolbar } from "../common/ImageFieldToolbar";
import { BlankText } from "../study/BlankText";
import { apiFetch } from "../../lib/apiClient";
import { patchFolderAndDashboardDeltas } from "../../lib/cachePatch";
import { useUiStore } from "../../stores/uiStore";
import type {
  AiJobOut,
  BulkCreateResponse,
  DraftQuestion,
  FolderOut,
} from "../../types/api";

export function AiBatchGeneratorPanel({
  folders,
  defaultFolderId,
}: {
  folders: FolderOut[];
  defaultFolderId: string;
}) {
  const [params, setParams] = useSearchParams();
  const queryClient = useQueryClient();
  const pushToast = useUiStore((s) => s.pushToast);

  const jobIdParam = params.get("jobId");

  const [folderId, setFolderId] = useState(defaultFolderId);
  const [sourceType, setSourceType] = useState<"topic" | "notes" | "raw_text">("topic");
  const [sourceContent, setSourceContent] = useState("");
  const [count, setCount] = useState(12);
  const [questionType, setQuestionType] = useState<"mcq" | "qa" | "mixed">("mixed");
  const [difficulty, setDifficulty] = useState<"easy" | "medium" | "hard" | "mixed">("mixed");
  const [mcqOptionCount, setMcqOptionCount] = useState(4);
  const [includeExplanations, setIncludeExplanations] = useState(true);
  const [includeFillInBlank, setIncludeFillInBlank] = useState(true);

  const [activeJob, setActiveJob] = useState<AiJobOut | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<DraftQuestion[] | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [draftFolderBreadcrumb, setDraftFolderBreadcrumb] = useState("");

  const selectedFolder = folderId || folders[0]?.id || "";
  const isJobActive = activeJob?.status === "queued" || activeJob?.status === "running";

  // Load a specific job from URL `?jobId=` (e.g., clicked "View Questions" from toast/Notifications)
  useEffect(() => {
    if (!jobIdParam) return;
    let cancelled = false;
    apiFetch<AiJobOut>(`/ai/jobs/${jobIdParam}`)
      .then((job) => {
        if (cancelled) return;
        setActiveJob(job);
        setFolderId(job.folder_id);
        setDraftFolderBreadcrumb(job.folder_breadcrumb);
        if (job.status === "completed") {
          setDrafts(job.questions);
          setWarnings(job.warnings);
          setErrorMsg(null);
        } else if (job.status === "failed") {
          setErrorMsg(job.error_message || "We couldn't finish creating your study set.");
        }
      })
      .catch(() => {
        if (!cancelled) setErrorMsg("That study set could not be found.");
      });
    return () => {
      cancelled = true;
    };
  }, [jobIdParam]);

  // Listen to real-time SSE job stage events from useNotificationStream
  useEffect(() => {
    if (!activeJob || !isJobActive) return;

    const onJobEvent = (e: Event) => {
      const detail = (e as CustomEvent<{
        job_id: string;
        status: AiJobOut["status"];
        stage_message: string;
        progress_step: number;
        total_steps: number;
        valid_count: number;
      }>).detail;
      if (detail.job_id !== activeJob.id) return;

      setActiveJob((prev) =>
        prev
          ? {
              ...prev,
              status: detail.status,
              stage_message: detail.stage_message,
              progress_step: detail.progress_step,
              total_steps: detail.total_steps,
              valid_count: detail.valid_count,
            }
          : prev,
      );

      if (detail.status === "completed" || detail.status === "failed") {
        apiFetch<AiJobOut>(`/ai/jobs/${activeJob.id}`)
          .then((full) => {
            setActiveJob(full);
            if (full.status === "completed") {
              setDrafts(full.questions);
              setWarnings(full.warnings);
              setDraftFolderBreadcrumb(full.folder_breadcrumb);
            } else {
              setErrorMsg(full.error_message || "We couldn't finish creating your study set.");
            }
          })
          .catch(() => {
            // fallback poll handles it
          });
      }
    };

    window.addEventListener("memoriq:ai-job", onJobEvent);
    const poll = window.setInterval(() => {
      apiFetch<AiJobOut>(`/ai/jobs/${activeJob.id}`)
        .then((full) => {
          setActiveJob(full);
          if (full.status === "completed") {
            setDrafts(full.questions);
            setWarnings(full.warnings);
            setDraftFolderBreadcrumb(full.folder_breadcrumb);
          } else if (full.status === "failed") {
            setErrorMsg(full.error_message || "We couldn't finish creating your study set.");
          }
        })
        .catch(() => {
          // ignore transient poll hiccup
        });
    }, 3000);

    return () => {
      window.removeEventListener("memoriq:ai-job", onJobEvent);
      window.clearInterval(poll);
    };
  }, [activeJob, isJobActive]);

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setDrafts(null);
    setWarnings([]);

    if (!selectedFolder) {
      setErrorMsg("Please create or select a target folder first.");
      return;
    }
    if (sourceContent.trim().length < 3) {
      setErrorMsg("Enter a topic or paste study notes (at least 3 characters).");
      return;
    }

    setSubmitting(true);
    try {
      const job = await apiFetch<AiJobOut>("/ai/questions/generate-async", {
        method: "POST",
        body: {
          folder_id: selectedFolder,
          source_type: sourceType,
          source_content: sourceContent.trim(),
          count,
          question_type: questionType,
          difficulty,
          mcq_option_count: mcqOptionCount,
          include_explanations: includeExplanations,
          include_fill_in_blank: includeFillInBlank,
        },
      });
      setActiveJob(job);
      setDraftFolderBreadcrumb(job.folder_breadcrumb);
      const sp = new URLSearchParams(params);
      sp.set("jobId", job.id);
      setParams(sp, { replace: true });
      pushToast({
        title: "Creating your study set",
        description: "You can keep studying — we'll notify you as soon as it's ready.",
        variant: "info",
      });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Couldn't start generation right now.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSaveAll = async () => {
    if (!drafts || drafts.length === 0 || !selectedFolder) return;
    setSaving(true);
    setErrorMsg(null);
    try {
      const res = await apiFetch<BulkCreateResponse>("/questions/bulk", {
        method: "POST",
        body: {
          folder_id: selectedFolder,
          questions: drafts,
        },
      });
      patchFolderAndDashboardDeltas(queryClient, res.folder_deltas, {
        directFolderId: selectedFolder,
      });
      void queryClient.invalidateQueries({ queryKey: ["questions"] });
      if (activeJob) {
        void apiFetch(`/ai/jobs/${activeJob.id}`, { method: "DELETE" }).catch(() => undefined);
      }
      pushToast({
        title: `Saved ${res.inserted_count} card(s) to folder`,
        variant: "success",
      });
      setDrafts(null);
      setActiveJob(null);
      setWarnings([]);
      setSourceContent("");
      const sp = new URLSearchParams(params);
      sp.delete("jobId");
      setParams(sp, { replace: true });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Couldn't save cards right now.");
    } finally {
      setSaving(false);
    }
  };

  const updateDraft = (index: number, patch: Partial<DraftQuestion>) => {
    setDrafts((prev) =>
      prev ? prev.map((item, i) => (i === index ? { ...item, ...patch } : item)) : prev,
    );
  };

  const removeDraft = (index: number) => {
    setDrafts((prev) => (prev ? prev.filter((_, i) => i !== index) : prev));
  };

  const progressPct = activeJob
    ? Math.min(100, Math.round((activeJob.progress_step / Math.max(1, activeJob.total_steps)) * 100))
    : 0;

  return (
    <div className="space-y-6">
      <form onSubmit={handleGenerate} className="space-y-5">
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block space-y-1.5">
            <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              Target Folder
            </span>
            <select
              value={selectedFolder}
              onChange={(e) => setFolderId(e.target.value)}
              className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 text-sm text-[var(--text-primary)] focus:border-[var(--brand)] focus:outline-none"
            >
              {folders.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.breadcrumb}
                </option>
              ))}
            </select>
          </label>

          <label className="block space-y-1.5">
            <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              Source Format
            </span>
            <select
              value={sourceType}
              onChange={(e) =>
                setSourceType(e.target.value as "topic" | "notes" | "raw_text")
              }
              className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 text-sm text-[var(--text-primary)] focus:border-[var(--brand)] focus:outline-none"
            >
              <option value="topic">Topic Name</option>
              <option value="notes">Study Notes</option>
              <option value="raw_text">Reference Text</option>
            </select>
          </label>
        </div>

        <label className="block space-y-1.5">
          <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
            Topic or Study Notes
          </span>
          <textarea
            rows={5}
            value={sourceContent}
            onChange={(e) => setSourceContent(e.target.value)}
            placeholder="e.g. CAP Theorem, database indexing basics, or paste lecture notes..."
            className="w-full rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--brand)] focus:outline-none"
          />
        </label>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <label className="block space-y-1.5">
            <span className="flex items-center justify-between text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              <span>Batch Size</span>
              <span className="rounded bg-[var(--brand-soft)] px-2 py-0.5 text-[var(--brand-text)] tabular-nums">
                {count} {count === 1 ? "card" : "cards"}
              </span>
            </span>
            <input
              type="range"
              min={0}
              max={20}
              value={count}
              onChange={(e) => setCount(Number(e.target.value))}
              className="mt-2 w-full accent-indigo-600"
            />
          </label>

          <label className="block space-y-1.5">
            <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              Card Mix
            </span>
            <select
              value={questionType}
              onChange={(e) =>
                setQuestionType(e.target.value as "mcq" | "qa" | "mixed")
              }
              className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            >
              <option value="mixed">Mixed (MCQ + Q/A)</option>
              <option value="mcq">MCQ Only</option>
              <option value="qa">Q/A Only</option>
            </select>
          </label>

          <label className="block space-y-1.5">
            <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              Difficulty
            </span>
            <select
              value={difficulty}
              onChange={(e) =>
                setDifficulty(
                  e.target.value as "easy" | "medium" | "hard" | "mixed",
                )
              }
              className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            >
              <option value="mixed">Mixed</option>
              <option value="easy">Easy</option>
              <option value="medium">Medium</option>
              <option value="hard">Hard</option>
            </select>
          </label>

          <label className="block space-y-1.5">
            <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              MCQ Options
            </span>
            <select
              value={mcqOptionCount}
              onChange={(e) => setMcqOptionCount(Number(e.target.value))}
              className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            >
              {[2, 3, 4, 5, 6].map((n) => (
                <option key={n} value={n}>
                  {n} options
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="flex flex-wrap gap-4">
          <label className="inline-flex min-h-[44px] cursor-pointer items-center gap-2.5 text-sm text-[var(--text-primary)]">
            <input
              type="checkbox"
              checked={includeExplanations}
              onChange={(e) => setIncludeExplanations(e.target.checked)}
              className="h-4 w-4 rounded accent-indigo-600"
            />
            Include per-option explanations
          </label>
          <label className="inline-flex min-h-[44px] cursor-pointer items-center gap-2.5 text-sm text-[var(--text-primary)]">
            <input
              type="checkbox"
              checked={includeFillInBlank}
              onChange={(e) => setIncludeFillInBlank(e.target.checked)}
              className="h-4 w-4 rounded accent-indigo-600"
            />
            Include fill-in-the-blank prompts
          </label>
        </div>

        {errorMsg && (
          <p role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-700 dark:text-rose-200">
            {errorMsg}
          </p>
        )}

        {/* Live Friendly AI Progress Banner */}
        {isJobActive && activeJob && (
          <div
            data-testid="ai-job-progress"
            className="space-y-2.5 rounded-2xl border border-indigo-400/40 bg-indigo-500/8 p-4"
          >
            <div className="flex items-center gap-2.5 text-sm font-semibold text-indigo-800 dark:text-indigo-200">
              <Loader2 className="h-4 w-4 animate-spin shrink-0" />
              <span>{activeJob.stage_message}</span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-indigo-500/15">
              <div
                className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-violet-500 transition-all duration-500"
                style={{ width: `${Math.max(12, progressPct)}%` }}
              />
            </div>
            <p className="text-xs text-[var(--text-muted)]">
              Feel free to switch pages — this keeps running in the background and we&apos;ll notify you when your cards are ready.
            </p>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="submit"
            disabled={submitting || isJobActive || !selectedFolder || count === 0}
            className="touch-target inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-6 py-3 text-sm font-bold text-white shadow-sm transition hover:brightness-110 disabled:opacity-60"
          >
            {submitting || isJobActive ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Sparkles className="h-4 w-4" aria-hidden="true" />
            )}
            {submitting
              ? "Starting…"
              : isJobActive
                ? "Working on your study set…"
                : `Generate ${count} Draft ${count === 1 ? "Card" : "Cards"}`}
          </button>
          <span className="text-xs text-[var(--text-muted)]">
            {count === 0
              ? "Choose at least 1 card (up to 20) to generate."
              : "Review and edit every card before saving to your folder."}
          </span>
        </div>
      </form>

      {/* Editable Draft Preview */}
      {drafts && (
        <div
          className="space-y-4 border-t border-[var(--border-subtle)] pt-6"
          data-testid="ai-draft-preview"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-base font-bold text-[var(--text-primary)]">
                Review Draft Set ({drafts.length} cards)
              </h3>
              {draftFolderBreadcrumb && (
                <p className="text-xs text-[var(--text-muted)]">
                  Target folder: {draftFolderBreadcrumb}
                </p>
              )}
            </div>
            <button
              type="button"
              disabled={saving || drafts.length === 0}
              onClick={() => void handleSaveAll()}
              className="touch-target inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-5 py-2.5 text-sm font-bold text-white transition hover:bg-emerald-700 disabled:opacity-50"
            >
              <Save className="h-4 w-4" aria-hidden="true" />
              {saving ? "Saving…" : `Save All ${drafts.length} to Folder`}
            </button>
          </div>

          {warnings.length > 0 && (
            <div className="flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3.5 text-xs text-amber-800 dark:text-amber-200">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <div className="space-y-1">
                {warnings.map((w, i) => (
                  <p key={i}>{w}</p>
                ))}
              </div>
            </div>
          )}

          <div className="space-y-3">
            {drafts.map((card, idx) => (
              <div
                key={idx}
                className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4"
              >
                <div className="mb-2.5 flex items-center justify-between gap-2">
                  <span className="rounded-lg bg-[var(--brand-soft)] px-2 py-0.5 text-[11px] font-bold text-[var(--brand-text)] uppercase">
                    #{idx + 1} · {card.type}
                  </span>
                  <button
                    type="button"
                    onClick={() => removeDraft(idx)}
                    aria-label={`Remove draft card ${idx + 1}`}
                    className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-muted)] hover:bg-rose-500/10 hover:text-rose-600"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>

                {card.type === "mcq" ? (
                  <div className="space-y-2.5">
                    <input
                      type="text"
                      value={card.question_text ?? ""}
                      onChange={(e) =>
                        updateDraft(idx, { question_text: e.target.value })
                      }
                      className="min-h-[40px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-sm font-medium"
                    />
                    <ImageFieldToolbar
                      compact
                      value={card.question_text ?? ""}
                      label={`draft ${idx + 1} question image`}
                      onChange={(nextVal) =>
                        updateDraft(idx, { question_text: nextVal })
                      }
                      onError={setErrorMsg}
                    />
                    {(card.question_text ?? "").includes("/api/v1/images/") && (
                      <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2">
                        <BlankText text={card.question_text ?? ""} compactImages />
                        {card.image_attribution && (
                          <p className="mt-1 text-[10px] text-[var(--text-muted)]">
                            Image source: {card.image_attribution}
                          </p>
                        )}
                      </div>
                    )}
                    <div className="grid gap-2 sm:grid-cols-2">
                      {(card.options ?? []).map((opt, oi) => (
                        <div
                          key={oi}
                          className={`rounded-xl border p-2.5 text-xs ${
                            opt.is_correct
                              ? "border-emerald-500/40 bg-emerald-500/8"
                              : "border-[var(--border-subtle)] bg-[var(--bg-surface)]"
                          }`}
                        >
                          <div className="flex items-center gap-1.5 font-semibold">
                            {opt.is_correct && (
                              <Check className="h-3.5 w-3.5 text-emerald-600" />
                            )}
                            <span>{opt.text}</span>
                          </div>
                          {opt.explanation && (
                            <p className="mt-1 text-[11px] text-[var(--text-muted)]">
                              <BlankText text={opt.explanation} compactImages />
                            </p>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    <div className="grid gap-2 sm:grid-cols-2">
                      <div className="space-y-1.5">
                        <input
                          type="text"
                          value={card.front ?? ""}
                          onChange={(e) => updateDraft(idx, { front: e.target.value })}
                          className="min-h-[40px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-sm font-medium"
                        />
                        <ImageFieldToolbar
                          compact
                          value={card.front ?? ""}
                          label={`draft ${idx + 1} front image`}
                          onChange={(nextVal) => updateDraft(idx, { front: nextVal })}
                          onError={setErrorMsg}
                        />
                      </div>
                      <div className="space-y-1.5">
                        <input
                          type="text"
                          value={card.back ?? ""}
                          onChange={(e) => updateDraft(idx, { back: e.target.value })}
                          className="min-h-[40px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-sm"
                        />
                        <ImageFieldToolbar
                          compact
                          value={card.back ?? ""}
                          label={`draft ${idx + 1} back image`}
                          onChange={(nextVal) => updateDraft(idx, { back: nextVal })}
                          onError={setErrorMsg}
                        />
                      </div>
                    </div>
                    {card.image_attribution && (
                      <p className="text-[10px] text-[var(--text-muted)]">
                        Image source: {card.image_attribution}
                      </p>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
