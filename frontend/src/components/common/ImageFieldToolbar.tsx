import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, m } from "motion/react";
import { ImagePlus, Loader2, Search, X } from "lucide-react";
import {
  appendImageMarkdown,
  embedImageFromSearchResult,
  extractImageTokens,
  isAcceptedImageFile,
  removeImageToken,
  resolveImageUrl,
  searchPublicImages,
  uploadImageFile,
} from "../../lib/images";
import type { ImageSearchResult } from "../../types/api";

interface ImageSearchModalProps {
  open: boolean;
  initialQuery?: string;
  onClose: () => void;
  onSelectEmbedded: (markdown: string) => void;
}

export function ImageSearchModal({
  open,
  initialQuery = "",
  onClose,
  onSelectEmbedded,
}: ImageSearchModalProps) {
  const [query, setQuery] = useState(initialQuery);
  const [results, setResults] = useState<ImageSearchResult[]>([]);
  const [searching, setSearching] = useState(false);
  const [embeddingUrl, setEmbeddingUrl] = useState<string | null>(null);
  const [hasSearched, setHasSearched] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setQuery(initialQuery);
      setErrorMsg(null);
    }
  }, [open, initialQuery]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  const handleSearch = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const q = query.trim();
    if (q.length < 2) {
      setErrorMsg("Enter at least 2 characters to search.");
      return;
    }
    setErrorMsg(null);
    setSearching(true);
    setHasSearched(true);
    try {
      const res = await searchPublicImages(q, 8);
      setResults(res.results);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not search images right now.");
      setResults([]);
    } finally {
      setSearching(false);
    }
  };

  const handleEmbed = async (item: ImageSearchResult) => {
    setEmbeddingUrl(item.image_url);
    setErrorMsg(null);
    try {
      const saved = await embedImageFromSearchResult(item, item.title);
      onSelectEmbedded(saved.markdown);
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not embed that image.");
    } finally {
      setEmbeddingUrl(null);
    }
  };

  if (!open || typeof document === "undefined") return null;

  return createPortal(
    <AnimatePresence>
      <m.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        className="fixed inset-0 z-[90] flex items-center justify-center bg-black/55 p-4 backdrop-blur-xs"
        onClick={onClose}
      >
        <m.div
          role="dialog"
          aria-modal="true"
          aria-label="Search existing images"
          initial={{ opacity: 0, scale: 0.96, y: 12 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.96 }}
          onClick={(e) => e.stopPropagation()}
          className="surface-elevated flex max-h-[85dvh] w-full max-w-2xl flex-col overflow-hidden rounded-3xl border border-[var(--border-subtle)]"
        >
          <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-5 py-4">
            <div>
              <h2 className="text-base font-bold text-[var(--text-primary)]">
                Find &amp; Embed Image
              </h2>
              <p className="text-xs text-[var(--text-muted)]">
                Searches existing public images on Wikimedia Commons (no image generation).
              </p>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close image search"
              className="inline-flex h-9 w-9 items-center justify-center rounded-xl text-[var(--text-muted)] hover:bg-[var(--bg-muted)] hover:text-[var(--text-primary)]"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          <form onSubmit={(e) => void handleSearch(e)} className="flex gap-2 border-b border-[var(--border-subtle)] p-4">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]" aria-hidden="true" />
              <input
                autoFocus
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="e.g. human heart diagram, mitochondria, Eiffel Tower"
                className="min-h-[42px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] pr-3 pl-9 text-sm focus:border-[var(--brand)] focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={searching}
              className="inline-flex min-h-[42px] items-center gap-1.5 rounded-xl bg-[var(--brand)] px-4 text-sm font-bold text-white hover:bg-[var(--brand-hover)] disabled:opacity-50"
            >
              {searching ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
              Search
            </button>
          </form>

          <div className="thin-scroll flex-1 overflow-y-auto p-4">
            {errorMsg && (
              <p role="alert" className="mb-3 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs font-medium text-rose-700 dark:text-rose-200">
                {errorMsg}
              </p>
            )}

            {searching ? (
              <div className="flex h-44 items-center justify-center gap-2 text-sm text-[var(--text-muted)]">
                <Loader2 className="h-5 w-5 animate-spin text-[var(--brand)]" />
                Searching images…
              </div>
            ) : results.length === 0 ? (
              <div className="flex h-44 flex-col items-center justify-center text-center text-sm text-[var(--text-muted)]">
                <p>
                  {hasSearched
                    ? "No matching images found. Try a broader search phrase."
                    : "Search for a diagram, photo, flag, or map to embed into this card."}
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                {results.map((item) => {
                  const busy = embeddingUrl === item.image_url;
                  return (
                    <button
                      key={item.image_url}
                      type="button"
                      disabled={Boolean(embeddingUrl)}
                      onClick={() => void handleEmbed(item)}
                      className="group flex flex-col overflow-hidden rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-left transition hover:border-[var(--brand)] disabled:opacity-60"
                    >
                      <div className="relative flex aspect-[4/3] w-full items-center justify-center overflow-hidden bg-[var(--bg-muted)]">
                        <img
                          src={item.thumbnail_url}
                          alt={item.title}
                          loading="lazy"
                          className="h-full w-full object-contain"
                        />
                        {busy && (
                          <div className="absolute inset-0 flex items-center justify-center bg-black/45 text-white">
                            <Loader2 className="h-6 w-6 animate-spin" />
                          </div>
                        )}
                      </div>
                      <div className="space-y-0.5 p-2.5">
                        <p className="line-clamp-1 text-xs font-semibold text-[var(--text-primary)] group-hover:text-[var(--brand)]">
                          {item.title}
                        </p>
                        {item.attribution && (
                          <p className="line-clamp-1 text-[10px] text-[var(--text-muted)]">
                            {item.attribution}
                          </p>
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </m.div>
      </m.div>
    </AnimatePresence>,
    document.body,
  );
}

interface ImageFieldToolbarProps {
  value: string;
  onChange: (nextValue: string) => void;
  label?: string;
  defaultSearchQuery?: string;
  compact?: boolean;
  onError?: (message: string) => void;
}

export function ImageFieldToolbar({
  value,
  onChange,
  label = "Image",
  defaultSearchQuery = "",
  compact = false,
  onError,
}: ImageFieldToolbarProps) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const tokens = extractImageTokens(value);

  const reportError = (msg: string) => {
    setLocalError(msg);
    onError?.(msg);
  };

  const handleFilePicked = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (fileRef.current) fileRef.current.value = "";
    if (!file) return;
    if (!isAcceptedImageFile(file)) {
      reportError("Please choose a PNG, JPG, WebP, or GIF image.");
      return;
    }
    setLocalError(null);
    setUploading(true);
    try {
      const saved = await uploadImageFile(file, file.name.replace(/\.[^.]+$/, ""));
      onChange(appendImageMarkdown(value, saved.markdown));
    } catch (err) {
      reportError(err instanceof Error ? err.message : "Image upload failed.");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-1.5">
        <input
          ref={fileRef}
          type="file"
          accept="image/png,image/jpeg,image/webp,image/gif"
          className="sr-only"
          aria-label={`Upload ${label}`}
          onChange={(e) => void handleFilePicked(e)}
        />
        <button
          type="button"
          disabled={uploading}
          onClick={() => fileRef.current?.click()}
          className={`inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] font-semibold text-[var(--text-secondary)] transition hover:border-[var(--brand)] hover:text-[var(--brand)] disabled:opacity-50 ${
            compact ? "min-h-[28px] px-2 text-[11px]" : "min-h-[32px] px-2.5 text-xs"
          }`}
        >
          {uploading ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          ) : (
            <ImagePlus className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          {uploading ? "Uploading…" : "Add image"}
        </button>

        <button
          type="button"
          onClick={() => {
            setLocalError(null);
            setSearchOpen(true);
          }}
          className={`inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] font-semibold text-[var(--text-secondary)] transition hover:border-[var(--brand)] hover:text-[var(--brand)] ${
            compact ? "min-h-[28px] px-2 text-[11px]" : "min-h-[32px] px-2.5 text-xs"
          }`}
        >
          <Search className="h-3.5 w-3.5" aria-hidden="true" />
          Search image
        </button>
      </div>

      {localError && (
        <p role="alert" className="text-[11px] font-medium text-rose-600 dark:text-rose-300">
          {localError}
        </p>
      )}

      {tokens.length > 0 && (
        <div className="flex flex-wrap gap-2 pt-1">
          {tokens.map((tok) => {
            const url = resolveImageUrl(tok.path);
            if (!url) return null;
            return (
              <div
                key={tok.fullMatch}
                className="relative flex items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-1.5 pr-7"
              >
                <img
                  src={url}
                  alt={tok.alt}
                  crossOrigin="use-credentials"
                  className="h-10 w-10 rounded-lg object-cover bg-[var(--bg-muted)]"
                />
                <span className="max-w-[120px] truncate text-[11px] font-medium text-[var(--text-secondary)]">
                  {tok.alt}
                </span>
                <button
                  type="button"
                  aria-label={`Remove image ${tok.alt}`}
                  onClick={() => onChange(removeImageToken(value, tok.fullMatch))}
                  className="absolute top-1 right-1 inline-flex h-5 w-5 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-rose-500/15 hover:text-rose-600"
                >
                  <X className="h-3 w-3" aria-hidden="true" />
                </button>
              </div>
            );
          })}
        </div>
      )}

      <ImageSearchModal
        open={searchOpen}
        initialQuery={defaultSearchQuery}
        onClose={() => setSearchOpen(false)}
        onSelectEmbedded={(markdown) => onChange(appendImageMarkdown(value, markdown))}
      />
    </div>
  );
}

/**
 * Paste handler helper allowing users to Ctrl+V / Cmd+V screenshots straight into a field.
 */
export async function handlePasteImageIntoField(
  e: React.ClipboardEvent<HTMLInputElement | HTMLTextAreaElement>,
  currentValue: string,
  onChange: (nextValue: string) => void,
  onError?: (message: string) => void,
): Promise<boolean> {
  const items = e.clipboardData?.items;
  if (!items) return false;
  for (const item of Array.from(items)) {
    if (item.kind === "file" && item.type.startsWith("image/")) {
      const file = item.getAsFile();
      if (!file) continue;
      if (!isAcceptedImageFile(file)) {
        onError?.("Pasted image must be PNG, JPG, WebP, or GIF.");
        return true;
      }
      e.preventDefault();
      try {
        const saved = await uploadImageFile(file, "pasted-image");
        onChange(appendImageMarkdown(currentValue, saved.markdown));
      } catch (err) {
        onError?.(err instanceof Error ? err.message : "Could not upload pasted image.");
      }
      return true;
    }
  }
  return false;
}
