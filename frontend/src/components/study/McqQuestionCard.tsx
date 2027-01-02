import { useEffect, useMemo, useState } from "react";
import { AnimatePresence, m } from "motion/react";
import { Eye, RotateCcw, Sparkles, XCircle } from "lucide-react";
import { BlankText } from "./BlankText";
import type { McqOption, QuestionOut } from "../../types/api";
import type { McqCardState } from "../../stores/sessionStore";

const LABELS = ["A", "B", "C", "D", "E", "F"];

interface McqQuestionCardProps {
  question: QuestionOut;
  state: McqCardState;
  selectedOptionId: string | null;
  wrongOptionIds: string[];
  onStateChange: (patch: {
    mcqState: McqCardState;
    selectedOptionId?: string | null;
    wrongOptionIds?: string[];
  }) => void;
  onAskWhyWrong?: (optionId: string) => void;
  disableHotkeys?: boolean;
}

function hasNonEmptyExplanation(opt: McqOption): boolean {
  return typeof opt.explanation === "string" && opt.explanation.trim().length > 0;
}

export function McqQuestionCard({
  question,
  state,
  selectedOptionId,
  wrongOptionIds,
  onStateChange,
  onAskWhyWrong,
  disableHotkeys = false,
}: McqQuestionCardProps) {
  const options = question.options ?? [];
  const [shakeId, setShakeId] = useState<string | null>(null);

  const correctOption = useMemo(
    () => options.find((o) => o.is_correct) ?? null,
    [options],
  );

  // Balanced adaptive desktop grid:
  // - 2, 4, 6 short options -> clean 2-col grid
  // - 3 very short options -> clean 3-col grid
  // - 5 options or long text -> balanced 1-col stack (no awkward trailing orphan cell)
  const gridClass = useMemo(() => {
    const maxLen = Math.max(0, ...options.map((o) => o.text.length));
    if (options.length === 3 && maxLen <= 28) return "grid-cols-1 sm:grid-cols-3";
    if (options.length % 2 === 0 && maxLen <= 68) return "grid-cols-1 sm:grid-cols-2";
    return "grid-cols-1";
  }, [options]);

  const handleSelect = (opt: McqOption) => {
    if (state !== "unanswered") return;

    if (opt.is_correct) {
      onStateChange({
        mcqState: "resolved",
        selectedOptionId: opt.id,
        wrongOptionIds,
      });
    } else {
      setShakeId(opt.id);
      window.setTimeout(() => setShakeId(null), 460);
      const nextWrong = wrongOptionIds.includes(opt.id)
        ? wrongOptionIds
        : [...wrongOptionIds, opt.id];
      onStateChange({
        mcqState: "wrong_attempt",
        selectedOptionId: opt.id,
        wrongOptionIds: nextWrong,
      });
    }
  };

  const handleRetake = () => {
    onStateChange({
      mcqState: "unanswered",
      selectedOptionId: null,
      wrongOptionIds,
    });
  };

  const handleReveal = () => {
    onStateChange({
      mcqState: "resolved",
      selectedOptionId,
      wrongOptionIds,
    });
  };

  // Desktop keyboard shortcuts: 1-6 pick MCQ option while unanswered
  useEffect(() => {
    if (disableHotkeys || state !== "unanswered") return;
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const num = Number(e.key);
      if (num >= 1 && num <= options.length) {
        e.preventDefault();
        handleSelect(options[num - 1]);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  const isResolved = state === "resolved";
  const isWrongAttempt = state === "wrong_attempt";
  const nonEmptyExplanations = isResolved
    ? options.map((opt, idx) => ({ opt, label: LABELS[idx] })).filter(({ opt }) => hasNonEmptyExplanation(opt))
    : [];

  return (
    <article
      className="surface-card w-full p-5 sm:p-7"
      data-testid="mcq-card"
      data-state={state}
    >
      {/* Card Header */}
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center rounded-lg bg-indigo-500/10 px-2.5 py-1 text-xs font-bold text-indigo-700 dark:bg-indigo-400/20 dark:text-indigo-200">
            MCQ · {options.length} options
          </span>
          {question.folder_breadcrumb && (
            <span className="max-w-[240px] truncate text-xs font-medium text-[var(--text-muted)] sm:max-w-sm">
              {question.folder_breadcrumb}
            </span>
          )}
        </div>
        {question.srs.last_rating && (
          <span className="rounded-lg bg-[var(--bg-muted)] px-2 py-1 text-[11px] font-semibold text-[var(--text-secondary)] capitalize">
            Last: {question.srs.last_rating}
          </span>
        )}
      </div>

      {/* Question Stem with animated ___ fill-in-the-blank pills */}
      <h2 className="text-lg leading-relaxed font-semibold text-[var(--text-primary)] sm:text-xl">
        <BlankText
          text={question.question_text ?? ""}
          revealedAnswer={isResolved ? correctOption?.text : null}
        />
      </h2>

      {/* Accessible status announcement */}
      <div aria-live="polite" className="sr-only">
        {isResolved && selectedOptionId === correctOption?.id
          ? "Correct answer selected."
          : isResolved
            ? `Answer revealed. Correct option is ${correctOption?.text ?? ""}.`
            : isWrongAttempt
              ? "Incorrect option selected. Try again or reveal answer."
              : ""}
      </div>

      {/* Adaptive Dynamic Options Grid (2–6 options) */}
      <div
        className={`mt-5 grid gap-3 ${gridClass}`}
        role="group"
        aria-label="Answer options"
      >
        {options.map((opt, idx) => {
          const isSelected = selectedOptionId === opt.id;
          const isCorrectOpt = opt.is_correct;
          const wasTriedWrong = wrongOptionIds.includes(opt.id) && !isCorrectOpt;
          const showAsCorrect = isResolved && isCorrectOpt;
          const showAsWrong =
            (isWrongAttempt && isSelected && !isCorrectOpt) ||
            (isResolved && (isSelected || wasTriedWrong) && !isCorrectOpt);
          const isShaking = shakeId === opt.id;

          let toneClass =
            "border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-primary)] hover:border-indigo-400/70 hover:bg-[var(--brand-soft)]/50";
          if (showAsCorrect) {
            toneClass =
              "border-emerald-500 bg-emerald-500/10 text-emerald-950 shadow-[0_0_0_1px_rgba(16,185,129,0.28)] dark:border-emerald-400 dark:bg-emerald-500/15 dark:text-emerald-100";
          } else if (showAsWrong) {
            toneClass =
              "border-rose-500 bg-rose-500/10 text-rose-950 shadow-[0_0_0_1px_rgba(244,63,94,0.25)] dark:border-rose-400 dark:bg-rose-500/15 dark:text-rose-100";
          } else if (wasTriedWrong && state === "unanswered") {
            toneClass =
              "border-rose-300/70 bg-rose-500/5 text-[var(--text-secondary)] hover:border-indigo-400/70";
          }

          return (
            <m.button
              key={opt.id}
              type="button"
              disabled={state !== "unanswered"}
              onClick={() => handleSelect(opt)}
              data-testid={`mcq-option-${idx}`}
              data-correct={showAsCorrect ? "true" : undefined}
              data-wrong={showAsWrong ? "true" : undefined}
              whileTap={state === "unanswered" ? { scale: 0.985 } : undefined}
              animate={
                isShaking
                  ? { x: [0, -6, 6, -4, 4, 0] }
                  : showAsCorrect
                    ? { y: -1 }
                    : { x: 0, y: 0 }
              }
              transition={
                isShaking
                  ? { duration: 0.36, ease: "easeInOut" }
                  : { type: "spring", stiffness: 380, damping: 28 }
              }
              className={`touch-target group relative flex h-full w-full items-start gap-3 rounded-2xl border p-3.5 text-left transition-colors disabled:cursor-default sm:p-4 ${toneClass}`}
            >
              <span
                className={`mt-0.5 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-xs font-bold transition-colors ${
                  showAsCorrect
                    ? "bg-emerald-600 text-white"
                    : showAsWrong
                      ? "bg-rose-600 text-white"
                      : "bg-[var(--bg-muted)] text-[var(--text-secondary)] group-hover:bg-[var(--brand)] group-hover:text-white"
                }`}
              >
                {LABELS[idx] ?? idx + 1}
              </span>

              <span className="min-w-0 flex-1 text-sm leading-snug font-medium sm:text-[15px]">
                <BlankText text={opt.text} compactImages />
              </span>

              {/* Animated SVG checkmark draw for correct answer */}
              {showAsCorrect && (
                <svg
                  className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600 dark:text-emerald-400"
                  viewBox="0 0 24 24"
                  fill="none"
                  aria-hidden="true"
                >
                  <m.path
                    d="M5 12.5l4.5 4.5L19 7.5"
                    stroke="currentColor"
                    strokeWidth="2.8"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    initial={{ pathLength: 0 }}
                    animate={{ pathLength: 1 }}
                    transition={{ duration: 0.35, ease: "easeOut" }}
                  />
                </svg>
              )}

              {showAsWrong && (
                <XCircle
                  className="mt-0.5 h-5 w-5 shrink-0 text-rose-600 dark:text-rose-400"
                  aria-hidden="true"
                />
              )}

              {/* Subtle desktop hotkey hint */}
              {state === "unanswered" && (
                <span className="hidden self-center rounded-md border border-[var(--border-subtle)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-muted)] lg:inline">
                  {idx + 1}
                </span>
              )}
            </m.button>
          );
        })}
      </div>

      {/* Case B: Wrong Attempt Action Panel (Retake / Reveal / AI Why Wrong) */}
      <AnimatePresence initial={false}>
        {isWrongAttempt && (
          <m.div
            key="wrong-panel"
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -6 }}
            transition={{ type: "spring", stiffness: 360, damping: 28 }}
            data-testid="mcq-wrong-panel"
            className="mt-5 rounded-2xl border border-rose-500/30 bg-rose-500/8 p-4"
          >
            <p className="text-sm font-semibold text-rose-800 dark:text-rose-200">
              Not quite! Try again or reveal the full answer.
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={handleRetake}
                className="touch-target inline-flex items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2 text-sm font-semibold text-[var(--text-primary)] transition hover:bg-[var(--bg-muted)]"
              >
                <RotateCcw className="h-4 w-4" aria-hidden="true" />
                Try Again
              </button>
              <button
                type="button"
                onClick={handleReveal}
                className="touch-target inline-flex items-center gap-2 rounded-xl bg-[var(--brand)] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[var(--brand-hover)]"
              >
                <Eye className="h-4 w-4" aria-hidden="true" />
                Reveal Answer
              </button>
              {onAskWhyWrong && selectedOptionId && (
                <button
                  type="button"
                  onClick={() => onAskWhyWrong(selectedOptionId)}
                  className="touch-target inline-flex items-center gap-2 rounded-xl border border-indigo-400/40 bg-indigo-500/10 px-4 py-2 text-sm font-semibold text-indigo-700 transition hover:bg-indigo-500/20 dark:text-indigo-200"
                >
                  <Sparkles className="h-4 w-4" aria-hidden="true" />
                  Why was my choice wrong?
                </button>
              )}
            </div>
          </m.div>
        )}
      </AnimatePresence>

      {/* STRICT EMPTY-EXPLANATION RULE: Render section & items ONLY when explanation.trim() is non-empty */}
      <AnimatePresence initial={false}>
        {isResolved && nonEmptyExplanations.length > 0 && (
          <m.div
            key="explanations-panel"
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            transition={{ type: "spring", stiffness: 320, damping: 28 }}
            data-testid="mcq-explanations"
            className="mt-5 space-y-2.5 border-t border-[var(--border-subtle)] pt-4"
          >
            <p className="text-xs font-bold tracking-wider text-[var(--text-muted)] uppercase">
              Option Explanations
            </p>
            {nonEmptyExplanations.map(({ opt, label }) => (
              <div
                key={opt.id}
                data-testid={`mcq-explanation-${opt.id}`}
                className={`rounded-xl border px-3.5 py-2.5 text-sm leading-relaxed ${
                  opt.is_correct
                    ? "border-emerald-500/30 bg-emerald-500/8 text-emerald-950 dark:text-emerald-100"
                    : "border-[var(--border-subtle)] bg-[var(--bg-muted)]/60 text-[var(--text-secondary)]"
                }`}
              >
                <span className="mr-2 inline-flex h-5 w-5 items-center justify-center rounded-md bg-black/8 text-[11px] font-bold dark:bg-white/12">
                  {label}
                </span>
                <span className="font-semibold">
                  <BlankText text={opt.text} compactImages disableImageZoom />:{" "}
                </span>
                <span>
                  <BlankText text={opt.explanation!.trim()} />
                </span>
              </div>
            ))}
          </m.div>
        )}
      </AnimatePresence>
    </article>
  );
}
