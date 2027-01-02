import { AnimatePresence, m } from "motion/react";
import { Moon, Sun } from "lucide-react";
import { useUiStore } from "../../stores/uiStore";

interface ThemeToggleButtonProps {
  className?: string;
  compact?: boolean;
}

/**
 * Icon-only animated theme switcher with accessible aria-label & tooltip.
 * Never renders "Theme", "Light", or "Dark" visible text labels.
 */
export function ThemeToggleButton({ className = "", compact = false }: ThemeToggleButtonProps) {
  const theme = useUiStore((s) => s.theme);
  const setTheme = useUiStore((s) => s.setTheme);

  const isDarkActive =
    theme === "dark" ||
    (theme === "system" &&
      typeof window !== "undefined" &&
      (document.documentElement.classList.contains("dark") ||
        window.matchMedia?.("(prefers-color-scheme: dark)").matches));

  const label = isDarkActive ? "Switch to light mode" : "Switch to dark mode";

  const handleToggle = () => {
    setTheme(isDarkActive ? "light" : "dark");
  };

  return (
    <m.button
      type="button"
      onClick={handleToggle}
      aria-label={label}
      title={label}
      whileTap={{ scale: 0.9 }}
      whileHover={{ scale: 1.04 }}
      data-testid="theme-toggle-btn"
      className={`inline-flex shrink-0 items-center justify-center rounded-lg text-[var(--text-secondary)] transition-colors hover:bg-[var(--bg-surface)] hover:text-[var(--text-primary)] hover:shadow-xs ${
        compact ? "h-9 w-full" : "touch-target h-10 w-10 rounded-xl hover:bg-[var(--bg-muted)] hover:shadow-none"
      } ${className}`}
    >
      <AnimatePresence mode="wait" initial={false}>
        {isDarkActive ? (
          <m.span
            key="sun"
            initial={{ rotate: -70, scale: 0.65, opacity: 0 }}
            animate={{ rotate: 0, scale: 1, opacity: 1 }}
            exit={{ rotate: 70, scale: 0.65, opacity: 0 }}
            transition={{ type: "spring", stiffness: 420, damping: 24 }}
            className="inline-flex items-center justify-center text-amber-400"
          >
            <Sun className="h-[18px] w-[18px]" aria-hidden="true" />
          </m.span>
        ) : (
          <m.span
            key="moon"
            initial={{ rotate: 70, scale: 0.65, opacity: 0 }}
            animate={{ rotate: 0, scale: 1, opacity: 1 }}
            exit={{ rotate: -70, scale: 0.65, opacity: 0 }}
            transition={{ type: "spring", stiffness: 420, damping: 24 }}
            className="inline-flex items-center justify-center"
          >
            <Moon className="h-[18px] w-[18px]" aria-hidden="true" />
          </m.span>
        )}
      </AnimatePresence>
    </m.button>
  );
}
