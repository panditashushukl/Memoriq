import { type ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, m } from "motion/react";

const VIEWPORT_MARGIN = 8;
const TOOLTIP_GAP = 12;

interface SidebarTooltipProps {
  label: string;
  subtitle?: string;
  badge?: string | number;
  enabled: boolean;
  children: ReactNode;
}

function clampTooltipPosition(
  anchorRect: DOMRect,
  tooltipWidth: number,
  tooltipHeight: number,
): { top: number; left: number } {
  const vw = window.innerWidth;
  const vh = window.innerHeight;

  let left = anchorRect.right + TOOLTIP_GAP;
  if (left + tooltipWidth > vw - VIEWPORT_MARGIN) {
    const flippedLeft = anchorRect.left - tooltipWidth - TOOLTIP_GAP;
    left =
      flippedLeft >= VIEWPORT_MARGIN
        ? flippedLeft
        : Math.max(VIEWPORT_MARGIN, vw - tooltipWidth - VIEWPORT_MARGIN);
  }

  const maxTop = Math.max(VIEWPORT_MARGIN, vh - tooltipHeight - VIEWPORT_MARGIN);
  const centeredTop = anchorRect.top + anchorRect.height / 2 - tooltipHeight / 2;
  const top = Math.min(Math.max(VIEWPORT_MARGIN, centeredTop), maxTop);

  return { top, left };
}

/**
 * Portal-rendered floating tooltip for collapsed sidebar items.
 * Clamps explicitly within viewport bounds using layout measurement
 * without CSS transform collisions against Motion animations.
 */
export function SidebarTooltip({
  label,
  subtitle,
  badge,
  enabled,
  children,
}: SidebarTooltipProps) {
  const anchorRef = useRef<HTMLDivElement | null>(null);
  const tooltipRef = useRef<HTMLDivElement | null>(null);
  const [open, setOpen] = useState(false);
  const [coords, setCoords] = useState<{ top: number; left: number } | null>(null);

  const show = () => {
    if (!enabled || !anchorRef.current) return;
    const rect = anchorRef.current.getBoundingClientRect();
    const estWidth = subtitle ? 210 : 140;
    const estHeight = subtitle ? 52 : 34;
    setCoords(clampTooltipPosition(rect, estWidth, estHeight));
    setOpen(true);
  };

  const hide = () => {
    setOpen(false);
    setCoords(null);
  };

  // Refine exact coordinates against rendered tooltip size before paint
  useLayoutEffect(() => {
    if (!open || !enabled || !anchorRef.current || !tooltipRef.current) return;
    const anchorRect = anchorRef.current.getBoundingClientRect();
    const tipWidth = tooltipRef.current.offsetWidth || (subtitle ? 210 : 140);
    const tipHeight = tooltipRef.current.offsetHeight || (subtitle ? 52 : 34);
    const next = clampTooltipPosition(anchorRect, tipWidth, tipHeight);
    setCoords((prev) =>
      prev && prev.top === next.top && prev.left === next.left ? prev : next,
    );
  }, [open, enabled, label, subtitle, badge]);

  // Dismiss stale floating tooltips if user scrolls or resizes viewport
  useEffect(() => {
    if (!open) return;
    const onDismiss = () => hide();
    window.addEventListener("scroll", onDismiss, true);
    window.addEventListener("resize", onDismiss);
    return () => {
      window.removeEventListener("scroll", onDismiss, true);
      window.removeEventListener("resize", onDismiss);
    };
  }, [open]);

  return (
    <div
      ref={anchorRef}
      className="relative flex w-full justify-center"
      onMouseEnter={show}
      onMouseLeave={hide}
      onFocus={show}
      onBlur={hide}
    >
      {children}
      {typeof document !== "undefined" &&
        createPortal(
          <AnimatePresence>
            {enabled && open && coords && (
              <m.div
                ref={tooltipRef}
                role="tooltip"
                initial={{ opacity: 0, x: -6, scale: 0.96 }}
                animate={{ opacity: 1, x: 0, scale: 1 }}
                exit={{ opacity: 0, x: -4, scale: 0.96 }}
                transition={{ duration: 0.13, ease: "easeOut" }}
                style={{
                  position: "fixed",
                  top: coords.top,
                  left: coords.left,
                  maxWidth: "min(240px, calc(100vw - 16px))",
                }}
                className="pointer-events-none z-[80] flex flex-col rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 shadow-xl"
              >
                <span className="flex items-center gap-2 text-xs font-semibold whitespace-nowrap text-[var(--text-primary)]">
                  <span className="truncate">{label}</span>
                  {badge !== undefined && badge !== 0 && badge !== "" && (
                    <span className="rounded-full bg-[var(--brand)] px-1.5 py-0.5 text-[10px] font-bold text-white tabular-nums">
                      {badge}
                    </span>
                  )}
                </span>
                {subtitle && (
                  <span className="truncate text-[10px] text-[var(--text-muted)]">
                    {subtitle}
                  </span>
                )}
              </m.div>
            )}
          </AnimatePresence>,
          document.body,
        )}
    </div>
  );
}
