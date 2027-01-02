import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, m } from "motion/react";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Folder,
  FolderOpen,
  FolderTree,
  Loader2,
  PackagePlus,
  RotateCcw,
  Upload,
} from "lucide-react";
import { BlankText } from "../study/BlankText";
import { ApiClientError, apiFetch } from "../../lib/apiClient";
import { patchFolderAndDashboardDeltas } from "../../lib/cachePatch";
import { useUiStore } from "../../stores/uiStore";
import type {
  AnkiImportCommitResponse,
  AnkiImportPreviewResponse,
  AnkiPreviewCard,
  AnkiPreviewFolder,
  AnkiPreviewFolderNode,
  FolderOut,
} from "../../types/api";

const MAX_DISPLAY_PREVIEW_CARDS = 120;
const OPTION_LABELS = ["A", "B", "C", "D", "E", "F"];
const PROCESSING_STAGES = [
  "Reading your flashcard deck…",
  "Organizing folders and cards…",
];

function collectSubtreeKeys(node: AnkiPreviewFolderNode): string[] {
  const keys = [node.key];
  for (const child of node.children) {
    keys.push(...collectSubtreeKeys(child));
  }
  return keys;
}

function FolderPreviewTree({
  nodes,
  excludedFolders,
  onToggleFolder,
  activeCountsByFolder,
}: {
  nodes: AnkiPreviewFolderNode[];
  excludedFolders: Set<string>;
  onToggleFolder: (node: AnkiPreviewFolderNode) => void;
  activeCountsByFolder: Map<string, number>;
}) {
  return (
    <ul className="space-y-1" role="tree" aria-label="Detected deck folders">
      {nodes.map((node) => {
        const isExcluded = excludedFolders.has(node.key);
        const subtreeKeys = collectSubtreeKeys(node);
        const selectedCount = subtreeKeys.reduce(
          (acc, k) => acc + (activeCountsByFolder.get(k) ?? 0),
          0,
        );
        return (
          <li key={node.key} role="treeitem">
            <label
              className={`flex min-h-[40px] cursor-pointer items-center justify-between gap-2 rounded-xl px-2.5 py-1.5 text-sm transition ${
                isExcluded
                  ? "bg-[var(--bg-muted)]/40 text-[var(--text-muted)] opacity-65"
                  : "hover:bg-[var(--bg-muted)]/70 text-[var(--text-primary)]"
              }`}
            >
              <span className="flex min-w-0 flex-1 items-center gap-2">
                <input
                  type="checkbox"
                  checked={!isExcluded}
                  onChange={() => onToggleFolder(node)}
                  className="h-4 w-4 shrink-0 rounded accent-indigo-600"
                />
                {node.children.length > 0 ? (
                  <FolderOpen
                    className="h-4 w-4 shrink-0 text-[var(--brand)]"
                    aria-hidden="true"
                  />
                ) : (
                  <Folder
                    className="h-4 w-4 shrink-0 text-[var(--text-muted)]"
                    aria-hidden="true"
                  />
                )}
                <span className="truncate font-semibold">{node.name}</span>
              </span>
              <span className="shrink-0 rounded-lg bg-[var(--bg-muted)] px-2 py-0.5 text-[11px] font-bold text-[var(--text-secondary)] tabular-nums">
                {selectedCount} {selectedCount === 1 ? "card" : "cards"}
              </span>
            </label>
            {node.children.length > 0 && (
              <div className="ml-5 mt-0.5 border-l border-[var(--border-subtle)] pl-2">
                <FolderPreviewTree
                  nodes={node.children}
                  excludedFolders={excludedFolders}
                  onToggleFolder={onToggleFolder}
                  activeCountsByFolder={activeCountsByFolder}
                />
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function CardPreviewItem({
  card,
  folderName,
  excluded,
  onToggle,
}: {
  card: AnkiPreviewCard;
  folderName: string;
  excluded: boolean;
  onToggle: () => void;
}) {
  const isMcq = card.type === "mcq";
  const options = card.options ?? [];
  const correctOpt = options.find((o) => o.is_correct);
  const nonEmptyExplanations = options
    .map((opt, idx) => ({ opt, label: OPTION_LABELS[idx] ?? String(idx + 1) }))
    .filter(({ opt }) => typeof opt.explanation === "string" && opt.explanation.trim().length > 0);

  return (
    <div
      data-testid={`anki-preview-card-${card.key}`}
      className={`rounded-2xl border p-4 transition ${
        excluded
          ? "border-[var(--border-subtle)] bg-[var(--bg-muted)]/35 opacity-60"
          : "border-[var(--border-subtle)] bg-[var(--bg-canvas)]"
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          <span
            className={`rounded-md px-2 py-0.5 font-bold uppercase ${
              isMcq
                ? "bg-indigo-500/12 text-indigo-700 dark:bg-indigo-400/20 dark:text-indigo-200"
                : "bg-violet-500/12 text-violet-700 dark:bg-violet-400/20 dark:text-violet-200"
            }`}
          >
            {isMcq ? `MCQ · ${options.length}` : "Q/A"}
          </span>
          <span className="max-w-[240px] truncate rounded-md bg-[var(--bg-muted)] px-2 py-0.5 font-medium text-[var(--text-secondary)]">
            {folderName}
          </span>
          {card.warnings.length > 0 && (
            <span className="inline-flex items-center gap-1 rounded-md bg-amber-500/12 px-2 py-0.5 font-medium text-amber-800 dark:text-amber-200">
              <AlertTriangle className="h-3 w-3" aria-hidden="true" />
              {card.warnings[0]}
            </span>
          )}
        </div>

        <label className="inline-flex min-h-[32px] cursor-pointer items-center gap-1.5 text-xs font-semibold text-[var(--text-secondary)]">
          <input
            type="checkbox"
            checked={!excluded}
            onChange={onToggle}
            aria-label={excluded ? "Include card" : "Exclude card"}
            className="h-4 w-4 rounded accent-indigo-600"
          />
          {excluded ? "Skipped" : "Include"}
        </label>
      </div>

      {isMcq ? (
        <div className="mt-3 space-y-2.5">
          <p className="text-sm font-semibold text-[var(--text-primary)]">
            <BlankText text={card.question_text ?? ""} />
          </p>
          <div className="grid gap-1.5 sm:grid-cols-2">
            {options.map((opt, idx) => (
              <div
                key={opt.id ?? idx}
                className={`flex items-start gap-2 rounded-xl border px-3 py-2 text-xs ${
                  opt.is_correct
                    ? "border-emerald-500/45 bg-emerald-500/10 text-emerald-950 dark:text-emerald-100"
                    : "border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-secondary)]"
                }`}
              >
                <span
                  className={`inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-md text-[10px] font-bold ${
                    opt.is_correct
                      ? "bg-emerald-600 text-white"
                      : "bg-[var(--bg-muted)] text-[var(--text-secondary)]"
                  }`}
                >
                  {OPTION_LABELS[idx] ?? idx + 1}
                </span>
                <span className="min-w-0 flex-1 font-medium">
                  <BlankText text={opt.text} compactImages />
                </span>
                {opt.is_correct && (
                  <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600 dark:text-emerald-300" aria-hidden="true" />
                )}
              </div>
            ))}
          </div>
          {nonEmptyExplanations.length > 0 && (
            <div className="space-y-1 border-t border-[var(--border-subtle)] pt-2">
              {nonEmptyExplanations.map(({ opt, label }) => (
                <p key={opt.id ?? label} className="text-xs leading-relaxed text-[var(--text-secondary)]">
                  <span className="font-bold text-[var(--text-primary)]">{label}: </span>
                  <BlankText text={opt.explanation!.trim()} compactImages />
                </p>
              ))}
            </div>
          )}
          {!correctOpt && (
            <p className="text-xs text-rose-600">Missing correct answer option.</p>
          )}
        </div>
      ) : (
        <div className="mt-3 grid gap-2.5 sm:grid-cols-2">
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
            <span className="text-[10px] font-bold tracking-wider text-[var(--text-muted)] uppercase">
              Front
            </span>
            <p className="mt-1 whitespace-pre-line text-sm font-semibold text-[var(--text-primary)]">
              <BlankText text={card.front ?? ""} compactImages />
            </p>
          </div>
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
            <span className="text-[10px] font-bold tracking-wider text-[var(--text-muted)] uppercase">
              Back
            </span>
            <p className="mt-1 whitespace-pre-line text-sm text-[var(--text-secondary)]">
              <BlankText text={card.back ?? ""} compactImages />
            </p>
          </div>
        </div>
      )}
    </div>
  );
}

export function AnkiImportPanel({
  folders,
  defaultFolderId,
}: {
  folders: FolderOut[];
  defaultFolderId: string;
}) {
  const queryClient = useQueryClient();
  const pushToast = useUiStore((s) => s.pushToast);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [dragging, setDragging] = useState(false);
  const [parsing, setParsing] = useState(false);
  const [processingStageIdx, setProcessingStageIdx] = useState(0);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [preview, setPreview] = useState<AnkiImportPreviewResponse | null>(null);
  const [parentFolderId, setParentFolderId] = useState(defaultFolderId || "");
  const [rootRename, setRootRename] = useState("");
  const [mergeExisting, setMergeExisting] = useState(true);
  const [excludedFolders, setExcludedFolders] = useState<Set<string>>(new Set());
  const [excludedCards, setExcludedCards] = useState<Set<string>>(new Set());
  const [showAllCards, setShowAllCards] = useState(false);

  const [committing, setCommitting] = useState(false);
  const [liveProgress, setLiveProgress] = useState<{
    inserted: number;
    total: number;
    message: string;
  } | null>(null);
  const [result, setResult] = useState<AnkiImportCommitResponse | null>(null);

  // Sync destination when navigating from a specific folder or subfolder ("Import Anki")
  useEffect(() => {
    setParentFolderId(defaultFolderId || "");
  }, [defaultFolderId]);

  const selectedDestinationFolder = useMemo(
    () => folders.find((f) => f.id === parentFolderId) ?? null,
    [folders, parentFolderId],
  );

  // Rotate human-friendly progress copy while parsing
  useEffect(() => {
    if (!parsing) {
      setProcessingStageIdx(0);
      return;
    }
    const timer = window.setInterval(() => {
      setProcessingStageIdx((i) => Math.min(PROCESSING_STAGES.length - 1, i + 1));
    }, 900);
    return () => window.clearInterval(timer);
  }, [parsing]);

  // Listen for live progress events during large imports
  useEffect(() => {
    if (!committing) return;
    const onProgress = (e: Event) => {
      const detail = (
        e as CustomEvent<{
          status: string;
          inserted: number;
          total: number;
          message: string;
        }>
      ).detail;
      if (detail.status === "running") {
        setLiveProgress({
          inserted: detail.inserted,
          total: detail.total,
          message: detail.message,
        });
      }
    };
    window.addEventListener("memoriq:anki-import", onProgress);
    return () => window.removeEventListener("memoriq:anki-import", onProgress);
  }, [committing]);

  const folderByKey = useMemo(() => {
    const map = new Map<string, AnkiPreviewFolder>();
    for (const f of preview?.folders ?? []) {
      map.set(f.key, f);
    }
    return map;
  }, [preview]);

  const activeCountsByFolder = useMemo(() => {
    const counts = new Map<string, number>();
    for (const c of preview?.cards ?? []) {
      if (excludedFolders.has(c.folder_key) || excludedCards.has(c.key)) continue;
      counts.set(c.folder_key, (counts.get(c.folder_key) ?? 0) + 1);
    }
    return counts;
  }, [preview, excludedFolders, excludedCards]);

  const selectedCardsCount = useMemo(() => {
    let total = 0;
    for (const c of preview?.cards ?? []) {
      if (!excludedFolders.has(c.folder_key) && !excludedCards.has(c.key)) {
        total += 1;
      }
    }
    return total;
  }, [preview, excludedFolders, excludedCards]);

  const handleToggleFolder = (node: AnkiPreviewFolderNode) => {
    const subtreeKeys = collectSubtreeKeys(node);
    setExcludedFolders((prev) => {
      const next = new Set(prev);
      const currentlyExcluded = next.has(node.key);
      for (const k of subtreeKeys) {
        if (currentlyExcluded) next.delete(k);
        else next.add(k);
      }
      return next;
    });
  };

  const handleToggleCard = (cardKey: string) => {
    setExcludedCards((prev) => {
      const next = new Set(prev);
      if (next.has(cardKey)) next.delete(cardKey);
      else next.add(cardKey);
      return next;
    });
  };

  const resetAll = () => {
    setPreview(null);
    setErrorMsg(null);
    setResult(null);
    setExcludedFolders(new Set());
    setExcludedCards(new Set());
    setRootRename("");
    setShowAllCards(false);
    setLiveProgress(null);
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const uploadForPreview = async (file: File) => {
    if (!file.name.toLowerCase().endsWith(".apkg")) {
      setErrorMsg("Please select an Anki deck package (.apkg file).");
      return;
    }
    if (file.size > 25 * 1024 * 1024) {
      setErrorMsg("That file is larger than 25 MB. Please split the deck into smaller files.");
      return;
    }

    setErrorMsg(null);
    setResult(null);
    setPreview(null);
    setParsing(true);
    setProcessingStageIdx(0);

    const formData = new FormData();
    formData.append("file", file);

    try {
      const data = await apiFetch<AnkiImportPreviewResponse>("/anki/import/preview", {
        method: "POST",
        body: formData,
        isFormData: true,
      });
      setPreview(data);
      setExcludedFolders(new Set());
      setExcludedCards(new Set());
      setRootRename(data.root_folder_names.length === 1 ? data.root_folder_names[0] : "");
      setShowAllCards(false);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg("We couldn't read that deck file. Please try again.");
      }
    } finally {
      setParsing(false);
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) void uploadForPreview(file);
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) void uploadForPreview(file);
  };

  const handleCommit = async () => {
    if (!preview || selectedCardsCount === 0 || committing) return;
    setErrorMsg(null);
    setCommitting(true);
    setLiveProgress(null);

    const singleRootOriginal =
      preview.root_folder_names.length === 1 ? preview.root_folder_names[0] : "";
    const trimmedRename = rootRename.trim();
    const shouldSendRename =
      trimmedRename.length > 0 && trimmedRename !== singleRootOriginal;

    try {
      const res = await apiFetch<AnkiImportCommitResponse>("/anki/import/commit", {
        method: "POST",
        body: {
          preview_token: preview.preview_token,
          parent_folder_id: parentFolderId || null,
          root_rename: shouldSendRename ? trimmedRename : null,
          merge_existing: mergeExisting,
          excluded_folder_keys: Array.from(excludedFolders),
          excluded_card_keys: Array.from(excludedCards),
        },
      });

      patchFolderAndDashboardDeltas(queryClient, res.folder_deltas);
      void queryClient.invalidateQueries({ queryKey: ["folders"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      void queryClient.invalidateQueries({ queryKey: ["questions"] });
      if (res.notification_created) {
        void queryClient.invalidateQueries({ queryKey: ["notifications"] });
      }

      setResult(res);
      setPreview(null);
      pushToast({
        title: `Imported ${res.imported_questions_count} card(s)`,
        description:
          res.created_folders_count > 0
            ? `Added ${res.created_folders_count} new folder(s) to your library.`
            : "Added to your existing folders.",
        variant: "success",
        action: res.primary_folder_id
          ? { label: "Open Folder", to: `/folders/${res.primary_folder_id}` }
          : undefined,
      });
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg("We couldn't import your deck right now. Please try again.");
      }
    } finally {
      setCommitting(false);
      setLiveProgress(null);
    }
  };

  const visibleCards = useMemo(() => {
    const all = preview?.cards ?? [];
    if (showAllCards || all.length <= MAX_DISPLAY_PREVIEW_CARDS) return all;
    return all.slice(0, MAX_DISPLAY_PREVIEW_CARDS);
  }, [preview, showAllCards]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-bold text-[var(--text-primary)]">
            Import Anki Deck
          </h2>
          <p className="text-xs text-[var(--text-muted)]">
            Bring your existing `.apkg` decks into Memoriq with nested folders intact.
          </p>
        </div>
        {(preview || result) && (
          <button
            type="button"
            onClick={resetAll}
            className="touch-target inline-flex items-center gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 py-2 text-xs font-semibold text-[var(--text-secondary)] hover:bg-[var(--bg-muted)]"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            Choose another file
          </button>
        )}
      </div>

      {/* Completion State */}
      {result && (
        <div
          data-testid="anki-import-success"
          className="space-y-4 rounded-2xl border border-emerald-500/30 bg-emerald-500/10 p-5"
        >
          <div className="flex items-start gap-3">
            <CheckCircle2 className="mt-0.5 h-6 w-6 shrink-0 text-emerald-600 dark:text-emerald-300" aria-hidden="true" />
            <div className="space-y-1">
              <h3 className="text-base font-bold text-emerald-950 dark:text-emerald-100">
                Deck imported successfully
              </h3>
              <p className="text-sm text-emerald-900/90 dark:text-emerald-200">
                Added <strong>{result.imported_questions_count}</strong> card(s) across{" "}
                <strong>{result.created_folders_count + result.merged_folders_count}</strong>{" "}
                folder(s)
                {result.merged_folders_count > 0
                  ? ` (${result.merged_folders_count} merged into existing folders)`
                  : ""}
                . All cards are ready for review right now.
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            {result.primary_folder_id && (
              <Link
                to={`/folders/${result.primary_folder_id}`}
                className="touch-target inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-bold text-white hover:bg-emerald-700"
              >
                <FolderOpen className="h-4 w-4" aria-hidden="true" />
                Open {result.primary_folder_name || "Folder"}
              </Link>
            )}
            <button
              type="button"
              onClick={resetAll}
              className="touch-target inline-flex items-center gap-2 rounded-xl border border-emerald-600/35 bg-[var(--bg-surface)] px-4 py-2.5 text-sm font-semibold text-emerald-900 hover:bg-emerald-500/10 dark:text-emerald-200"
            >
              Import another deck
            </button>
          </div>
        </div>
      )}

      {/* Upload Dropzone & Processing State */}
      {!preview && !result && (
        <div className="space-y-4">
          {folders.length > 0 && (
            <div className="flex flex-col gap-2 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex min-w-0 items-center gap-2.5">
                <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-[var(--brand-soft)] text-[var(--brand)]">
                  {selectedDestinationFolder ? (
                    <FolderOpen className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <Folder className="h-4 w-4" aria-hidden="true" />
                  )}
                </span>
                <div className="min-w-0">
                  <p className="text-[10px] font-bold tracking-wider text-[var(--text-muted)] uppercase">
                    Import Into
                  </p>
                  <p
                    data-testid="anki-destination-label"
                    className="truncate text-sm font-semibold text-[var(--text-primary)]"
                  >
                    {selectedDestinationFolder
                      ? selectedDestinationFolder.breadcrumb
                      : "Root Library"}
                  </p>
                </div>
              </div>
              <select
                value={parentFolderId}
                onChange={(e) => setParentFolderId(e.target.value)}
                aria-label="Choose import destination folder"
                data-testid="anki-preupload-destination"
                className="min-h-[40px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-xs font-semibold text-[var(--text-primary)] focus:border-[var(--brand)] focus:outline-none sm:w-auto sm:min-w-[210px] sm:max-w-[300px]"
              >
                <option value="">Root Library</option>
                {folders.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.breadcrumb}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={handleDrop}
            data-testid="anki-dropzone"
            className={`flex min-h-[220px] flex-col items-center justify-center rounded-2xl border-2 border-dashed p-6 text-center transition ${
              dragging
                ? "border-[var(--brand)] bg-[var(--brand-soft)]/60"
                : "border-[var(--border-strong)] bg-[var(--bg-canvas)]"
            }`}
          >
            <AnimatePresence mode="wait" initial={false}>
              {parsing ? (
                <m.div
                  key="processing"
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -6 }}
                  className="space-y-3"
                >
                  <Loader2
                    className="mx-auto h-9 w-9 animate-spin text-[var(--brand)]"
                    aria-hidden="true"
                  />
                  <p className="text-sm font-bold text-[var(--text-primary)]">
                    {PROCESSING_STAGES[processingStageIdx]}
                  </p>
                  <p className="text-xs text-[var(--text-muted)]">
                    This only takes a moment — we&apos;ll show you a preview before saving anything.
                  </p>
                </m.div>
              ) : (
                <m.div
                  key="idle"
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0 }}
                  className="space-y-3"
                >
                  <span className="mx-auto inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--brand-soft)] text-[var(--brand)]">
                    <PackagePlus className="h-6 w-6" aria-hidden="true" />
                  </span>
                  <div>
                    <p className="text-sm font-bold text-[var(--text-primary)]">
                      Drop your Anki `.apkg` file here
                    </p>
                    <p className="mt-1 text-xs text-[var(--text-muted)]">
                      Supports basic cards, cloze cards, embedded images, and nested decks (up to 25 MB).
                    </p>
                  </div>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".apkg"
                    aria-label="Choose Anki deck file"
                    onChange={handleFileChange}
                    className="sr-only"
                    data-testid="anki-file-input"
                  />
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    className="touch-target inline-flex items-center gap-2 rounded-xl bg-[var(--brand)] px-5 py-2.5 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)]"
                  >
                    <Upload className="h-4 w-4" aria-hidden="true" />
                    Select .apkg File
                  </button>
                </m.div>
              )}
            </AnimatePresence>
          </div>
        </div>
      )}

      {errorMsg && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-2xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-800 dark:text-rose-200"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <p className="font-medium">{errorMsg}</p>
        </div>
      )}

      {/* Interactive Import Preview */}
      {preview && (
        <div className="space-y-6" data-testid="anki-preview-screen">
          {/* Summary Stats */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5">
              <p className="text-[11px] font-bold tracking-wider text-[var(--text-muted)] uppercase">
                Folders
              </p>
              <p className="mt-1 font-display text-xl font-extrabold tabular-nums">
                {preview.total_folders}
              </p>
            </div>
            <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5">
              <p className="text-[11px] font-bold tracking-wider text-[var(--text-muted)] uppercase">
                Selected Cards
              </p>
              <p className="mt-1 font-display text-xl font-extrabold text-[var(--brand)] tabular-nums">
                {selectedCardsCount}
              </p>
            </div>
            <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5">
              <p className="text-[11px] font-bold tracking-wider text-[var(--text-muted)] uppercase">
                Q/A Cards
              </p>
              <p className="mt-1 font-display text-xl font-extrabold tabular-nums">
                {preview.qa_count}
              </p>
            </div>
            <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5">
              <p className="text-[11px] font-bold tracking-wider text-[var(--text-muted)] uppercase">
                Multiple Choice
              </p>
              <p className="mt-1 font-display text-xl font-extrabold tabular-nums">
                {preview.mcq_count}
              </p>
            </div>
          </div>

          {preview.imported_media_count ? (
            <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-xs font-semibold text-emerald-900 dark:text-emerald-200">
              Imported {preview.imported_media_count} embedded image{preview.imported_media_count === 1 ? "" : "s"} from this deck.
            </div>
          ) : null}

          {preview.warnings.length > 0 && (
            <div className="space-y-1 rounded-2xl border border-amber-500/35 bg-amber-500/10 p-4 text-xs text-amber-900 dark:text-amber-200">
              {preview.warnings.map((w, idx) => (
                <p key={idx} className="flex items-start gap-2 font-medium">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>{w}</span>
                </p>
              ))}
            </div>
          )}

          {/* Destination & Naming Controls */}
          <div className="grid gap-4 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 sm:grid-cols-2">
            <label className="block space-y-1.5">
              <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
                Import Destination
              </span>
              <select
                value={parentFolderId}
                onChange={(e) => setParentFolderId(e.target.value)}
                className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 text-sm text-[var(--text-primary)] focus:border-[var(--brand)] focus:outline-none"
              >
                <option value="">Root Library</option>
                {folders.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.breadcrumb}
                  </option>
                ))}
              </select>
            </label>

            <label className="block space-y-1.5">
              <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
                {preview.root_folder_names.length === 1
                  ? "Root Folder Name (optional)"
                  : "Wrap Under Folder Name (optional)"}
              </span>
              <input
                type="text"
                value={rootRename}
                onChange={(e) => setRootRename(e.target.value)}
                maxLength={120}
                placeholder={
                  preview.root_folder_names.length === 1
                    ? preview.root_folder_names[0]
                    : "Leave blank to keep top-level decks"
                }
                className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 text-sm focus:border-[var(--brand)] focus:outline-none"
              />
            </label>

            <label className="flex min-h-[40px] cursor-pointer items-center gap-2.5 text-sm font-medium text-[var(--text-secondary)] sm:col-span-2">
              <input
                type="checkbox"
                checked={mergeExisting}
                onChange={(e) => setMergeExisting(e.target.checked)}
                className="h-4 w-4 rounded accent-indigo-600"
              />
              <span>Merge into existing folders with the same name</span>
            </label>
          </div>

          {/* Detected Folder Tree */}
          <section className="space-y-2.5">
            <div className="flex items-center gap-2">
              <FolderTree className="h-4 w-4 text-[var(--brand)]" aria-hidden="true" />
              <h3 className="text-xs font-bold tracking-wider text-[var(--text-muted)] uppercase">
                Detected Folder Structure
              </h3>
            </div>
            <div className="thin-scroll max-h-64 overflow-y-auto rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
              <FolderPreviewTree
                nodes={preview.tree}
                excludedFolders={excludedFolders}
                onToggleFolder={handleToggleFolder}
                activeCountsByFolder={activeCountsByFolder}
              />
            </div>
          </section>

          {/* Parsed Card Previews */}
          <section className="space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-bold tracking-wider text-[var(--text-muted)] uppercase">
                Card Preview ({preview.cards.length})
              </h3>
              {preview.cards.length > MAX_DISPLAY_PREVIEW_CARDS && (
                <button
                  type="button"
                  onClick={() => setShowAllCards((v) => !v)}
                  className="text-xs font-semibold text-[var(--brand)] hover:underline"
                >
                  {showAllCards
                    ? `Show first ${MAX_DISPLAY_PREVIEW_CARDS}`
                    : `Show all ${preview.cards.length} cards`}
                </button>
              )}
            </div>

            <div className="thin-scroll max-h-[520px] space-y-3 overflow-y-auto pr-1">
              {visibleCards.map((card) => {
                const folder = folderByKey.get(card.folder_key);
                const isExcluded =
                  excludedFolders.has(card.folder_key) || excludedCards.has(card.key);
                return (
                  <CardPreviewItem
                    key={card.key}
                    card={card}
                    folderName={folder?.breadcrumb || "Imported Deck"}
                    excluded={isExcluded}
                    onToggle={() => handleToggleCard(card.key)}
                  />
                );
              })}
            </div>
          </section>

          {liveProgress && (
            <div className="rounded-2xl border border-indigo-400/35 bg-indigo-500/10 p-3.5 text-xs font-semibold text-indigo-800 dark:text-indigo-200">
              {liveProgress.message} ({liveProgress.inserted}/{liveProgress.total})
            </div>
          )}

          {/* Commit Footer */}
          <div className="flex flex-col gap-3 border-t border-[var(--border-subtle)] pt-4 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-xs text-[var(--text-muted)]">
              Ready to import <strong className="text-[var(--text-primary)]">{selectedCardsCount}</strong>{" "}
              card(s) from <span className="font-semibold">{preview.source_filename}</span>.
            </p>
            <button
              type="button"
              disabled={committing || selectedCardsCount === 0}
              onClick={() => void handleCommit()}
              data-testid="anki-commit-button"
              className="touch-target inline-flex items-center justify-center gap-2 rounded-xl bg-[var(--brand)] px-6 py-3 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {committing ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  Importing Deck…
                </>
              ) : (
                <>
                  <PackagePlus className="h-4 w-4" aria-hidden="true" />
                  Import Deck
                </>
              )}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
