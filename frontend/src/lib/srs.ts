import type { ScheduleOptions, SrsRating } from "../types/api";

export const SRS_META: Record<
  SrsRating,
  {
    label: string;
    key: string;
    rangeLabel: string;
    description: string;
    colorClass: string;
    badgeClass: string;
  }
> = {
  again: {
    label: "Again",
    key: "1",
    rangeLabel: "30s–1m",
    description: "Re-queues shortly in this session",
    colorClass:
      "border-rose-300 bg-rose-50 text-rose-800 hover:bg-rose-100 dark:border-rose-500/40 dark:bg-rose-500/12 dark:text-rose-200 dark:hover:bg-rose-500/20",
    badgeClass: "bg-rose-200/80 text-rose-900 dark:bg-rose-500/30 dark:text-rose-100",
  },
  hard: {
    label: "Hard",
    key: "2",
    rangeLabel: "5m–10m",
    description: "Loops back within 5 to 10 minutes",
    colorClass:
      "border-amber-300 bg-amber-50 text-amber-800 hover:bg-amber-100 dark:border-amber-500/40 dark:bg-amber-500/12 dark:text-amber-200 dark:hover:bg-amber-500/20",
    badgeClass: "bg-amber-200/80 text-amber-900 dark:bg-amber-500/30 dark:text-amber-100",
  },
  medium: {
    label: "Medium",
    key: "3",
    rangeLabel: "12h–1d",
    description: "Schedules next review between 12 hours and 1 day",
    colorClass:
      "border-sky-300 bg-sky-50 text-sky-800 hover:bg-sky-100 dark:border-sky-500/40 dark:bg-sky-500/12 dark:text-sky-200 dark:hover:bg-sky-500/20",
    badgeClass: "bg-sky-200/80 text-sky-900 dark:bg-sky-500/30 dark:text-sky-100",
  },
  easy: {
    label: "Easy",
    key: "4",
    rangeLabel: "3d–5d",
    description: "Schedules next review between 3 and 5 days",
    colorClass:
      "border-emerald-300 bg-emerald-50 text-emerald-800 hover:bg-emerald-100 dark:border-emerald-500/40 dark:bg-emerald-500/12 dark:text-emerald-200 dark:hover:bg-emerald-500/20",
    badgeClass: "bg-emerald-200/80 text-emerald-900 dark:bg-emerald-500/30 dark:text-emerald-100",
  },
};

export function formatIntervalSeconds(seconds: number): string {
  const total = Math.max(0, Math.round(seconds));
  if (total < 60) return `${total}s`;
  if (total < 3600) {
    const mins = Math.floor(total / 60);
    const secs = total % 60;
    return secs === 0 ? `${mins}m` : `${mins}m ${secs}s`;
  }
  if (total < 86_400) {
    const hrs = Math.floor(total / 3600);
    const mins = Math.floor((total % 3600) / 60);
    return mins === 0 ? `${hrs}h` : `${hrs}h ${mins}m`;
  }
  const days = Math.floor(total / 86_400);
  const hrs = Math.floor((total % 86_400) / 3600);
  return hrs === 0 ? `${days}d` : `${days}d ${hrs}h`;
}

const INTERVAL_BOUNDS: Record<SrsRating, [number, number]> = {
  again: [30, 60],
  hard: [300, 600],
  medium: [43_200, 86_400],
  easy: [259_200, 432_000],
};

function randIntInclusive(min: number, max: number): number {
  const span = max - min + 1;
  if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") {
    const buf = new Uint32Array(1);
    crypto.getRandomValues(buf);
    return min + (buf[0] % span);
  }
  return min + Math.floor(Math.random() * span);
}

/** Generate exact fallback durations if server options have not arrived yet. */
export function rollClientScheduleOptions(): ScheduleOptions {
  const make = (rating: SrsRating) => {
    const [min, max] = INTERVAL_BOUNDS[rating];
    const seconds = randIntInclusive(min, max);
    return { seconds, label: formatIntervalSeconds(seconds) };
  };
  return {
    again: make("again"),
    hard: make("hard"),
    medium: make("medium"),
    easy: make("easy"),
  };
}

export function getExactIntervalLabel(
  rating: SrsRating,
  scheduleOptions?: ScheduleOptions | null,
): string {
  const opt = scheduleOptions?.[rating];
  if (opt && typeof opt.seconds === "number") {
    return opt.label || formatIntervalSeconds(opt.seconds);
  }
  const [min, max] = INTERVAL_BOUNDS[rating];
  return formatIntervalSeconds(Math.round((min + max) / 2));
}

export function formatRelativeDue(isoDate: string): string {
  const target = new Date(isoDate).getTime();
  const now = Date.now();
  const diffSec = Math.round((target - now) / 1000);

  if (diffSec <= 0) return "Due now";
  return `In ${formatIntervalSeconds(diffSec)}`;
}

export function formatExactDueDate(isoDate: string): string {
  const date = new Date(isoDate);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatDurationCompact(ms: number): string {
  const sec = Math.max(0, Math.ceil(ms / 1000));
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return m > 0 ? `${m}m ${s.toString().padStart(2, "0")}s` : `${s}s`;
}
