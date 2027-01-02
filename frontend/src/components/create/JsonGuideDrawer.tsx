import { useState } from "react";
import { AnimatePresence, m } from "motion/react";
import { Check, Copy, X } from "lucide-react";
import { buildAiCopyPrompt, JSON_SCHEMA_EXAMPLE_TEXT } from "../../lib/jsonGuide";

interface JsonGuideDrawerProps {
  open: boolean;
  onClose: () => void;
}

export function JsonGuideDrawer({ open, onClose }: JsonGuideDrawerProps) {
  const [copied, setCopied] = useState(false);

  const handleCopyPrompt = async () => {
    try {
      await navigator.clipboard.writeText(buildAiCopyPrompt());
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2200);
    } catch {
      // ignore clipboard restrictions
    }
  };

  return (
    <AnimatePresence>
      {open && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center sm:items-center sm:p-4"
          role="dialog"
          aria-modal="true"
          aria-label="JSON Format & AI Prompt Guide"
          data-testid="json-guide-modal"
        >
          <m.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            className="absolute inset-0 bg-slate-950/50 backdrop-blur-xs"
          />
          <m.div
            initial={{ opacity: 0, y: 24, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 24, scale: 0.98 }}
            transition={{ type: "spring", stiffness: 360, damping: 32 }}
            className="surface-elevated relative z-10 flex max-h-[88dvh] w-full max-w-2xl flex-col overflow-hidden rounded-t-3xl sm:rounded-2xl"
          >
            <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-5 py-4">
              <div>
                <h2 className="text-base font-bold text-[var(--text-primary)]">
                  JSON Format &amp; AI Prompt Guide
                </h2>
                <p className="text-xs text-[var(--text-muted)]">
                  Paste into any external LLM or upload a `.json` file directly.
                </p>
              </div>
              <button
                type="button"
                onClick={onClose}
                aria-label="Close guide"
                className="touch-target inline-flex items-center justify-center rounded-xl text-[var(--text-muted)] hover:bg-[var(--bg-muted)]"
              >
                <X className="h-5 w-5" aria-hidden="true" />
              </button>
            </div>

            <div className="thin-scroll flex-1 space-y-4 overflow-y-auto p-5 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-indigo-400/30 bg-indigo-500/8 p-4">
                <p className="text-xs font-medium text-[var(--text-primary)]">
                  Want to prepare an importable deck using your favorite AI chat tool? Copy the format instructions in one click.
                </p>
                <button
                  type="button"
                  onClick={() => void handleCopyPrompt()}
                  className="touch-target inline-flex items-center gap-2 rounded-xl bg-[var(--brand)] px-4 py-2 text-xs font-bold text-white transition hover:bg-[var(--brand-hover)]"
                >
                  {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
                  {copied ? "Copied!" : "Copy AI Instructions + Schema"}
                </button>
              </div>

              <div className="space-y-2">
                <h3 className="text-xs font-bold tracking-wider text-[var(--text-secondary)] uppercase">
                  Field Rules
                </h3>
                <ul className="space-y-1.5 text-xs leading-relaxed text-[var(--text-secondary)]">
                  <li>
                    <code className="rounded bg-[var(--bg-muted)] px-1 font-mono">questions</code>: Non-empty root array of question objects.
                  </li>
                  <li>
                    <code className="rounded bg-[var(--bg-muted)] px-1 font-mono">type</code>: Must be <code className="font-mono">"mcq"</code> or <code className="font-mono">"qa"</code>.
                  </li>
                  <li>
                    <code className="rounded bg-[var(--bg-muted)] px-1 font-mono">question_text</code>: Required for MCQ; use <code className="font-mono">___</code> (three underscores) for fill-in-the-blank pill rendering.
                  </li>
                  <li>
                    <code className="rounded bg-[var(--bg-muted)] px-1 font-mono">options</code>: Strictly <strong>2 to 6</strong> items, with <strong>strictly 1</strong> option set to <code className="font-mono">"is_correct": true</code>. Optional <code className="font-mono">explanation</code> is hidden cleanly if empty/null.
                  </li>
                  <li>
                    <code className="rounded bg-[var(--bg-muted)] px-1 font-mono">front</code> / <code className="font-mono">back</code>: Required non-empty strings for Q/A flashcards.
                  </li>
                </ul>
              </div>

              <div>
                <h3 className="mb-2 text-xs font-bold tracking-wider text-[var(--text-secondary)] uppercase">
                  Exact Supported Schema
                </h3>
                <pre className="thin-scroll overflow-x-auto rounded-2xl border border-[var(--border-subtle)] bg-slate-950 p-4 font-mono text-xs leading-relaxed text-slate-100">
                  {JSON_SCHEMA_EXAMPLE_TEXT}
                </pre>
              </div>
            </div>
          </m.div>
        </div>
      )}
    </AnimatePresence>
  );
}
