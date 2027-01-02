import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, m } from "motion/react";
import { Check, Loader2, Plus, Trash2, X } from "lucide-react";
import { ImageFieldToolbar, handlePasteImageIntoField } from "./ImageFieldToolbar";
import { apiFetch } from "../../lib/apiClient";
import type { QuestionMutationResponse, QuestionOut } from "../../types/api";

interface OptionDraft {
  id?: string;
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

interface EditQuestionDialogProps {
  question: QuestionOut | null;
  onClose: () => void;
  onSaved: (res: QuestionMutationResponse) => void;
}

export function EditQuestionDialog({
  question,
  onClose,
  onSaved,
}: EditQuestionDialogProps) {
  const [questionText, setQuestionText] = useState("");
  const [options, setOptions] = useState<OptionDraft[]>([]);
  const [front, setFront] = useState("");
  const [back, setBack] = useState("");
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!question) return;
    setErrorMsg(null);
    if (question.type === "mcq") {
      setQuestionText(question.question_text ?? "");
      setOptions(
        (question.options ?? []).map((o) => ({
          id: o.id,
          uid: o.id || `opt_${Math.random().toString(36).slice(2, 9)}`,
          text: o.text,
          is_correct: o.is_correct,
          explanation: o.explanation ?? "",
        })),
      );
    } else {
      setFront(question.front ?? "");
      setBack(question.back ?? "");
    }
  }, [question]);

  useEffect(() => {
    if (!question) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [question, onClose]);

  if (!question || typeof document === "undefined") return null;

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

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    const body =
      question.type === "mcq"
        ? {
            question_text: questionText.trim(),
            options: options.map((o) => ({
              id: o.id,
              text: o.text.trim(),
              is_correct: o.is_correct,
              explanation: o.explanation.trim() || null,
            })),
          }
        : {
            front: front.trim(),
            back: back.trim(),
          };

    if (question.type === "mcq") {
      if (!body.question_text) return setErrorMsg("Question stem is required.");
      if (body.options!.some((o) => !o.text)) return setErrorMsg("All options must have text or an image.");
      if (body.options!.filter((o) => o.is_correct).length !== 1) {
        return setErrorMsg("Mark strictly one option as correct.");
      }
    } else if (!body.front || !body.back) {
      return setErrorMsg("Both Front and Back are required.");
    }

    setSaving(true);
    try {
      const res = await apiFetch<QuestionMutationResponse>(`/questions/${question.id}`, {
        method: "PATCH",
        body,
      });
      onSaved(res);
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not update card.");
    } finally {
      setSaving(false);
    }
  };

  return createPortal(
    <AnimatePresence>
      <m.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        onClick={onClose}
        className="fixed inset-0 z-[80] flex items-center justify-center bg-black/55 p-4 backdrop-blur-xs"
      >
        <m.div
          role="dialog"
          aria-modal="true"
          aria-label="Edit card"
          initial={{ opacity: 0, scale: 0.96, y: 12 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.96 }}
          onClick={(e) => e.stopPropagation()}
          className="surface-elevated flex max-h-[88dvh] w-full max-w-2xl flex-col overflow-hidden rounded-3xl border border-[var(--border-subtle)]"
        >
          <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-5 py-4">
            <h2 className="text-base font-bold text-[var(--text-primary)]">
              Edit {question.type === "mcq" ? "MCQ Card" : "Q/A Flashcard"}
            </h2>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close editor"
              className="inline-flex h-9 w-9 items-center justify-center rounded-xl text-[var(--text-muted)] hover:bg-[var(--bg-muted)] hover:text-[var(--text-primary)]"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          <form onSubmit={(e) => void handleSave(e)} className="thin-scroll flex-1 space-y-4 overflow-y-auto p-5">
            {question.type === "mcq" ? (
              <>
                <div className="space-y-1.5">
                  <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
                    Question Stem
                  </span>
                  <textarea
                    rows={3}
                    value={questionText}
                    onChange={(e) => setQuestionText(e.target.value)}
                    onPaste={(e) => void handlePasteImageIntoField(e, questionText, setQuestionText, setErrorMsg)}
                    className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 py-2.5 text-sm focus:border-[var(--brand)] focus:outline-none"
                  />
                  <ImageFieldToolbar
                    value={questionText}
                    onChange={setQuestionText}
                    label="question stem image"
                    onError={setErrorMsg}
                  />
                </div>

                <div className="space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
                      Options ({options.length}/6)
                    </span>
                    <button
                      type="button"
                      disabled={options.length >= 6}
                      onClick={addOption}
                      className="inline-flex min-h-[32px] items-center gap-1 rounded-lg border border-[var(--border-subtle)] px-2.5 text-xs font-semibold hover:bg-[var(--bg-muted)] disabled:opacity-40"
                    >
                      <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                      Add option
                    </button>
                  </div>

                  {options.map((opt, idx) => (
                    <div
                      key={opt.uid}
                      className={`space-y-2 rounded-2xl border p-3 ${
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
                          className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border text-xs font-bold ${
                            opt.is_correct
                              ? "border-emerald-600 bg-emerald-600 text-white"
                              : "border-[var(--border-strong)] bg-[var(--bg-surface)] text-[var(--text-muted)]"
                          }`}
                        >
                          {opt.is_correct ? <Check className="h-4 w-4" /> : String.fromCharCode(65 + idx)}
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
                          className="min-h-[38px] flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-sm focus:border-[var(--brand)] focus:outline-none"
                        />
                        <button
                          type="button"
                          disabled={options.length <= 2}
                          onClick={() => removeOption(opt.uid)}
                          aria-label={`Remove option ${String.fromCharCode(65 + idx)}`}
                          className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-muted)] hover:bg-rose-500/10 hover:text-rose-600 disabled:opacity-30"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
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
                      <input
                        type="text"
                        value={opt.explanation}
                        onChange={(e) =>
                          setOptions((prev) =>
                            prev.map((o) => (o.uid === opt.uid ? { ...o, explanation: e.target.value } : o)),
                          )
                        }
                        placeholder="Optional explanation"
                        className="min-h-[36px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-xs focus:border-[var(--brand)] focus:outline-none"
                      />
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <>
                <div className="space-y-1.5">
                  <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
                    Front (Question)
                  </span>
                  <textarea
                    rows={3}
                    value={front}
                    onChange={(e) => setFront(e.target.value)}
                    onPaste={(e) => void handlePasteImageIntoField(e, front, setFront, setErrorMsg)}
                    className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 py-2.5 text-sm focus:border-[var(--brand)] focus:outline-none"
                  />
                  <ImageFieldToolbar
                    value={front}
                    onChange={setFront}
                    label="front image"
                    onError={setErrorMsg}
                  />
                </div>

                <div className="space-y-1.5">
                  <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
                    Back (Answer)
                  </span>
                  <textarea
                    rows={4}
                    value={back}
                    onChange={(e) => setBack(e.target.value)}
                    onPaste={(e) => void handlePasteImageIntoField(e, back, setBack, setErrorMsg)}
                    className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 py-2.5 text-sm focus:border-[var(--brand)] focus:outline-none"
                  />
                  <ImageFieldToolbar
                    value={back}
                    onChange={setBack}
                    label="back image"
                    onError={setErrorMsg}
                  />
                </div>
              </>
            )}

            {errorMsg && (
              <p role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs font-medium text-rose-700 dark:text-rose-200">
                {errorMsg}
              </p>
            )}

            <div className="flex justify-end gap-2 border-t border-[var(--border-subtle)] pt-4">
              <button
                type="button"
                onClick={onClose}
                className="min-h-[40px] rounded-xl border border-[var(--border-subtle)] px-4 text-sm font-semibold hover:bg-[var(--bg-muted)]"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="inline-flex min-h-[40px] items-center gap-2 rounded-xl bg-[var(--brand)] px-5 text-sm font-bold text-white hover:bg-[var(--brand-hover)] disabled:opacity-50"
              >
                {saving && <Loader2 className="h-4 w-4 animate-spin" />}
                Save Changes
              </button>
            </div>
          </form>
        </m.div>
      </m.div>
    </AnimatePresence>,
    document.body,
  );
}
