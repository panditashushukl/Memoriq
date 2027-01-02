import { Suspense, lazy, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, m } from "motion/react";
import {
  Check,
  Copy,
  Loader2,
  Maximize2,
  Minimize2,
  Pin,
  PinOff,
  RefreshCw,
  Send,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { useQuestionAiNotesQuery } from "../../hooks/useQueries";
import { apiFetch, streamAiAssist } from "../../lib/apiClient";
import { useUiStore } from "../../stores/uiStore";
import type { AiNoteListResponse, AiNoteOut, AssistMode, QuestionOut } from "../../types/api";

const MarkdownRenderer = lazy(() => import("./MarkdownRenderer"));

const MODE_LABELS: Record<AssistMode, string> = {
  explain_deeper: "Explain Deeper",
  eli5_analogy: "Simple Analogy",
  why_wrong: "Why Wrong",
  mnemonic: "Mnemonic",
  practical_example: "Example",
  similar_practice: "Practice Variation",
  custom: "Custom",
};

const PRESETS: { mode: AssistMode; label: string; mcqOnly?: boolean }[] = [
  { mode: "explain_deeper", label: "Explain Deeper" },
  { mode: "eli5_analogy", label: "Simple Analogy" },
  { mode: "mnemonic", label: "Mnemonic" },
  { mode: "practical_example", label: "Example" },
  { mode: "why_wrong", label: "Why Wrong", mcqOnly: true },
  { mode: "similar_practice", label: "Practice Variation" },
];

interface AiCompanionBubbleProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  question: QuestionOut;
  selectedOptionId?: string | null;
  initialRequest?: { mode: AssistMode; selectedOptionId?: string | null; nonce: number } | null;
  showFloatingTrigger?: boolean;
}

