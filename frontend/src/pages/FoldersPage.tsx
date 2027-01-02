import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { useAutoAnimate } from "@formkit/auto-animate/react";
import { AnimatePresence, m } from "motion/react";
import {
  ChevronRight,
  Download,
  Folder,
  FolderInput,
  FolderPlus,
  Image as ImageIcon,
  Loader2,
  MoreVertical,
  PackagePlus,
  Pencil,
  Play,
  PlusSquare,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { SeoHead } from "../components/seo/SeoHead";
import { ConfirmDialog } from "../components/common/ConfirmDialog";
import { EditQuestionDialog } from "../components/common/EditQuestionDialog";
import { MoveToFolderDialog } from "../components/common/MoveToFolderDialog";
import { PageSkeleton } from "../components/common/Skeletons";
import { AiCompanionBubble } from "../components/study/AiCompanionBubble";
import { useAiEnabled, useFoldersQuery, useQuestionsQuery } from "../hooks/useQueries";
import { exportFolderToAnki, exportLibraryToAnki } from "../lib/ankiExport";
import { apiFetch } from "../lib/apiClient";
import { patchFolderAndDashboardDeltas } from "../lib/cachePatch";
import { stripImageMarkdown } from "../lib/images";
import { formatExactDueDate, formatIntervalSeconds, formatRelativeDue } from "../lib/srs";
import { useSessionStore } from "../stores/sessionStore";
import { useUiStore } from "../stores/uiStore";
import type {
  BulkMoveQuestionsResponse,
  FolderDeleteResponse,
  FolderOut,
  QuestionDeleteResponse,
  QuestionMutationResponse,
  QuestionOut,
  SessionHydratedResponse,
} from "../types/api";

export default function FoldersPage() {
  const { folderId } = useParams<{ folderId: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const pushToast = useUiStore((s) => s.pushToast);

  const { data: foldersData, isLoading: foldersLoading } = useFoldersQuery();
  const aiEnabled = useAiEnabled();
  const [includeSubfolders, setIncludeSubfolders] = useState(false);

  const activeFolder: FolderOut | undefined = foldersData?.folders.find(
    (f) => f.id === folderId,
  );
  const childFolders = (foldersData?.folders ?? []).filter(
    (f) => (f.parent_id ?? undefined) === (folderId ?? undefined),
  );

  const { data: questionsData, isLoading: questionsLoading } = useQuestionsQuery(
    {
      folderId: folderId ?? undefined,
      includeSubfolders,
      pageSize: 50,
    },
    Boolean(folderId),
  );

  const [newFolderName, setNewFolderName] = useState("");
  const [creating, setCreating] = useState(false);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameText, setRenameText] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<FolderOut | null>(null);
  const [deleteQTarget, setDeleteQTarget] = useState<QuestionOut | null>(null);
  const [busyDelete, setBusyDelete] = useState(false);
  const [aiQuestion, setAiQuestion] = useState<QuestionOut | null>(null);
  const [editQuestionTarget, setEditQuestionTarget] = useState<QuestionOut | null>(null);
  const [openMenuId, setOpenMenuId] = useState<string | null>(null);
  const [exportIncludeSubfolders, setExportIncludeSubfolders] = useState<Record<string, boolean>>({});
  const [exportingId, setExportingId] = useState<string | null>(null);
  const [exportingAll, setExportingAll] = useState(false);
  const [headerExportSubfolders, setHeaderExportSubfolders] = useState(true);
  const [headerExportOpen, setHeaderExportOpen] = useState(false);
  const [moveFolderTarget, setMoveFolderTarget] = useState<FolderOut | null>(null);
  const [moveCardsTarget, setMoveCardsTarget] = useState<QuestionOut[] | null>(null);
  const [selectedCardIds, setSelectedCardIds] = useState<Set<string>>(new Set());
  const [busyMove, setBusyMove] = useState(false);
  const [moveError, setMoveError] = useState<string | null>(null);
  const [gridRef] = useAutoAnimate<HTMLDivElement>();

  // Reset card selection when navigating to a different folder
  useEffect(() => {
    setSelectedCardIds(new Set());
  }, [folderId, includeSubfolders]);

  const toggleSelectCard = (cardId: string) => {
    setSelectedCardIds((prev) => {
      const next = new Set(prev);
      if (next.has(cardId)) next.delete(cardId);
      else next.add(cardId);
      return next;
    });
  };

  const handleMoveFolderConfirm = async (destinationId: string | null) => {
    if (!moveFolderTarget) return;
    setBusyMove(true);
    setMoveError(null);
    try {
      const updated = await apiFetch<FolderOut>(`/folders/${moveFolderTarget.id}`, {
        method: "PATCH",
        body:
          destinationId === null
            ? { move_to_root: true }
            : { parent_id: destinationId },
      });
      await queryClient.invalidateQueries({ queryKey: ["folders"] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      await queryClient.invalidateQueries({ queryKey: ["questions"] });
      const destLabel =
        destinationId === null
          ? "Root Library"
          : foldersData?.folders.find((f) => f.id === destinationId)?.name ?? "destination folder";
      setMoveFolderTarget(null);
      pushToast({
        title: `Moved "${updated.name}"`,
        description: `Now inside ${destLabel}.`,
        variant: "success",
        action: { label: "Open Folder", to: `/folders/${updated.id}` },
      });
    } catch (err) {
      setMoveError(err instanceof Error ? err.message : "Could not move folder.");
    } finally {
      setBusyMove(false);
    }
  };

  const handleMoveCardsConfirm = async (destinationId: string | null) => {
    if (!moveCardsTarget || !destinationId) return;
    setBusyMove(true);
    setMoveError(null);
    try {
      const destFolder = foldersData?.folders.find((f) => f.id === destinationId);
      if (moveCardsTarget.length === 1) {
        const card = moveCardsTarget[0];
        const res = await apiFetch<QuestionMutationResponse>(`/questions/${card.id}`, {
          method: "PATCH",
          body: { folder_id: destinationId },
        });
        patchFolderAndDashboardDeltas(queryClient, res.folder_deltas);
        void queryClient.invalidateQueries({ queryKey: ["folders"] });
        void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
        void queryClient.invalidateQueries({ queryKey: ["questions"] });
        pushToast({
          title: "Card moved",
          description: destFolder ? `Moved to ${destFolder.breadcrumb}.` : undefined,
          variant: "success",
          action: { label: "Open Folder", to: `/folders/${destinationId}` },
        });
      } else {
        const res = await apiFetch<BulkMoveQuestionsResponse>("/questions/move", {
          method: "POST",
          body: {
            question_ids: moveCardsTarget.map((c) => c.id),
            target_folder_id: destinationId,
          },
        });
        patchFolderAndDashboardDeltas(queryClient, res.folder_deltas);
        void queryClient.invalidateQueries({ queryKey: ["folders"] });
        void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
        void queryClient.invalidateQueries({ queryKey: ["questions"] });
        pushToast({
          title: `Moved ${res.moved_count} card${res.moved_count === 1 ? "" : "s"}`,
          description: destFolder ? `Moved to ${destFolder.breadcrumb}.` : undefined,
          variant: "success",
          action: { label: "Open Folder", to: `/folders/${destinationId}` },
        });
      }
      setMoveCardsTarget(null);
      setSelectedCardIds(new Set());
    } catch (err) {
      setMoveError(err instanceof Error ? err.message : "Could not move card(s).");
    } finally {
      setBusyMove(false);
    }
  };

  useEffect(() => {
    if (!openMenuId && !headerExportOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpenMenuId(null);
        setHeaderExportOpen(false);
      }
    };
    const onClick = (e: MouseEvent) => {
      const target = e.target as HTMLElement | null;
      if (!target?.closest("[data-export-menu]")) {
        setOpenMenuId(null);
        setHeaderExportOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("click", onClick);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("click", onClick);
    };
  }, [openMenuId, headerExportOpen]);

  const handleExportFolder = async (folder: FolderOut, withSubfolders: boolean) => {
    setExportingId(folder.id);
    try {
      const filename = await exportFolderToAnki(folder.id, withSubfolders);
      setOpenMenuId(null);
      setHeaderExportOpen(false);
      pushToast({
        title: "Anki deck exported",
        description: `Downloaded ${filename}`,
        variant: "success",
      });
    } catch (err) {
      pushToast({
        title: "Export failed",
        description: err instanceof Error ? err.message : undefined,
        variant: "error",
      });
    } finally {
      setExportingId(null);
    }
  };

  const handleExportAll = async () => {
    setExportingAll(true);
    try {
      const filename = await exportLibraryToAnki();
      pushToast({
        title: "Library exported",
        description: `Downloaded ${filename}`,
        variant: "success",
      });
    } catch (err) {
      pushToast({
        title: "Export failed",
        description: err instanceof Error ? err.message : undefined,
        variant: "error",
      });
    } finally {
      setExportingAll(false);
    }
  };

  const handleCreateFolder = async (e: React.FormEvent) => {
    e.preventDefault();
    const name = newFolderName.trim();
    if (!name) return;
    setCreating(true);
    try {
      await apiFetch<FolderOut>("/folders", {
        method: "POST",
        body: { name, parent_id: folderId ?? null },
      });
      setNewFolderName("");
      await queryClient.invalidateQueries({ queryKey: ["folders"] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      pushToast({ title: `Created folder "${name}"`, variant: "success" });
    } catch (err) {
      pushToast({
        title: "Could not create folder",
        description: err instanceof Error ? err.message : undefined,
        variant: "error",
      });
    } finally {
      setCreating(false);
    }
  };

  const handleRename = async (folder: FolderOut) => {
    const trimmed = renameText.trim();
    if (!trimmed || trimmed === folder.name) {
      setRenamingId(null);
      return;
    }
    try {
      await apiFetch<FolderOut>(`/folders/${folder.id}`, {
        method: "PATCH",
        body: { name: trimmed },
      });
      setRenamingId(null);
      await queryClient.invalidateQueries({ queryKey: ["folders"] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      pushToast({ title: "Folder renamed", variant: "success" });
    } catch (err) {
      pushToast({
        title: "Rename failed",
        description: err instanceof Error ? err.message : undefined,
        variant: "error",
      });
    }
  };

  const handleDeleteFolder = async () => {
    if (!deleteTarget) return;
    setBusyDelete(true);
    try {
      const res = await apiFetch<FolderDeleteResponse>(`/folders/${deleteTarget.id}`, {
        method: "DELETE",
      });
      pushToast({
        title: `Deleted ${res.deleted_folders_count} folder(s) & ${res.deleted_questions_count} card(s)`,
        variant: "success",
      });
      setDeleteTarget(null);
      await queryClient.invalidateQueries({ queryKey: ["folders"] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      await queryClient.invalidateQueries({ queryKey: ["questions"] });
      if (folderId === deleteTarget.id) {
        navigate("/folders", { replace: true });
      }
    } catch (err) {
      pushToast({
        title: "Delete failed",
        description: err instanceof Error ? err.message : undefined,
        variant: "error",
      });
    } finally {
      setBusyDelete(false);
    }
  };

  const handleDeleteQuestion = async () => {
    if (!deleteQTarget) return;
    setBusyDelete(true);
    try {
      const res = await apiFetch<QuestionDeleteResponse>(`/questions/${deleteQTarget.id}`, {
        method: "DELETE",
      });
      patchFolderAndDashboardDeltas(queryClient, res.folder_deltas, {
        directFolderId: deleteQTarget.folder_id,
      });
      void queryClient.invalidateQueries({ queryKey: ["questions"] });
      setDeleteQTarget(null);
      pushToast({ title: "Card deleted", variant: "success" });
    } catch (err) {
      pushToast({
        title: "Delete failed",
        description: err instanceof Error ? err.message : undefined,
        variant: "error",
      });
    } finally {
      setBusyDelete(false);
    }
  };

  const handleStudyFolder = async (targetId: string, withSubfolders: boolean) => {
    try {
      const res = await apiFetch<SessionHydratedResponse>("/sessions", {
        method: "POST",
        body: {
          scope: "folder",
          target_folder_id: targetId,
          include_subfolders: withSubfolders,
          resume_existing: true,
          batch_size: 20,
        },
      });
      useSessionStore.getState().setActiveSession(res.session.id);
      navigate(`/revise/${res.session.id}`);
    } catch (err) {
      pushToast({
        title: "Cannot start session",
        description: err instanceof Error ? err.message : undefined,
        variant: "error",
      });
    }
  };

  if (foldersLoading) return <PageSkeleton />;

  const ancestors = activeFolder
    ? activeFolder.ancestors
        .map((id) => foldersData?.folders.find((f) => f.id === id))
        .filter((f): f is FolderOut => Boolean(f))
    : [];

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 p-4 sm:p-6 lg:p-8">
      <SeoHead
        title={activeFolder ? `${activeFolder.name} — Folders` : "Folders — Memoriq"}
        description="Organize study decks into arbitrarily nested folders with live due and practiced statistics."
        noIndex
      />

      {/* Breadcrumbs */}
      <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-1.5 text-xs font-semibold text-[var(--text-muted)]">
        <Link to="/folders" className="hover:text-[var(--brand)]">
          All Folders
        </Link>
        {ancestors.map((a) => (
          <span key={a.id} className="inline-flex items-center gap-1.5">
            <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
            <Link to={`/folders/${a.id}`} className="hover:text-[var(--brand)]">
              {a.name}
            </Link>
          </span>
        ))}
        {activeFolder && (
          <span className="inline-flex items-center gap-1.5 text-[var(--text-primary)]">
            <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{activeFolder.name}</span>
          </span>
        )}
      </nav>

      {/* Header + Actions */}
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <h1 className="font-display text-2xl font-extrabold tracking-tight sm:text-3xl">
            {activeFolder ? activeFolder.name : "Folders"}
          </h1>
          {activeFolder ? (
            <p className="mt-1 text-sm text-[var(--text-secondary)] tabular-nums">
              Direct: {activeFolder.stats.direct_due} due / {activeFolder.stats.direct_practiced} practiced ({activeFolder.stats.direct_total} cards) · Subtree total: {activeFolder.stats.subtree_due} due / {activeFolder.stats.subtree_practiced} practiced ({activeFolder.stats.subtree_total} cards)
            </p>
          ) : (
            <p className="mt-1 text-sm text-[var(--text-secondary)]">
              Create arbitrarily nested folders for every subject, chapter, and concept.
            </p>
          )}
        </div>

        <div className="flex flex-wrap gap-2">
          {activeFolder ? (
            <>
              <button
                type="button"
                disabled={activeFolder.stats.subtree_total === 0}
                onClick={() => void handleStudyFolder(activeFolder.id, true)}
                className="touch-target inline-flex items-center gap-2 rounded-xl bg-[var(--brand)] px-4 py-2.5 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)] disabled:opacity-50"
              >
                <Play className="h-4 w-4" aria-hidden="true" />
                Revise Folder
              </button>
              <Link
                to={`/create?folderId=${activeFolder.id}`}
                className="touch-target inline-flex items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 py-2.5 text-sm font-semibold transition hover:bg-[var(--bg-muted)]"
              >
                <PlusSquare className="h-4 w-4 text-[var(--brand)]" aria-hidden="true" />
                Add Cards
              </Link>
              <Link
                to={`/create?tab=anki&folderId=${activeFolder.id}`}
                data-testid="folder-import-anki-link"
                className="touch-target inline-flex items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 py-2.5 text-sm font-semibold transition hover:border-indigo-400/50 hover:bg-[var(--brand-soft)] hover:text-[var(--brand-text)]"
              >
                <PackagePlus className="h-4 w-4 text-[var(--brand)]" aria-hidden="true" />
                Import Anki
              </Link>
              <m.button
                type="button"
                whileHover={{ scale: 1.03 }}
                whileTap={{ scale: 0.96 }}
                onClick={() => {
                  setMoveError(null);
                  setMoveFolderTarget(activeFolder);
                }}
                data-testid="header-move-folder-btn"
                title="Move this folder"
                aria-label={`Move ${activeFolder.name} to another folder`}
                className="touch-target inline-flex items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 py-2.5 text-sm font-semibold transition hover:border-indigo-400/50 hover:bg-[var(--brand-soft)] hover:text-[var(--brand-text)]"
              >
                <FolderInput className="h-4 w-4 text-[var(--brand)]" aria-hidden="true" />
                Move
              </m.button>
              <div className="relative" data-export-menu>
                <button
                  type="button"
                  onClick={() => setHeaderExportOpen((o) => !o)}
                  disabled={exportingId === activeFolder.id}
                  className="touch-target inline-flex items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 py-2.5 text-sm font-semibold transition hover:bg-[var(--bg-muted)] disabled:opacity-50"
                >
                  {exportingId === activeFolder.id ? (
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  ) : (
                    <Download className="h-4 w-4 text-[var(--brand)]" aria-hidden="true" />
                  )}
                  Export Anki
                </button>
                {headerExportOpen && (
                  <div className="absolute right-0 z-20 mt-2 w-64 space-y-3 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3.5 shadow-xl">
                    <label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-[var(--text-secondary)]">
                      <input
                        type="checkbox"
                        checked={headerExportSubfolders}
                        onChange={(e) => setHeaderExportSubfolders(e.target.checked)}
                        className="h-4 w-4 rounded accent-indigo-600"
                      />
                      Include subfolders
                    </label>
                    <button
                      type="button"
                      disabled={exportingId === activeFolder.id}
                      onClick={() =>
                        void handleExportFolder(activeFolder, headerExportSubfolders)
                      }
                      className="touch-target flex w-full items-center justify-center gap-2 rounded-xl bg-[var(--brand)] px-3 py-2 text-xs font-bold text-white hover:bg-[var(--brand-hover)] disabled:opacity-50"
                    >
                      {exportingId === activeFolder.id ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                      ) : (
                        <Download className="h-3.5 w-3.5" aria-hidden="true" />
                      )}
                      Export Anki Deck (.apkg)
                    </button>
                  </div>
                )}
              </div>
            </>
          ) : (
            <>
              <Link
                to="/create?tab=anki"
                data-testid="root-import-anki-link"
                className="touch-target inline-flex items-center gap-2 rounded-xl bg-[var(--brand)] px-4 py-2.5 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)]"
              >
                <PackagePlus className="h-4 w-4" aria-hidden="true" />
                Import Anki
              </Link>
              <button
                type="button"
                disabled={exportingAll || (foldersData?.folders.length ?? 0) === 0}
                onClick={() => void handleExportAll()}
                data-testid="export-all-anki-btn"
                className="touch-target inline-flex items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2.5 text-sm font-semibold transition hover:bg-[var(--bg-muted)] disabled:opacity-50"
              >
                {exportingAll ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <Download className="h-4 w-4 text-[var(--brand)]" aria-hidden="true" />
                )}
                Export Full Library (.apkg)
              </button>
            </>
          )}
        </div>
      </div>

      {/* Create Subfolder Bar */}
      <form
        onSubmit={handleCreateFolder}
        className="surface-card min-w-0 flex flex-col gap-3 p-4 sm:flex-row sm:items-center"
      >
        <input
          type="text"
          value={newFolderName}
          onChange={(e) => setNewFolderName(e.target.value)}
          placeholder={
            activeFolder
              ? `New subfolder inside "${activeFolder.name}"…`
              : "New root folder name…"
          }
          aria-label="New folder name"
          className="min-h-[44px] min-w-0 flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 text-sm focus:border-[var(--brand)] focus:outline-none"
        />
        <button
          type="submit"
          disabled={creating || !newFolderName.trim()}
          className="touch-target inline-flex shrink-0 items-center justify-center gap-2 rounded-xl bg-[var(--brand)] px-5 py-2.5 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)] disabled:opacity-50"
        >
          <FolderPlus className="h-4 w-4" aria-hidden="true" />
          {creating ? "Creating…" : activeFolder ? "Create Subfolder" : "Create Folder"}
        </button>
      </form>

      {/* Subfolders Grid */}
      {childFolders.length > 0 && (
        <section className="space-y-3">
          <h2 className="text-xs font-bold tracking-wider text-[var(--text-muted)] uppercase">
            {activeFolder ? "Subfolders" : "Root Folders"} ({childFolders.length})
          </h2>
          <div ref={gridRef} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {childFolders.map((f) => (
              <div key={f.id} className="surface-card min-w-0 flex flex-col justify-between gap-4 p-4 sm:p-5">
                {renamingId === f.id ? (
                  <div className="flex gap-2">
                    <input
                      autoFocus
                      type="text"
                      value={renameText}
                      onChange={(e) => setRenameText(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") void handleRename(f);
                        if (e.key === "Escape") setRenamingId(null);
                      }}
                      className="min-h-[40px] flex-1 rounded-lg border border-[var(--brand)] bg-[var(--bg-canvas)] px-3 text-sm"
                    />
                    <button
                      type="button"
                      onClick={() => void handleRename(f)}
                      className="rounded-lg bg-[var(--brand)] px-3 text-xs font-bold text-white"
                    >
                      Save
                    </button>
                  </div>
                ) : (
                  <div className="flex min-w-0 items-start justify-between gap-2">
                    <Link
                      to={`/folders/${f.id}`}
                      className="group flex min-w-0 flex-1 items-center gap-2.5"
                    >
                      <span
                        className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[var(--bg-muted)]"
                        style={{ color: f.color || "var(--brand)" }}
                      >
                        <Folder className="h-5 w-5" aria-hidden="true" />
                      </span>
                      <span className="truncate font-bold text-[var(--text-primary)] group-hover:text-[var(--brand)]">
                        {f.name}
                      </span>
                    </Link>
                    <div className="relative flex shrink-0 items-center gap-0.5" data-export-menu>
                      <m.button
                        type="button"
                        whileHover={{ scale: 1.08 }}
                        whileTap={{ scale: 0.92 }}
                        title={`Move ${f.name}`}
                        aria-label={`Move ${f.name}`}
                        onClick={() => {
                          setMoveError(null);
                          setMoveFolderTarget(f);
                        }}
                        className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-muted)] transition hover:bg-[var(--brand-soft)] hover:text-[var(--brand)] focus-visible:outline-2 focus-visible:outline-[var(--brand)]"
                      >
                        <FolderInput className="h-4 w-4" aria-hidden="true" />
                      </m.button>
                      <m.button
                        type="button"
                        whileHover={{ scale: 1.08 }}
                        whileTap={{ scale: 0.92 }}
                        title={`Actions for ${f.name}`}
                        aria-label={`Actions for ${f.name}`}
                        aria-haspopup="menu"
                        aria-expanded={openMenuId === f.id}
                        onClick={() => setOpenMenuId((cur) => (cur === f.id ? null : f.id))}
                        className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-muted)] transition hover:bg-[var(--bg-muted)] hover:text-[var(--text-primary)] focus-visible:outline-2 focus-visible:outline-[var(--brand)]"
                      >
                        <MoreVertical className="h-4 w-4" aria-hidden="true" />
                      </m.button>

                      {openMenuId === f.id && (
                        <div
                          role="menu"
                          className="absolute top-9 right-0 z-30 w-60 space-y-1 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-2 shadow-xl"
                        >
                          <div className="rounded-xl bg-[var(--bg-muted)]/50 p-2">
                            <label className="mb-2 flex cursor-pointer items-center gap-2 text-xs font-medium text-[var(--text-secondary)]">
                              <input
                                type="checkbox"
                                checked={exportIncludeSubfolders[f.id] ?? true}
                                onChange={(e) =>
                                  setExportIncludeSubfolders((prev) => ({
                                    ...prev,
                                    [f.id]: e.target.checked,
                                  }))
                                }
                                className="h-3.5 w-3.5 rounded accent-indigo-600"
                              />
                              Include subfolders
                            </label>
                            <button
                              type="button"
                              role="menuitem"
                              disabled={exportingId === f.id}
                              onClick={() =>
                                void handleExportFolder(f, exportIncludeSubfolders[f.id] ?? true)
                              }
                              className="flex w-full items-center gap-2 rounded-lg bg-[var(--brand-soft)] px-2.5 py-2 text-left text-xs font-bold text-[var(--brand-text)] hover:opacity-90 disabled:opacity-50"
                            >
                              {exportingId === f.id ? (
                                <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" aria-hidden="true" />
                              ) : (
                                <Download className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                              )}
                              Export Anki Deck (.apkg)
                            </button>
                          </div>
                          <Link
                            to={`/create?tab=anki&folderId=${f.id}`}
                            role="menuitem"
                            onClick={() => setOpenMenuId(null)}
                            className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left text-xs font-semibold text-[var(--text-secondary)] hover:bg-[var(--brand-soft)] hover:text-[var(--brand-text)]"
                          >
                            <PackagePlus className="h-3.5 w-3.5" aria-hidden="true" />
                            Import Anki Deck here
                          </Link>
                          <button
                            type="button"
                            role="menuitem"
                            onClick={() => {
                              setOpenMenuId(null);
                              setMoveError(null);
                              setMoveFolderTarget(f);
                            }}
                            className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left text-xs font-semibold text-[var(--text-secondary)] hover:bg-[var(--brand-soft)] hover:text-[var(--brand-text)]"
                          >
                            <FolderInput className="h-3.5 w-3.5" aria-hidden="true" />
                            Move to folder…
                          </button>
                          <button
                            type="button"
                            role="menuitem"
                            onClick={() => {
                              setOpenMenuId(null);
                              setRenamingId(f.id);
                              setRenameText(f.name);
                            }}
                            className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left text-xs font-semibold text-[var(--text-secondary)] hover:bg-[var(--bg-muted)] hover:text-[var(--text-primary)]"
                          >
                            <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                            Rename
                          </button>
                          <button
                            type="button"
                            role="menuitem"
                            onClick={() => {
                              setOpenMenuId(null);
                              setDeleteTarget(f);
                            }}
                            className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left text-xs font-semibold text-rose-600 hover:bg-rose-500/10"
                          >
                            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                            Delete
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 text-xs tabular-nums">
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-1.5">
                      <span className="rounded bg-indigo-500/12 px-1.5 py-0.5 font-bold text-indigo-700 dark:text-indigo-200">
                        {f.stats.subtree_due} due
                      </span>
                      <span className="rounded bg-emerald-500/12 px-1.5 py-0.5 font-bold text-emerald-700 dark:text-emerald-200">
                        {f.stats.subtree_practiced} done
                      </span>
                    </div>
                    <p className="text-[11px] text-[var(--text-muted)]">
                      Direct: {f.stats.direct_total} · Total: {f.stats.subtree_total}
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={f.stats.subtree_total === 0}
                    onClick={() => void handleStudyFolder(f.id, true)}
                    className="min-h-[36px] rounded-lg bg-[var(--brand-soft)] px-3 font-bold text-[var(--brand-text)] disabled:opacity-40"
                  >
                    Revise
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Questions inside selected folder */}
      {activeFolder && (
        <section className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-3">
              <h2 className="text-xs font-bold tracking-wider text-[var(--text-muted)] uppercase">
                Cards ({questionsData?.total ?? 0})
              </h2>
              {(questionsData?.items.length ?? 0) > 0 && (
                <label className="inline-flex min-h-[32px] cursor-pointer items-center gap-1.5 text-xs font-semibold text-[var(--text-secondary)]">
                  <input
                    type="checkbox"
                    checked={
                      questionsData!.items.length > 0 &&
                      questionsData!.items.every((q) => selectedCardIds.has(q.id))
                    }
                    onChange={(e) => {
                      if (e.target.checked) {
                        setSelectedCardIds(new Set(questionsData!.items.map((q) => q.id)));
                      } else {
                        setSelectedCardIds(new Set());
                      }
                    }}
                    className="h-4 w-4 rounded accent-indigo-600"
                  />
                  Select all
                </label>
              )}
            </div>
            <label className="inline-flex min-h-[36px] cursor-pointer items-center gap-2 text-xs font-semibold text-[var(--text-secondary)]">
              <input
                type="checkbox"
                checked={includeSubfolders}
                onChange={(e) => setIncludeSubfolders(e.target.checked)}
                className="h-4 w-4 rounded accent-indigo-600"
              />
              Include nested subfolders
            </label>
          </div>

          <AnimatePresence initial={false}>
            {selectedCardIds.size > 0 && (
              <m.div
                initial={{ opacity: 0, y: -6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -6 }}
                transition={{ duration: 0.16 }}
                data-testid="bulk-selection-bar"
                className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-indigo-400/40 bg-[var(--brand-soft)] px-4 py-2.5"
              >
                <span className="text-xs font-bold text-[var(--brand-text)] tabular-nums">
                  {selectedCardIds.size} card{selectedCardIds.size === 1 ? "" : "s"} selected
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    data-testid="bulk-move-cards-btn"
                    onClick={() => {
                      const picked = (questionsData?.items ?? []).filter((q) =>
                        selectedCardIds.has(q.id),
                      );
                      if (picked.length > 0) {
                        setMoveError(null);
                        setMoveCardsTarget(picked);
                      }
                    }}
                    className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl bg-[var(--brand)] px-3.5 text-xs font-bold text-white transition hover:bg-[var(--brand-hover)]"
                  >
                    <FolderInput className="h-3.5 w-3.5" aria-hidden="true" />
                    Move to Folder
                  </button>
                  <button
                    type="button"
                    onClick={() => setSelectedCardIds(new Set())}
                    aria-label="Clear selection"
                    className="inline-flex h-9 w-9 items-center justify-center rounded-xl text-[var(--brand-text)] transition hover:bg-black/10 dark:hover:bg-white/10"
                  >
                    <X className="h-4 w-4" aria-hidden="true" />
                  </button>
                </div>
              </m.div>
            )}
          </AnimatePresence>

          {questionsLoading ? (
            <div className="surface-card h-32 animate-pulse" />
          ) : (questionsData?.items.length ?? 0) === 0 ? (
            <div className="surface-card p-8 text-center">
              <p className="text-sm font-semibold">No cards in this folder yet</p>
              <div className="mt-3 flex flex-wrap justify-center gap-2">
                <Link
                  to={`/create?folderId=${activeFolder.id}`}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-[var(--brand)] px-4 py-2 text-xs font-bold text-white"
                >
                  <PlusSquare className="h-4 w-4" aria-hidden="true" />
                  {aiEnabled ? "Create or AI-Generate Cards" : "Create Cards"}
                </Link>
                <Link
                  to={`/create?tab=anki&folderId=${activeFolder.id}`}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-4 py-2 text-xs font-semibold text-[var(--text-primary)] hover:bg-[var(--bg-muted)]"
                >
                  <PackagePlus className="h-4 w-4 text-[var(--brand)]" aria-hidden="true" />
                  Import Anki Deck
                </Link>
              </div>
            </div>
          ) : (
            <div className="space-y-2.5">
              {questionsData!.items.map((q) => {
                const checked = selectedCardIds.has(q.id);
                return (
                  <div
                    key={q.id}
                    className={`surface-card flex flex-col justify-between gap-3 p-4 transition sm:flex-row sm:items-center ${
                      checked ? "border-indigo-400/60 bg-[var(--brand-soft)]/30" : ""
                    }`}
                  >
                    <div className="flex min-w-0 flex-1 items-start gap-3">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleSelectCard(q.id)}
                        aria-label={`Select card: ${stripImageMarkdown(q.type === "mcq" ? q.question_text : q.front) || "Image card"}`}
                        className="mt-1 h-4 w-4 shrink-0 rounded accent-indigo-600"
                      />
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-2 text-[11px]">
                          <span className="rounded bg-[var(--brand-soft)] px-2 py-0.5 font-bold text-[var(--brand-text)] uppercase">
                            {q.type === "mcq" ? `MCQ · ${q.options?.length ?? 0}` : "Q/A"}
                          </span>
                          <span className="font-semibold text-[var(--text-muted)] tabular-nums">
                            {formatRelativeDue(q.srs.next_due_at)}
                            {q.srs.last_interval_seconds
                              ? ` (${formatIntervalSeconds(q.srs.last_interval_seconds)})`
                              : ""}
                          </span>
                          <span className="text-[var(--text-muted)] tabular-nums">
                            {formatExactDueDate(q.srs.next_due_at)}
                          </span>
                          {q.srs.last_rating && (
                            <span className="rounded bg-[var(--bg-muted)] px-1.5 py-0.5 font-semibold capitalize text-[var(--text-secondary)]">
                              {q.srs.last_rating}
                            </span>
                          )}
                        </div>
                        <p className="text-sm font-semibold text-[var(--text-primary)]">
                          {stripImageMarkdown(q.type === "mcq" ? q.question_text : q.front) || "Image card"}
                        </p>
                        {(q.image_ids?.length ?? 0) > 0 && (
                          <span className="inline-flex items-center gap-1 rounded bg-indigo-500/10 px-1.5 py-0.5 text-[10px] font-bold text-indigo-700 dark:text-indigo-200">
                            <ImageIcon className="h-3 w-3" aria-hidden="true" />
                            {q.image_ids!.length} {q.image_ids!.length === 1 ? "image" : "images"}
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center justify-end gap-1.5">
                      {aiEnabled && (
                        <m.button
                          type="button"
                          whileHover={{ scale: 1.04 }}
                          whileTap={{ scale: 0.96 }}
                          onClick={() => setAiQuestion(q)}
                          className="min-h-[38px] inline-flex items-center gap-1.5 rounded-xl border border-indigo-400/40 bg-indigo-500/10 px-3 text-xs font-bold text-indigo-700 hover:bg-indigo-500/20 dark:text-indigo-200"
                        >
                          <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                          AI Notes
                        </m.button>
                      )}
                      <m.button
                        type="button"
                        whileHover={{ scale: 1.08 }}
                        whileTap={{ scale: 0.92 }}
                        title="Edit card"
                        aria-label="Edit card"
                        data-testid={`edit-card-btn-${q.id}`}
                        onClick={() => setEditQuestionTarget(q)}
                        className="touch-target inline-flex items-center justify-center rounded-xl text-[var(--text-muted)] transition hover:bg-[var(--brand-soft)] hover:text-[var(--brand)] focus-visible:outline-2 focus-visible:outline-[var(--brand)]"
                      >
                        <Pencil className="h-4 w-4" aria-hidden="true" />
                      </m.button>
                      <m.button
                        type="button"
                        whileHover={{ scale: 1.08 }}
                        whileTap={{ scale: 0.92 }}
                        title="Move card to folder"
                        aria-label="Move card to folder"
                        data-testid={`move-card-btn-${q.id}`}
                        onClick={() => {
                          setMoveError(null);
                          setMoveCardsTarget([q]);
                        }}
                        className="touch-target inline-flex items-center justify-center rounded-xl text-[var(--text-muted)] transition hover:bg-[var(--brand-soft)] hover:text-[var(--brand)] focus-visible:outline-2 focus-visible:outline-[var(--brand)]"
                      >
                        <FolderInput className="h-4 w-4" aria-hidden="true" />
                      </m.button>
                      <m.button
                        type="button"
                        whileHover={{ scale: 1.08 }}
                        whileTap={{ scale: 0.92 }}
                        title="Delete card"
                        aria-label="Delete card"
                        onClick={() => setDeleteQTarget(q)}
                        className="touch-target inline-flex items-center justify-center rounded-xl text-[var(--text-muted)] transition hover:bg-rose-500/10 hover:text-rose-600 focus-visible:outline-2 focus-visible:outline-rose-500"
                      >
                        <Trash2 className="h-4 w-4" aria-hidden="true" />
                      </m.button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Delete folder and contents?"
        description={`Deleting "${deleteTarget?.name ?? ""}" permanently removes it, all nested subfolders, and every card inside them.`}
        confirmLabel="Delete permanently"
        danger
        loading={busyDelete}
        onConfirm={() => void handleDeleteFolder()}
        onCancel={() => setDeleteTarget(null)}
      />

      <ConfirmDialog
        open={Boolean(deleteQTarget)}
        title="Delete this card?"
        description="This card and any pinned AI study notes will be permanently removed."
        confirmLabel="Delete card"
        danger
        loading={busyDelete}
        onConfirm={() => void handleDeleteQuestion()}
        onCancel={() => setDeleteQTarget(null)}
      />

      <MoveToFolderDialog
        open={Boolean(moveFolderTarget)}
        mode="folder"
        itemLabel={moveFolderTarget ? moveFolderTarget.breadcrumb : ""}
        folders={foldersData?.folders ?? []}
        movingFolderId={moveFolderTarget?.id ?? null}
        currentFolderId={moveFolderTarget?.parent_id ?? null}
        loading={busyMove}
        error={moveError}
        onConfirm={(destId) => void handleMoveFolderConfirm(destId)}
        onCancel={() => {
          setMoveFolderTarget(null);
          setMoveError(null);
        }}
      />

      <MoveToFolderDialog
        open={Boolean(moveCardsTarget)}
        mode="cards"
        itemLabel={
          moveCardsTarget
            ? moveCardsTarget.length === 1
              ? (moveCardsTarget[0].type === "mcq"
                  ? moveCardsTarget[0].question_text
                  : moveCardsTarget[0].front) || "1 card"
              : `${moveCardsTarget.length} selected cards`
            : ""
        }
        folders={foldersData?.folders ?? []}
        currentFolderId={
          moveCardsTarget &&
          moveCardsTarget.every((c) => c.folder_id === moveCardsTarget[0]?.folder_id)
            ? moveCardsTarget[0]?.folder_id ?? null
            : null
        }
        loading={busyMove}
        error={moveError}
        onConfirm={(destId) => void handleMoveCardsConfirm(destId)}
        onCancel={() => {
          setMoveCardsTarget(null);
          setMoveError(null);
        }}
      />

      <EditQuestionDialog
        question={editQuestionTarget}
        onClose={() => setEditQuestionTarget(null)}
        onSaved={() => {
          void queryClient.invalidateQueries({ queryKey: ["questions"] });
          void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
          pushToast({ title: "Card updated", variant: "success" });
        }}
      />

      {aiEnabled && aiQuestion && (
        <AiCompanionBubble
          open={Boolean(aiQuestion)}
          onOpenChange={(next) => {
            if (!next) setAiQuestion(null);
          }}
          question={aiQuestion}
        />
      )}
    </div>
  );
}
