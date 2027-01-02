import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, m } from "motion/react";
import { ImageOff, Maximize2, X } from "lucide-react";
import { MARKDOWN_IMAGE_GLOBAL_RE, resolveImageUrl } from "../../lib/images";

interface BlankTextProps {
  text: string;
  revealedAnswer?: string | null;
  className?: string;
  imageClassName?: string;
  compactImages?: boolean;
  disableImageZoom?: boolean;
}

type Segment =
  | { kind: "text"; value: string }
  | { kind: "blank" }
  | { kind: "image"; alt: string; path: string };

function tokenizeContent(input: string): Segment[] {
  const segments: Segment[] = [];
  const combinedRe = new RegExp(
    `(${MARKDOWN_IMAGE_GLOBAL_RE.source})|(_{2,})`,
    "g",
  );
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = combinedRe.exec(input)) !== null) {
    if (match.index > lastIndex) {
      segments.push({ kind: "text", value: input.slice(lastIndex, match.index) });
    }
    if (match[1]) {
      segments.push({
        kind: "image",
        alt: match[2] || "Study image",
        path: match[3],
      });
    } else if (match[4]) {
      segments.push({ kind: "blank" });
    }
    lastIndex = combinedRe.lastIndex;
  }
  if (lastIndex < input.length) {
    segments.push({ kind: "text", value: input.slice(lastIndex) });
  }
  return segments;
}

function InlineCardImage({
  alt,
  path,
  compact,
  className,
  disableZoom,
}: {
  alt: string;
  path: string;
  compact?: boolean;
  className?: string;
  disableZoom?: boolean;
}) {
  const [failed, setFailed] = useState(false);
  const [zoomed, setZoomed] = useState(false);
  const resolved = resolveImageUrl(path);

  useEffect(() => {
    if (!zoomed) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        setZoomed(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [zoomed]);

  if (!resolved || failed) {
    return (
      <span className="my-2 inline-flex items-center gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-muted)] px-3 py-2 text-xs font-medium text-[var(--text-muted)]">
        <ImageOff className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        Image unavailable
      </span>
    );
  }

  return (
    <>
      <span className={`group/img relative my-2 block ${compact ? "max-w-[140px]" : "w-fit max-w-full mx-auto"}`}>
        <img
          src={resolved}
          alt={alt}
          loading="lazy"
          crossOrigin="use-credentials"
          onError={() => setFailed(true)}
          onClick={(e) => {
            if (disableZoom) return;
            e.preventDefault();
            e.stopPropagation();
            setZoomed(true);
          }}
          className={`rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] object-contain shadow-xs transition ${
            compact
              ? "max-h-20 max-w-[140px]"
              : "max-h-72 max-w-full sm:max-h-80"
          } ${disableZoom ? "" : "cursor-zoom-in hover:border-[var(--brand)]"} ${className ?? ""}`}
        />
        {!compact && !disableZoom && (
          <button
            type="button"
            aria-label={`Zoom image: ${alt}`}
            onClick={(e) => {
              e.preventDefault();
              e.stopPropagation();
              setZoomed(true);
            }}
            className="absolute right-2 bottom-2 inline-flex h-7 w-7 items-center justify-center rounded-lg bg-black/60 text-white opacity-0 backdrop-blur-xs transition group-hover/img:opacity-100 focus:opacity-100"
          >
            <Maximize2 className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        )}
      </span>

      {zoomed &&
        typeof document !== "undefined" &&
        createPortal(
          <AnimatePresence>
            <m.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              role="dialog"
              aria-modal="true"
              aria-label={`Image preview: ${alt}`}
              onClick={(e) => {
                e.stopPropagation();
                setZoomed(false);
              }}
              className="fixed inset-0 z-[100] flex items-center justify-center bg-black/80 p-4 backdrop-blur-xs"
            >
              <button
                type="button"
                aria-label="Close image preview"
                onClick={(e) => {
                  e.stopPropagation();
                  setZoomed(false);
                }}
                className="fixed top-4 right-4 inline-flex h-10 w-10 items-center justify-center rounded-full bg-white/15 text-white transition hover:bg-white/25"
              >
                <X className="h-5 w-5" aria-hidden="true" />
              </button>
              <img
                src={resolved}
                alt={alt}
                crossOrigin="use-credentials"
                onClick={(e) => e.stopPropagation()}
                className="max-h-[90dvh] max-w-[92vw] rounded-2xl bg-[var(--bg-surface)] object-contain shadow-2xl"
              />
            </m.div>
          </AnimatePresence>,
          document.body,
        )}
    </>
  );
}

/**
 * Renders `___` fill-in-the-blank pill slots AND safe inline Anki-style card images
 * (`![alt](/api/v1/images/<24-hex>)`) with click-to-zoom lightbox support.
 */
export function BlankText({
  text,
  revealedAnswer,
  className = "",
  imageClassName,
  compactImages = false,
  disableImageZoom = false,
}: BlankTextProps) {
  if (!text) return null;
  const segments = tokenizeContent(text);
  if (segments.length === 1 && segments[0].kind === "text") {
    return <span className={className}>{text}</span>;
  }

  return (
    <span className={className}>
      {segments.map((seg, idx) => {
        if (seg.kind === "text") {
          return <span key={idx}>{seg.value}</span>;
        }
        if (seg.kind === "image") {
          return (
            <InlineCardImage
              key={idx}
              alt={seg.alt}
              path={seg.path}
              compact={compactImages}
              className={imageClassName}
              disableZoom={disableImageZoom}
            />
          );
        }
        return (
          <span
            key={idx}
            data-testid="fill-blank-slot"
            className={`mx-1 inline-flex min-w-[4.5rem] items-center justify-center rounded-lg border px-2.5 py-0.5 align-baseline text-[0.92em] font-bold transition-colors duration-200 ${
              revealedAnswer
                ? "border-emerald-500/70 bg-emerald-500/20 text-emerald-950 dark:border-emerald-400/70 dark:bg-emerald-500/25 dark:text-emerald-100"
                : "border-dashed border-indigo-400/70 bg-indigo-500/10 text-indigo-700 dark:border-indigo-400/60 dark:bg-indigo-400/15 dark:text-indigo-200"
            }`}
          >
            <AnimatePresence mode="wait" initial={false}>
              {revealedAnswer ? (
                <m.span
                  key="filled"
                  initial={{ opacity: 0, scale: 0.94 }}
                  animate={{ opacity: 1, scale: 1 }}
                  transition={{ duration: 0.14 }}
                >
                  {revealedAnswer}
                </m.span>
              ) : (
                <m.span
                  key="empty"
                  initial={{ opacity: 1 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0, transition: { duration: 0.08 } }}
                  aria-label="blank"
                  className="select-none tracking-widest opacity-70"
                >
                  &nbsp;&nbsp;&nbsp;&nbsp;
                </m.span>
              )}
            </AnimatePresence>
          </span>
        );
      })}
    </span>
  );
}
