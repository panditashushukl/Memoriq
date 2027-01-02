import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useAutoAnimate } from "@formkit/auto-animate/react";
import { Check, Plus, Trash2 } from "lucide-react";
import { BlankText } from "../study/BlankText";
import { ImageFieldToolbar, handlePasteImageIntoField } from "../common/ImageFieldToolbar";
import { apiFetch } from "../../lib/apiClient";
import { patchFolderAndDashboardDeltas } from "../../lib/cachePatch";
import { useUiStore } from "../../stores/uiStore";
import type { FolderOut, QuestionMutationResponse, QuestionType } from "../../types/api";

interface OptionDraft {
  uid: string;
  text: string;
  is_correct: boolean;
  explanation: string;
}

const makeOpt = (isCorrect = false): OptionDraft => ({
  uid: `opt_${Math.random().toString(36).slice(2, 9)}`,
  text: "",
  is_correct: isCorrect,
  explanation: "",
});

export function ManualQuestionForm({
  folders,
  defaultFolderId,
}: {
  folders: FolderOut[];
  defaultFolderId: string;
}) {
  const queryClient = useQueryClient();
  const pushToast = useUiStore((s) => s.pushToast);
  const [optionsRef] = useAutoAnimate<HTMLDivElement>();

  const [folderId, setFolderId] = useState(defaultFolderId);
  const [qType, setQType] = useState<QuestionType>("mcq");
  const [questionText, setQuestionText] = useState("");
  const [options, setOptions] = useState<OptionDraft[]>([
    makeOpt(true),
    makeOpt(false),
    makeOpt(false),
    makeOpt(false),
  ]);
  const [front, setFront] = useState("");
  const [back, setBack] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const selectedFolder = folderId || folders[0]?.id || "";
  const correctOpt = options.find((o) => o.is_correct);

  const setCorrect = (uid: string) => {
    setOptions((prev) => prev.map((o) => ({ ...o, is_correct: o.uid === uid })));
  };

  const addOption = () => {
    if (options.length >= 6) return;
    setOptions((prev) => [...prev, makeOpt(false)]);
  };

  const removeOption = (uid: string) => {
    if (options.length <= 2) return;
    setOptions((prev) => {
      const next = prev.filter((o) => o.uid !== uid);
      if (!next.some((o) => o.is_correct)) {
        next[0] = { ...next[0], is_correct: true };
      }
      return next;
    });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (!selectedFolder) {
      setErrorMsg("Please create or select a target folder first.");
      return;
    }

    const payload =
      qType === "mcq"
        ? {
            type: "mcq" as const,
            folder_id: selectedFolder,
            question_text: questionText.trim(),
            options: options.map((o) => ({
              text: o.text.trim(),
              is_correct: o.is_correct,
              explanation: o.explanation.trim() || null,
            })),
          }
        : {
            type: "qa" as const,
            folder_id: selectedFolder,
            front: front.trim(),
            back: back.trim(),
          };

    if (qType === "mcq") {
      if (!payload.question_text) return setErrorMsg("Question stem is required.");
      if (payload.options!.some((o) => !o.text)) {
        return setErrorMsg("All MCQ option texts must be non-empty.");
      }
      if (payload.options!.filter((o) => o.is_correct).length !== 1) {
        return setErrorMsg("Mark strictly one option as correct.");
      }
    } else if (!payload.front || !payload.back) {
      return setErrorMsg("Both Front (Question) and Back (Answer) are required.");
    }

    setSubmitting(true);
    try {
      const res = await apiFetch<QuestionMutationResponse>("/questions", {
        method: "POST",
        body: payload,
      });
      patchFolderAndDashboardDeltas(queryClient, res.folder_deltas, {
        directFolderId: selectedFolder,
      });
      void queryClient.invalidateQueries({ queryKey: ["questions"] });
      pushToast({ title: "Card created & queued for review", variant: "success" });
      if (qType === "mcq") {
        setQuestionText("");
        setOptions([makeOpt(true), makeOpt(false), makeOpt(false), makeOpt(false)]);
      } else {
        setFront("");
        setBack("");
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save card.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-5">
      {/* Folder + Type Toggle */}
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
            {folders.length === 0 && <option value="">No folders yet</option>}
            {folders.map((f) => (
              <option key={f.id} value={f.id}>
                {f.breadcrumb}
              </option>
            ))}
          </select>
        </label>

        <div className="space-y-1.5">
          <span className="block text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
            Question Type
          </span>
          <div className="grid grid-cols-2 gap-1.5 rounded-xl bg-[var(--bg-muted)] p-1">
            {(["mcq", "qa"] as QuestionType[]).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setQType(t)}
                className={`min-h-[38px] rounded-lg text-sm font-semibold transition ${
                  qType === t
                    ? "bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-xs"
                    : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                }`}
              >
                {t === "mcq" ? "MCQ (2–6)" : "Q/A Flashcard"}
              </button>
            ))}
          </div>
        </div>
      </div>

      {qType === "mcq" ? (
        <>
          <div className="space-y-1.5">
            <label className="block space-y-1.5">
              <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
                Question Stem{" "}
                <span className="font-normal normal-case text-[var(--text-muted)]">
                  (use <code>___</code> for fill-in-the-blank, or paste/attach images)
                </span>
              </span>
              <textarea
                rows={3}
                value={questionText}
                onChange={(e) => setQuestionText(e.target.value)}
                onPaste={(e) =>
                  void handlePasteImageIntoField(e, questionText, setQuestionText, setErrorMsg)
                }
                placeholder="e.g. HTTP status ___ indicates a new resource was created."
                className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 py-3 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--brand)] focus:outline-none"
              />
            </label>
            <ImageFieldToolbar
              value={questionText}
              onChange={setQuestionText}
              label="question stem image"
              onError={setErrorMsg}
            />
          </div>

          {questionText.includes("___") && (
            <div className="rounded-xl border border-indigo-400/30 bg-indigo-500/6 p-3.5">
              <span className="mb-1 block text-[11px] font-bold tracking-wider text-indigo-700 uppercase dark:text-indigo-300">
                Live Fill-in-the-Blank Preview
              </span>
              <p className="text-sm font-medium text-[var(--text-primary)]">
                <BlankText text={questionText} revealedAnswer={correctOpt?.text || null} />
              </p>
            </div>
          )}

          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
                Options ({options.length}/6)
              </span>
              <button
                type="button"
                disabled={options.length >= 6}
                onClick={addOption}
                className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-[var(--border-subtle)] px-3 text-xs font-semibold text-[var(--text-primary)] hover:bg-[var(--bg-muted)] disabled:opacity-40"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                Add option
              </button>
            </div>

            <div ref={optionsRef} className="space-y-3">
              {options.map((opt, idx) => (
                <div
                  key={opt.uid}
                  className={`rounded-2xl border p-3.5 transition ${
                    opt.is_correct
                      ? "border-emerald-500/50 bg-emerald-500/6"
                      : "border-[var(--border-subtle)] bg-[var(--bg-canvas)]"
                  }`}
                >
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setCorrect(opt.uid)}
                      aria-label={`Mark option ${String.fromCharCode(65 + idx)} as correct`}
                      aria-pressed={opt.is_correct}
                      className={`touch-target inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border text-xs font-bold transition ${
                        opt.is_correct
                          ? "border-emerald-600 bg-emerald-600 text-white"
                          : "border-[var(--border-strong)] bg-[var(--bg-surface)] text-[var(--text-muted)] hover:border-emerald-500"
                      }`}
                    >
                      {opt.is_correct ? (
                        <Check className="h-4 w-4" aria-hidden="true" />
                      ) : (
                        String.fromCharCode(65 + idx)
                      )}
                    </button>
                    <input
                      type="text"
                      value={opt.text}
                      onChange={(e) =>
                        setOptions((prev) =>
                          prev.map((o) => (o.uid === opt.uid ? { ...o, text: e.target.value } : o)),
                        )
                      }
                      onPaste={(e) =>
                        void handlePasteImageIntoField(
                          e,
                          opt.text,
                          (nextVal) =>
                            setOptions((prev) =>
                              prev.map((o) => (o.uid === opt.uid ? { ...o, text: nextVal } : o)),
                            ),
                          setErrorMsg,
                        )
                      }
                      placeholder={`Option ${String.fromCharCode(65 + idx)} text`}
                      className="min-h-[44px] flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--brand)] focus:outline-none"
                    />
                    <button
                      type="button"
                      disabled={options.length <= 2}
                      onClick={() => removeOption(opt.uid)}
                      aria-label={`Remove option ${String.fromCharCode(65 + idx)}`}
                      className="touch-target inline-flex items-center justify-center rounded-xl text-[var(--text-muted)] hover:bg-rose-500/10 hover:text-rose-600 disabled:opacity-30"
                    >
                      <Trash2 className="h-4 w-4" aria-hidden="true" />
                    </button>
                  </div>
                  <div className="mt-2">
                    <ImageFieldToolbar
                      compact
                      value={opt.text}
                      label={`option ${String.fromCharCode(65 + idx)} image`}
                      onChange={(nextVal) =>
                        setOptions((prev) =>
                          prev.map((o) => (o.uid === opt.uid ? { ...o, text: nextVal } : o)),
                        )
                      }
                      onError={setErrorMsg}
                    />
                  </div>
                  <input
                    type="text"
                    value={opt.explanation}
                    onChange={(e) =>
                      setOptions((prev) =>
                        prev.map((o) =>
                          o.uid === opt.uid ? { ...o, explanation: e.target.value } : o,
                        ),
                      )
                    }
                    placeholder="Optional explanation (leave empty to hide completely on reveal)"
                    className="mt-2.5 min-h-[40px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--brand)] focus:outline-none"
                  />
                </div>
              ))}
            </div>
          </div>
        </>
      ) : (
        <div className="space-y-4">
          <div className="space-y-1.5">
            <label className="block space-y-1.5">
              <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
                Front (Question)
              </span>
              <textarea
                rows={3}
                value={front}
                onChange={(e) => setFront(e.target.value)}
                onPaste={(e) => void handlePasteImageIntoField(e, front, setFront, setErrorMsg)}
                placeholder="What HTTP status code indicates a resource was created?"
                className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 py-3 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--brand)] focus:outline-none"
              />
            </label>
            <ImageFieldToolbar
              value={front}
              onChange={setFront}
              label="front image"
              onError={setErrorMsg}
            />
          </div>
          <div className="space-y-1.5">
            <label className="block space-y-1.5">
              <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
                Back (Answer)
              </span>
              <textarea
                rows={4}
                value={back}
                onChange={(e) => setBack(e.target.value)}
                onPaste={(e) => void handlePasteImageIntoField(e, back, setBack, setErrorMsg)}
                placeholder="201 Created"
                className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 py-3 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--brand)] focus:outline-none"
              />
            </label>
            <ImageFieldToolbar
              value={back}
              onChange={setBack}
              label="back image"
              onError={setErrorMsg}
            />
          </div>
        </div>
      )}

      {errorMsg && (
        <p role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-sm text-rose-700 dark:text-rose-200">
          {errorMsg}
        </p>
      )}

      <button
        type="submit"
        disabled={submitting || !selectedFolder}
        className="touch-target inline-flex w-full items-center justify-center rounded-xl bg-[var(--brand)] px-6 py-3 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)] disabled:opacity-50 sm:w-auto"
      >
        {submitting ? "Saving card…" : "Save Card to Folder"}
      </button>
    </form>
  );
}
