import { Check, Clock } from "lucide-react";
import { BlankText } from "../study/BlankText";
import { formatExactDueDate, formatIntervalSeconds, formatRelativeDue } from "../../lib/srs";
import type { AdminQuestionItem } from "../../types/api";

const LABELS = ["A", "B", "C", "D", "E", "F"];

export function AdminQuestionCard({
  question,
  showOwner = false,
}: {
  question: AdminQuestionItem;
  showOwner?: boolean;
}) {
  const correctOpt = question.options?.find((o) => o.is_correct);

  return (
    <article className="surface-card space-y-3 p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="rounded-md bg-[var(--brand-soft)] px-2 py-0.5 font-bold text-[var(--brand-text)] uppercase">
            {question.type === "mcq"
              ? `MCQ · ${question.options?.length ?? 0} options`
              : "Q/A Flashcard"}
          </span>
          {question.folder_breadcrumb && (
            <span className="rounded-md bg-[var(--bg-muted)] px-2 py-0.5 font-medium text-[var(--text-secondary)]">
              {question.folder_breadcrumb}
            </span>
          )}
          {showOwner && (
            <span className="text-[var(--text-muted)]">
              Owner: <strong className="text-[var(--text-primary)]">{question.owner_name}</strong> ({question.owner_email})
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-[var(--text-muted)] tabular-nums">
          <Clock className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{formatRelativeDue(question.srs.next_due_at)}</span>
          <span>·</span>
          <span>{formatExactDueDate(question.srs.next_due_at)}</span>
          {question.srs.last_interval_seconds && (
            <span className="rounded bg-[var(--bg-muted)] px-1.5 py-0.5 font-semibold text-[var(--text-secondary)]">
              {formatIntervalSeconds(question.srs.last_interval_seconds)}
            </span>
          )}
          {question.srs.last_rating && (
            <span className="rounded bg-indigo-500/10 px-1.5 py-0.5 font-bold text-indigo-700 capitalize dark:text-indigo-200">
              {question.srs.last_rating}
            </span>
          )}
        </div>
      </div>

      {question.type === "mcq" ? (
        <div className="space-y-3">
          <h3 className="text-sm leading-relaxed font-semibold text-[var(--text-primary)] sm:text-[15px]">
            <BlankText
              text={question.question_text ?? ""}
              revealedAnswer={correctOpt?.text ?? null}
            />
          </h3>
          <div className="grid gap-2 sm:grid-cols-2">
            {(question.options ?? []).map((opt, idx) => (
              <div
                key={opt.id}
                className={`rounded-xl border p-3 text-xs ${
                  opt.is_correct
                    ? "border-emerald-500/50 bg-emerald-500/10 text-emerald-950 dark:text-emerald-100"
                    : "border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-secondary)]"
                }`}
              >
                <div className="flex items-start gap-2 font-semibold">
                  <span
                    className={`inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-[10px] font-bold ${
                      opt.is_correct
                        ? "bg-emerald-600 text-white"
                        : "bg-[var(--bg-muted)] text-[var(--text-muted)]"
                    }`}
                  >
                    {LABELS[idx] ?? idx + 1}
                  </span>
                  <span className="flex-1 leading-snug">
                    <BlankText text={opt.text} compactImages />
                  </span>
                  {opt.is_correct && (
                    <Check className="h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
                  )}
                </div>
                {opt.explanation && opt.explanation.trim().length > 0 && (
                  <p className="mt-2 border-t border-black/8 pt-1.5 leading-relaxed opacity-90 dark:border-white/10">
                    <BlankText text={opt.explanation.trim()} compactImages />
                  </p>
                )}
              </div>
            ))}
          </div>
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
            <span className="mb-1 block text-[10px] font-bold tracking-wider text-[var(--text-muted)] uppercase">
              Front (Question)
            </span>
            <p className="whitespace-pre-line text-sm font-semibold text-[var(--text-primary)]">
              <BlankText text={question.front ?? ""} />
            </p>
          </div>
          <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/8 p-3">
            <span className="mb-1 block text-[10px] font-bold tracking-wider text-emerald-700 uppercase dark:text-emerald-300">
              Back (Answer)
            </span>
            <p className="text-sm whitespace-pre-line text-[var(--text-primary)]">
              <BlankText text={question.back ?? ""} />
            </p>
          </div>
        </div>
      )}
    </article>
  );
}