export function AiCompanionBubble({
  open,
  onOpenChange,
  question,
  selectedOptionId,
  initialRequest,
  showFloatingTrigger = false,
}: AiCompanionBubbleProps) {
  const queryClient = useQueryClient();
  const pushToast = useUiStore((s) => s.pushToast);
  const { data: notesData } = useQuestionAiNotesQuery(question.id, open);

  const [expanded, setExpanded] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [statusMessage, setStatusMessage] = useState("Thinking through this card…");
  const [streamText, setStreamText] = useState("");
  const [streamMode, setStreamMode] = useState<AssistMode | null>(null);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [customPrompt, setCustomPrompt] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [lastArgs, setLastArgs] = useState<{
    mode: AssistMode;
    selectedOptionId?: string | null;
    userPrompt?: string;
  } | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const lastNonceRef = useRef<number>(-1);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  // Reset expand state when closed
  useEffect(() => {
    if (!open) setExpanded(false);
  }, [open]);

  const runAssist = async (
    mode: AssistMode,
    options?: { selectedOptId?: string | null; userPrompt?: string; forceRegenerate?: boolean },
  ) => {
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    setStreaming(true);
    setStatusMessage("Reading this card and preparing an explanation…");
    setStreamText("");
    setStreamMode(mode);
    setStreamError(null);
    setLastArgs({
      mode,
      selectedOptionId: options?.selectedOptId ?? selectedOptionId ?? null,
      userPrompt: options?.userPrompt,
    });

    await streamAiAssist(
      question.id,
      {
        mode,
        selected_option_id:
          mode === "why_wrong" ? options?.selectedOptId ?? selectedOptionId ?? null : null,
        user_prompt: mode === "custom" ? options?.userPrompt ?? null : null,
        force_regenerate: Boolean(options?.forceRegenerate),
      },
      {
        onStatus: (msg) => {
          if (msg) setStatusMessage(msg);
        },
        onChunk: (text) => setStreamText((prev) => prev + text),
        onDone: (payload) => {
          setStreaming(false);
          const note = payload.note as AiNoteOut | undefined;
          if (note) {
            queryClient.setQueryData<AiNoteListResponse>(
              ["question-ai-notes", question.id],
              (old) => {
                const existing = old?.notes ?? [];
                const filtered = existing.filter((n) => n.id !== note.id);
                return { notes: [note, ...filtered] };
              },
            );
          }
          setStreamText("");
          setStreamMode(null);
        },
        onError: (err) => {
          setStreaming(false);
          setStreamError(err.message || "Couldn't generate an explanation right now.");
        },
      },
      ctrl.signal,
    );
  };

  useEffect(() => {
    if (open && initialRequest && initialRequest.nonce !== lastNonceRef.current) {
      lastNonceRef.current = initialRequest.nonce;
      void runAssist(initialRequest.mode, {
        selectedOptId: initialRequest.selectedOptionId,
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initialRequest?.nonce]);

  const handleCopy = async (id: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      window.setTimeout(() => setCopiedId(null), 1800);
    } catch {
      pushToast({ title: "Couldn't copy text", variant: "error" });
    }
  };

  const handleTogglePin = async (note: AiNoteOut) => {
    try {
      const res = await apiFetch<{ note: AiNoteOut }>(
        `/ai/questions/${question.id}/notes/${note.id}/pin`,
        { method: "POST", body: { is_pinned: !note.is_pinned } },
      );
      queryClient.setQueryData<AiNoteListResponse>(
        ["question-ai-notes", question.id],
        (old) => ({
          notes: (old?.notes ?? [])
            .map((n) => (n.id === note.id ? res.note : n))
            .sort((a, b) => Number(b.is_pinned) - Number(a.is_pinned)),
        }),
      );
      pushToast({
        title: res.note.is_pinned ? "Pinned to card" : "Unpinned note",
        variant: "success",
      });
    } catch {
      pushToast({ title: "Couldn't update pin", variant: "error" });
    }
  };

  const handleDeleteNote = async (noteId: string) => {
    try {
      await apiFetch(`/ai/questions/${question.id}/notes/${noteId}`, {
        method: "DELETE",
      });
      queryClient.setQueryData<AiNoteListResponse>(
        ["question-ai-notes", question.id],
        (old) => ({ notes: (old?.notes ?? []).filter((n) => n.id !== noteId) }),
      );
    } catch {
      pushToast({ title: "Couldn't delete note", variant: "error" });
    }
  };

  const handleCustomSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const prompt = customPrompt.trim();
    if (!prompt || streaming) return;
    setCustomPrompt("");
    void runAssist("custom", { userPrompt: prompt });
  };

  const notes = notesData?.notes ?? [];
  const availablePresets = PRESETS.filter((p) => !p.mcqOnly || question.type === "mcq");
  const pinnedNotes = notes.filter((n) => n.is_pinned);
  const regularNotes = notes.filter((n) => !n.is_pinned);

  const renderMarkdown = (text: string) => (
    <Suspense fallback={<p className="whitespace-pre-wrap text-sm">{text}</p>}>
      <MarkdownRenderer content={text} expanded={expanded} />
    </Suspense>
  );

  const renderNoteCard = (note: AiNoteOut) => (
    <div
      key={note.id}
      data-testid={`ai-note-${note.id}`}
      className={`rounded-2xl border p-4 ${
        note.is_pinned
          ? "border-amber-400/50 bg-amber-500/6"
          : "border-[var(--border-subtle)] bg-[var(--bg-surface)]"
      }`}
    >
      <div className="mb-2.5 flex items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="rounded-lg bg-[var(--brand-soft)] px-2 py-0.5 text-[11px] font-bold text-[var(--brand-text)]">
            {MODE_LABELS[note.mode]}
          </span>
          {note.is_pinned && (
            <span className="rounded-lg bg-amber-500/20 px-2 py-0.5 text-[10px] font-bold text-amber-800 dark:text-amber-200">
              Pinned
            </span>
          )}
        </div>
        <div className="flex items-center gap-0.5">
          <button
            type="button"
            onClick={() => void handleCopy(note.id, note.content)}
            aria-label="Copy explanation"
            title="Copy"
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-muted)] hover:text-[var(--text-primary)]"
          >
            {copiedId === note.id ? (
              <Check className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
            ) : (
              <Copy className="h-3.5 w-3.5" aria-hidden="true" />
            )}
          </button>
          <button
            type="button"
            onClick={() => void handleTogglePin(note)}
            aria-label={note.is_pinned ? "Unpin note" : "Pin note to card"}
            title={note.is_pinned ? "Unpin note" : "Pin to card"}
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-muted)] hover:text-[var(--text-primary)]"
          >
            {note.is_pinned ? (
              <PinOff className="h-4 w-4" aria-hidden="true" />
            ) : (
              <Pin className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
          <button
            type="button"
            onClick={() =>
              void runAssist(note.mode, {
                selectedOptId: note.selected_option_id,
                userPrompt: note.user_prompt ?? undefined,
                forceRegenerate: true,
              })
            }
            aria-label="Try a fresh explanation"
            title="Regenerate"
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-muted)] hover:text-[var(--text-primary)]"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={() => void handleDeleteNote(note.id)}
            aria-label="Delete note"
            title="Delete"
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-muted)] hover:bg-rose-500/10 hover:text-rose-600"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>
      {note.user_prompt && (
        <p className="mb-2 rounded-lg bg-[var(--bg-muted)] px-2.5 py-1.5 text-xs font-medium text-[var(--text-secondary)]">
          “{note.user_prompt}”
        </p>
      )}
      {renderMarkdown(note.content)}
    </div>
  );

  return (
    <>
      {/* Tactile Floating AI Bubble Trigger — positioned cleanly above mobile nav & SRS bar */}
      {showFloatingTrigger && !open && (
        <m.button
          type="button"
          data-testid="open-ai-assist-btn"
          aria-label="Open Study Assistant"
          title="Ask Study Assistant"
          initial={{ scale: 0.85, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          whileHover={{ scale: 1.06 }}
          whileTap={{ scale: 0.94 }}
          onClick={() => onOpenChange(true)}
          className="fixed right-4 bottom-20 z-40 inline-flex h-13 w-13 items-center justify-center rounded-full bg-gradient-to-br from-indigo-600 to-violet-600 text-white shadow-[0_10px_30px_-6px_rgba(79,70,229,0.55)] ring-2 ring-white/40 transition lg:right-6 lg:bottom-6 dark:ring-slate-900/60"
        >
          <Sparkles className="h-5.5 w-5.5" aria-hidden="true" />
        </m.button>
      )}

      <AnimatePresence>
        {open && (
          <>
            {/* Backdrop only in Full-Screen Expanded Reader mode so bubble keeps card visible */}
            {expanded && (
              <m.div
                key="ai-expanded-backdrop"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                onClick={() => setExpanded(false)}
                className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-xs"
              />
            )}

            <m.aside
              key="ai-bubble-surface"
              role="dialog"
              aria-modal={expanded}
              aria-label="Study Assistant"
              data-testid={expanded ? "ai-fullscreen-reader" : "ai-bubble-overlay"}
              initial={{ opacity: 0, scale: 0.92, y: 20 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.92, y: 18 }}
              transition={{ type: "spring", stiffness: 360, damping: 30 }}
              className={
                expanded
                  ? "fixed inset-3 z-50 mx-auto flex max-w-4xl flex-col overflow-hidden rounded-3xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] shadow-2xl sm:inset-6"
                  : "fixed right-3 bottom-20 left-3 z-40 flex max-h-[68dvh] flex-col overflow-hidden rounded-3xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] shadow-2xl sm:left-auto sm:w-[400px] lg:right-6 lg:bottom-6 lg:max-h-[72dvh]"
              }
            >
              {/* Header */}
              <div className="flex shrink-0 items-center justify-between border-b border-[var(--border-subtle)] px-4 py-3.5 sm:px-5">
                <div className="flex min-w-0 items-center gap-2.5">
                  <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 text-white">
                    <Sparkles className="h-4.5 w-4.5" aria-hidden="true" />
                  </span>
                  <div className="min-w-0">
                    <h2 className="truncate font-display text-sm font-bold text-[var(--text-primary)]">
                      Study Assistant
                    </h2>
                    <p className="truncate text-[11px] text-[var(--text-muted)]">
                      {expanded ? "Full-screen reading view" : "Quick card helper"}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    data-testid="ai-expand-toggle"
                    onClick={() => setExpanded((e) => !e)}
                    aria-label={expanded ? "Collapse to compact overlay" : "Expand to full-screen view"}
                    title={expanded ? "Exit full screen" : "Expand to full screen"}
                    className="inline-flex h-9 w-9 items-center justify-center rounded-xl text-[var(--text-muted)] transition hover:bg-[var(--bg-muted)] hover:text-[var(--text-primary)]"
                  >
                    {expanded ? (
                      <Minimize2 className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <Maximize2 className="h-4 w-4" aria-hidden="true" />
                    )}
                  </button>
                  <button
                    type="button"
                    onClick={() => onOpenChange(false)}
                    aria-label="Close Study Assistant"
                    title="Close"
                    className="inline-flex h-9 w-9 items-center justify-center rounded-xl text-[var(--text-muted)] transition hover:bg-[var(--bg-muted)] hover:text-[var(--text-primary)]"
                  >
                    <X className="h-4.5 w-4.5" aria-hidden="true" />
                  </button>
                </div>
              </div>

              {/* Quick-action chips */}
              <div className="flex shrink-0 flex-wrap gap-1.5 border-b border-[var(--border-subtle)] px-4 py-2.5 sm:px-5">
                {availablePresets.map(({ mode, label }) => (
                  <button
                    key={mode}
                    type="button"
                    disabled={streaming}
                    onClick={() =>
                      void runAssist(mode, {
                        selectedOptId: mode === "why_wrong" ? selectedOptionId : null,
                      })
                    }
                    className="min-h-[34px] rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-muted)]/60 px-2.5 py-1 text-xs font-semibold text-[var(--text-primary)] transition hover:border-[var(--brand)] hover:bg-[var(--brand-soft)] hover:text-[var(--brand-text)] disabled:opacity-50"
                  >
                    {label}
                  </button>
                ))}
              </div>

              {/* Body */}
              <div className="thin-scroll min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4 sm:px-6">
                {expanded && (
                  <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-4 py-3 text-xs text-[var(--text-secondary)]">
                    <span className="font-bold text-[var(--text-primary)]">Current card: </span>
                    {question.type === "mcq" ? question.question_text : question.front}
                  </div>
                )}

                {streamError && (
                  <div
                    role="alert"
                    className="rounded-2xl border border-rose-500/30 bg-rose-500/10 p-3.5 text-xs font-medium text-rose-800 dark:text-rose-200"
                  >
                    <p>{streamError}</p>
                    {lastArgs && (
                      <button
                        type="button"
                        onClick={() =>
                          void runAssist(lastArgs.mode, {
                            selectedOptId: lastArgs.selectedOptionId,
                            userPrompt: lastArgs.userPrompt,
                            forceRegenerate: true,
                          })
                        }
                        className="mt-2 inline-flex items-center gap-1.5 rounded-lg border border-rose-500/30 px-2.5 py-1 font-semibold hover:bg-rose-500/10"
                      >
                        <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                        Try again
                      </button>
                    )}
                  </div>
                )}

                {(streaming || streamText) && (
                  <div className="rounded-2xl border border-indigo-400/40 bg-indigo-500/6 p-4">
                    <div className="mb-2 flex items-center justify-between gap-2 text-[11px] font-semibold text-indigo-700 dark:text-indigo-200">
                      <span className="flex items-center gap-1.5">
                        {streaming && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                        {streamMode ? MODE_LABELS[streamMode] : "Study Assistant"}
                      </span>
                      {streamText && (
                        <button
                          type="button"
                          onClick={() => void handleCopy("streaming", streamText)}
                          aria-label="Copy response"
                          className="inline-flex h-7 w-7 items-center justify-center rounded-lg hover:bg-indigo-500/10"
                        >
                          {copiedId === "streaming" ? (
                            <Check className="h-3.5 w-3.5 text-emerald-600" />
                          ) : (
                            <Copy className="h-3.5 w-3.5" />
                          )}
                        </button>
                      )}
                    </div>
                    {streamText ? (
                      renderMarkdown(streamText)
                    ) : (
                      <p className="text-xs text-[var(--text-secondary)]">{statusMessage}</p>
                    )}
                  </div>
                )}

                {notes.length === 0 && !streaming && !streamText && !streamError && (
                  <div className="rounded-2xl border border-dashed border-[var(--border-strong)] p-6 text-center">
                    <Sparkles className="mx-auto mb-2 h-6 w-6 text-[var(--brand)]" aria-hidden="true" />
                    <p className="text-sm font-semibold text-[var(--text-primary)]">
                      Ask anything about this card
                    </p>
                    <p className="mt-1 text-xs text-[var(--text-muted)]">
                      Tap a quick action above or ask a follow-up below. Pin helpful explanations to keep them handy.
                    </p>
                  </div>
                )}

                {expanded && pinnedNotes.length > 0 && (
                  <div className="space-y-2.5">
                    <h3 className="text-[11px] font-bold tracking-wider text-amber-700 uppercase dark:text-amber-300">
                      Pinned Notes ({pinnedNotes.length})
                    </h3>
                    {pinnedNotes.map(renderNoteCard)}
                  </div>
                )}

                {(expanded ? regularNotes : notes).length > 0 && (
                  <div className="space-y-2.5">
                    {expanded && pinnedNotes.length > 0 && (
                      <h3 className="text-[11px] font-bold tracking-wider text-[var(--text-muted)] uppercase">
                        Recent Explanations
                      </h3>
                    )}
                    {(expanded ? regularNotes : notes).map(renderNoteCard)}
                  </div>
                )}
              </div>

              {/* Follow-up Question Input */}
              <form
                onSubmit={handleCustomSubmit}
                className="flex shrink-0 items-center gap-2 border-t border-[var(--border-subtle)] px-4 py-3 sm:px-5"
              >
                <input
                  type="text"
                  value={customPrompt}
                  maxLength={500}
                  onChange={(e) => setCustomPrompt(e.target.value)}
                  placeholder="Ask a follow-up question…"
                  aria-label="Follow-up question"
                  className="min-h-[42px] flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--brand)] focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={streaming || !customPrompt.trim()}
                  aria-label="Send question"
                  className="inline-flex h-[42px] w-[42px] shrink-0 items-center justify-center rounded-xl bg-[var(--brand)] text-white transition hover:bg-[var(--brand-hover)] disabled:opacity-50"
                >
                  <Send className="h-4 w-4" aria-hidden="true" />
                </button>
              </form>
            </m.aside>
          </>
        )}
      </AnimatePresence>
    </>
  );
}
