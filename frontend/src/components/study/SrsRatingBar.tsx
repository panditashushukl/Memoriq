import { useEffect } from "react";
import { m } from "motion/react";
import { getExactIntervalLabel, SRS_META } from "../../lib/srs";
import type { ScheduleOptions, SrsRating } from "../../types/api";

const ORDER: SrsRating[] = ["again", "hard", "medium", "easy"];

interface SrsRatingBarProps {
  scheduleOptions?: ScheduleOptions | null;
  onRate: (rating: SrsRating) => void;
  disabled?: boolean;
  disableHotkeys?: boolean;
}

/**
 * Unified 4-option spaced-repetition rating bar rendering the exact
 * server-calculated duration inside each rating button (e.g. "Again · 42s").
 */
export function SrsRatingBar({
  scheduleOptions,
  onRate,
  disabled = false,
  disableHotkeys = false,
}: SrsRatingBarProps) {
  useEffect(() => {
    if (disabled || disableHotkeys) return;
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
      const idx = ["1", "2", "3", "4"].indexOf(e.key);
      if (idx !== -1) {
        e.preventDefault();
        onRate(ORDER[idx]);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onRate, disabled, disableHotkeys]);

  return (
    <m.div
      data-testid="srs-rating-bar"
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ type: "spring", stiffness: 360, damping: 28 }}
      className="w-full"
    >
      <p className="mb-2 text-center text-xs font-medium text-[var(--text-muted)]">
        How well did you recall this card?{" "}
        <span className="hidden lg:inline">(Keys 1–4)</span>
      </p>
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        {ORDER.map((rating, i) => {
          const meta = SRS_META[rating];
          const exactLabel = getExactIntervalLabel(rating, scheduleOptions);
          return (
            <m.button
              key={rating}
              type="button"
              disabled={disabled}
              onClick={() => onRate(rating)}
              data-testid={`srs-rate-${rating}`}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: i * 0.035, type: "spring", stiffness: 380, damping: 26 }}
              whileTap={{ scale: 0.96 }}
              title={meta.description}
              className={`touch-target flex min-h-[60px] flex-col items-center justify-center rounded-2xl border px-3 py-2.5 font-semibold transition disabled:opacity-50 ${meta.colorClass}`}
            >
              <span className="flex items-center gap-1.5 text-sm">
                <span>
                  {meta.label} ·{" "}
                  <span
                    data-testid={`srs-interval-${rating}`}
                    className="font-bold tabular-nums"
                  >
                    {exactLabel}
                  </span>
                </span>
                <span className="hidden font-mono text-[10px] opacity-55 lg:inline">
                  {meta.key}
                </span>
              </span>
            </m.button>
          );
        })}
      </div>
    </m.div>
  );
}
