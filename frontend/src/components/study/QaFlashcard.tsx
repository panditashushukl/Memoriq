import { useEffect } from "react";
import { m } from "motion/react";
import { Rotate3D } from "lucide-react";
import { BlankText } from "./BlankText";
import type { QuestionOut } from "../../types/api";

interface QaFlashcardProps {
  question: QuestionOut;
  isFlipped: boolean;
  onFlip: () => void;
  disableHotkeys?: boolean;
}

/**
 * Hardware-accelerated 3D Y-axis flashcard flip with spring physics.
 * Supports bi-directional flipping (Front <-> Back) even after reveal.
 */
export function QaFlashcard({
  question,
  isFlipped,
  onFlip,
  disableHotkeys = false,
}: QaFlashcardProps) {
  useEffect(() => {
    if (disableHotkeys) return;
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
      if (e.code === "Space" && !e.metaKey && !e.ctrlKey && !e.altKey) {
        if (target?.getAttribute("data-qa-flip-surface") === "true") {
          return;
        }
        e.preventDefault();
        onFlip();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onFlip, disableHotkeys]);

  return (
    <div className="flip-scene w-full" data-testid="qa-card">
      <div
        role="button"
        tabIndex={0}
        data-qa-flip-surface="true"
        aria-pressed={isFlipped}
        aria-label={isFlipped ? "Show question front" : "Flip card to reveal answer"}
        onClick={onFlip}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            e.stopPropagation();
            onFlip();
          }
        }}
        className="w-full cursor-pointer rounded-[var(--radius-card)] text-left focus-visible:outline-2 focus-visible:outline-[var(--brand)]"
      >
        <m.div
          className="flip-card-inner grid min-h-[250px] w-full sm:min-h-[290px]"
          animate={{ rotateY: isFlipped ? 180 : 0 }}
          transition={{ type: "spring", stiffness: 260, damping: 24 }}
        >
          {/* Front Face (Question) */}
          <div
            data-testid="qa-front"
            className={`flip-face surface-card col-start-1 row-start-1 flex flex-col justify-between p-6 sm:p-8 ${
              isFlipped ? "pointer-events-none" : ""
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center rounded-lg bg-violet-500/12 px-2.5 py-1 text-xs font-bold text-violet-700 dark:bg-violet-400/20 dark:text-violet-200">
                  Q/A · Front
                </span>
                {question.folder_breadcrumb && (
                  <span className="max-w-[240px] truncate text-xs font-medium text-[var(--text-muted)]">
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

            <div className="my-8 text-center">
              <h2 className="text-xl leading-relaxed font-semibold whitespace-pre-line text-[var(--text-primary)] sm:text-2xl">
                <BlankText text={question.front ?? ""} />
              </h2>
            </div>

            <div className="flex items-center justify-center gap-2 text-xs font-medium text-[var(--text-muted)]">
              <Rotate3D className="h-4 w-4" aria-hidden="true" />
              <span>Tap card or press Space to reveal answer</span>
            </div>
          </div>

          {/* Back Face (Answer) */}
          <div
            data-testid="qa-back"
            className={`flip-face flip-face-back surface-elevated col-start-1 row-start-1 flex flex-col justify-between border-indigo-400/40 bg-gradient-to-br from-[var(--bg-elevated)] to-indigo-500/6 p-6 sm:p-8 ${
              !isFlipped ? "pointer-events-none" : ""
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center rounded-lg bg-emerald-500/12 px-2.5 py-1 text-xs font-bold text-emerald-700 dark:bg-emerald-400/20 dark:text-emerald-200">
                Q/A · Answer
              </span>
              <span className="text-xs font-medium text-[var(--text-muted)]">
                Tap again to re-read question
              </span>
            </div>

            <div className="my-8 text-center">
              <p className="text-lg leading-relaxed font-semibold whitespace-pre-line text-[var(--text-primary)] sm:text-xl">
                <BlankText text={question.back ?? ""} />
              </p>
            </div>

            <div className="flex items-center justify-center gap-2 text-xs font-medium text-[var(--text-muted)]">
              <Rotate3D className="h-4 w-4" aria-hidden="true" />
              <span>Tap or press Space to flip back</span>
            </div>
          </div>
        </m.div>
      </div>
    </div>
  );
}
