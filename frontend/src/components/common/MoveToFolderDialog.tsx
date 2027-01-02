import { useEffect, useMemo, useState } from "react";
import { AnimatePresence, m } from "motion/react";
import {
  Check,
  Folder,
  FolderInput,
  FolderOpen,
  Home,
  Loader2,
  Search,
  X,
} from "lucide-react";
import type { FolderOut } from "../../types/api";

export const ROOT_DESTINATION = "__root__";

interface MoveToFolderDialogProps {
  open: boolean;
  mode: "folder" | "cards";
  itemLabel: string;
  folders: FolderOut[];
  /** Folder ID being moved (excluded along with its descendants to prevent cycles). */
  movingFolderId?: string | null;
  /** Current parent folder ID (null = root) for folder mode, or shared folder ID for cards mode. */
  currentFolderId?: string | null;
  loading?: boolean;
  error?: string | null;
  onConfirm: (destinationFolderId: string | null) => void;
  onCancel: () => void;
}

export function MoveToFolderDialog({
  open,
  mode,
  itemLabel,
  folders,
  movingFolderId = null,
  currentFolderId = null,
  loading = false,
  error = null,
  onConfirm,
  onCancel,
}: MoveToFolderDialogProps) {
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<string>("");

  useEffect(() => {
    if (!open) return;
    setSearch("");
    setSelected("");
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !loading) onCancel();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, loading, onCancel]);

  // Sort alphabetically by full breadcrumb path so hierarchy reads naturally
  const candidateFolders = useMemo(() => {
    const query = search.trim().toLowerCase();
    const sorted = [...folders].sort((a, b) =>
      a.breadcrumb.toLowerCase().localeCompare(b.breadcrumb.toLowerCase()),
    );
    return sorted.filter((f) => {
      if (mode === "folder" && movingFolderId) {
        if (f.id === movingFolderId || f.ancestors.includes(movingFolderId)) {
          return false;
        }
      }
      if (!query) return true;
      return (
        f.name.toLowerCase().includes(query) ||
        f.breadcrumb.toLowerCase().includes(query)
      );
    });
  }, [folders, mode, movingFolderId, search]);

  const isRootCurrent = mode === "folder" && currentFolderId === null;
  const showRootOption =
    mode === "folder" &&
    (!search.trim() || "root library".includes(search.trim().toLowerCase()));

  const selectedIsCurrent =
    (selected === ROOT_DESTINATION && isRootCurrent) ||
    (selected !== "" && selected !== ROOT_DESTINATION && selected === currentFolderId);

  const canConfirm = Boolean(selected) && !selectedIsCurrent && !loading;

  const handleConfirm = () => {
    if (!canConfirm) return;
    onConfirm(selected === ROOT_DESTINATION ? null : selected);
  };

  return (
    <AnimatePresence>
      {open && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="move-dialog-title"
          data-testid="move-to-folder-dialog"
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
        >
          <m.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => !loading && onCancel()}
            className="absolute inset-0 bg-slate-950/50 backdrop-blur-xs"
          />

          <m.div
            initial={{ opacity: 0, scale: 0.95, y: 12 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.95, y: 12 }}
            transition={{ type: "spring", stiffness: 360, damping: 30 }}
            className="surface-elevated relative z-10 flex max-h-[85dvh] w-full max-w-md flex-col overflow-hidden p-5 sm:p-6"
          >
            {/* Header */}
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3">
                <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[var(--brand-soft)] text-[var(--brand)]">
                  <FolderInput className="h-5 w-5" aria-hidden="true" />
                </span>
                <div className="min-w-0">
                  <h2
                    id="move-dialog-title"
                    className="font-display text-base font-bold text-[var(--text-primary)] sm:text-lg"
                  >
                    {mode === "folder" ? "Move Folder" : "Move to Folder"}
                  </h2>
                  <p className="truncate text-xs text-[var(--text-muted)]">
                    {itemLabel}
                  </p>
                </div>
              </div>

              <button
                type="button"
                aria-label="Close move dialog"
                disabled={loading}
                onClick={onCancel}
                className="touch-target -mt-1 -mr-2 inline-flex items-center justify-center rounded-xl text-[var(--text-muted)] transition hover:bg-[var(--bg-muted)] hover:text-[var(--text-primary)]"
              >
                <X className="h-5 w-5" aria-hidden="true" />
              </button>
            </div>

            {/* Search */}
            <div className="relative mt-4">
              <Search
                className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]"
                aria-hidden="true"
              />
              <input
                type="search"
                autoFocus
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter destination folders…"
                aria-label="Filter destination folders"
                className="min-h-[42px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] pr-3 pl-9 text-sm text-[var(--text-primary)] focus:border-[var(--brand)] focus:outline-none"
              />
            </div>

            {/* Destination List */}
            <div
              role="radiogroup"
              aria-label="Destination folder"
              className="thin-scroll mt-3 min-h-[160px] flex-1 space-y-1 overflow-y-auto rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2"
            >
              {showRootOption && (
                <button
                  type="button"
                  role="radio"
                  aria-checked={selected === ROOT_DESTINATION}
                  disabled={isRootCurrent}
                  onClick={() => setSelected(ROOT_DESTINATION)}
                  data-testid="move-dest-root"
                  className={`flex min-h-[42px] w-full items-center justify-between gap-2 rounded-xl px-3 py-2 text-left text-sm transition ${
                    selected === ROOT_DESTINATION
                      ? "bg-[var(--brand-soft)] font-bold text-[var(--brand-text)] ring-1 ring-[var(--brand)]/40"
                      : isRootCurrent
                        ? "cursor-default bg-[var(--bg-muted)]/50 text-[var(--text-muted)]"
                        : "font-semibold text-[var(--text-primary)] hover:bg-[var(--bg-muted)]"
                  }`}
                >
                  <span className="flex min-w-0 items-center gap-2.5">
                    <Home className="h-4 w-4 shrink-0 text-[var(--brand)]" aria-hidden="true" />
                    <span className="truncate">Root Library</span>
                  </span>
                  {isRootCurrent ? (
                    <span className="shrink-0 rounded-md bg-[var(--bg-muted)] px-1.5 py-0.5 text-[10px] font-bold tracking-wide text-[var(--text-muted)] uppercase">
                      Current
                    </span>
                  ) : selected === ROOT_DESTINATION ? (
                    <Check className="h-4 w-4 shrink-0 text-[var(--brand)]" aria-hidden="true" />
                  ) : null}
                </button>
              )}

              {candidateFolders.length === 0 && !showRootOption ? (
                <p className="py-8 text-center text-xs text-[var(--text-muted)]">
                  No matching destination folders found.
                </p>
              ) : (
                candidateFolders.map((folder) => {
                  const isCurrent = folder.id === currentFolderId;
                  const isSelected = selected === folder.id;
                  const indentPx = search.trim() ? 0 : Math.min(folder.depth, 5) * 14;
                  return (
                    <button
                      key={folder.id}
                      type="button"
                      role="radio"
                      aria-checked={isSelected}
                      disabled={isCurrent}
                      onClick={() => setSelected(folder.id)}
                      data-testid={`move-dest-${folder.id}`}
                      className={`flex min-h-[42px] w-full items-center justify-between gap-2 rounded-xl px-3 py-2 text-left text-sm transition ${
                        isSelected
                          ? "bg-[var(--brand-soft)] font-bold text-[var(--brand-text)] ring-1 ring-[var(--brand)]/40"
                          : isCurrent
                            ? "cursor-default bg-[var(--bg-muted)]/50 text-[var(--text-muted)]"
                            : "text-[var(--text-primary)] hover:bg-[var(--bg-muted)]"
                      }`}
                    >
                      <span
                        className="flex min-w-0 flex-1 items-center gap-2"
                        style={{ paddingLeft: indentPx }}
                      >
                        {isSelected ? (
                          <FolderOpen
                            className="h-4 w-4 shrink-0 text-[var(--brand)]"
                            aria-hidden="true"
                          />
                        ) : (
                          <Folder
                            className="h-4 w-4 shrink-0"
                            style={{ color: folder.color || "var(--text-muted)" }}
                            aria-hidden="true"
                          />
                        )}
                        <span className="min-w-0 flex-1">
                          <span className="block truncate font-semibold">{folder.name}</span>
                          {folder.depth > 0 && (
                            <span className="block truncate text-[11px] font-normal text-[var(--text-muted)]">
                              {folder.breadcrumb}
                            </span>
                          )}
                        </span>
                      </span>
                      {isCurrent ? (
                        <span className="shrink-0 rounded-md bg-[var(--bg-muted)] px-1.5 py-0.5 text-[10px] font-bold tracking-wide text-[var(--text-muted)] uppercase">
                          Current
                        </span>
                      ) : isSelected ? (
                        <Check className="h-4 w-4 shrink-0 text-[var(--brand)]" aria-hidden="true" />
                      ) : null}
                    </button>
                  );
                })
              )}
            </div>

            {error && (
              <p
                role="alert"
                className="mt-3 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs font-medium text-rose-700 dark:text-rose-200"
              >
                {error}
              </p>
            )}

            {/* Footer */}
            <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
              <button
                type="button"
                disabled={loading}
                onClick={onCancel}
                className="touch-target rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2 text-sm font-semibold text-[var(--text-primary)] transition hover:bg-[var(--bg-muted)]"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={!canConfirm}
                onClick={handleConfirm}
                data-testid="move-confirm-btn"
                className="touch-target inline-flex items-center justify-center gap-2 rounded-xl bg-[var(--brand)] px-5 py-2 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {loading ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                    Moving…
                  </>
                ) : (
                  <>
                    <FolderInput className="h-4 w-4" aria-hidden="true" />
                    Move Here
                  </>
                )}
              </button>
            </div>
          </m.div>
        </div>
      )}
    </AnimatePresence>
  );
}
