import { useNavigate } from "react-router-dom";
import { AnimatePresence, m } from "motion/react";
import { AlertCircle, ArrowRight, CheckCircle2, Info, X } from "lucide-react";
import { useUiStore } from "../../stores/uiStore";

const ICON_MAP = {
  success: CheckCircle2,
  error: AlertCircle,
  warning: AlertCircle,
  info: Info,
};

const TONE_MAP = {
  success: "border-emerald-500/30 bg-emerald-50 text-emerald-950 dark:bg-emerald-950/95 dark:text-emerald-100",
  error: "border-rose-500/30 bg-rose-50 text-rose-950 dark:bg-rose-950/95 dark:text-rose-100",
  warning: "border-amber-500/30 bg-amber-50 text-amber-950 dark:bg-amber-950/95 dark:text-amber-100",
  info: "border-indigo-500/30 bg-indigo-50 text-indigo-950 dark:bg-indigo-950/95 dark:text-indigo-100",
};

export function ToastHost() {
  const navigate = useNavigate();
  const toasts = useUiStore((s) => s.toasts);
  const dismissToast = useUiStore((s) => s.dismissToast);

  return (
    <div
      aria-live="polite"
      aria-atomic="true"
      className="pointer-events-none fixed inset-x-0 bottom-20 z-[60] flex flex-col items-center gap-2 px-4 sm:bottom-5 sm:items-end sm:px-5 lg:bottom-6"
    >
      <AnimatePresence initial={false}>
        {toasts.map((t) => {
          const Icon = ICON_MAP[t.variant];
          return (
            <m.div
              key={t.id}
              initial={{ opacity: 0, y: 16, scale: 0.96 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 8, scale: 0.96 }}
              transition={{ type: "spring", stiffness: 360, damping: 28 }}
              className={`pointer-events-auto flex w-full max-w-sm items-start gap-3 rounded-2xl border px-4 py-3 shadow-lg ${TONE_MAP[t.variant]}`}
            >
              <Icon className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-semibold">{t.title}</p>
                {t.description && (
                  <p className="mt-0.5 text-xs opacity-85">{t.description}</p>
                )}
                {t.action && (
                  <button
                    type="button"
                    onClick={() => {
                      dismissToast(t.id);
                      navigate(t.action!.to);
                    }}
                    className="mt-2 inline-flex items-center gap-1 rounded-lg bg-black/10 px-2.5 py-1 text-xs font-bold transition hover:bg-black/15 dark:bg-white/15 dark:hover:bg-white/25"
                  >
                    {t.action.label}
                    <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                )}
              </div>
              <button
                type="button"
                aria-label="Dismiss notification"
                onClick={() => dismissToast(t.id)}
                className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg opacity-70 hover:bg-black/5 hover:opacity-100 dark:hover:bg-white/10"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </m.div>
          );
        })}
      </AnimatePresence>
    </div>
  );
}
