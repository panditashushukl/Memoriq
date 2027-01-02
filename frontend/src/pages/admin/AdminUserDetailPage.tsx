import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AnimatePresence, m } from "motion/react";
import { ChevronRight, Folder, FolderOpen, KeyRound, ListTree, X } from "lucide-react";
import { AdminPasswordResetModal } from "../../components/admin/AdminPasswordResetModal";
import { AdminQuestionCard } from "../../components/admin/AdminQuestionCard";
import { PageSkeleton } from "../../components/common/Skeletons";
import { SeoHead } from "../../components/seo/SeoHead";
import {
  useAdminUserFolderQuestionsQuery,
  useAdminUserFoldersQuery,
} from "../../hooks/useQueries";
import type { FolderTreeNode } from "../../types/api";

function AdminFolderTree({
  nodes,
  selectedId,
  onSelect,
}: {
  nodes: FolderTreeNode[];
  selectedId: string | undefined;
  onSelect: (id: string) => void;
}) {
  if (nodes.length === 0) {
    return <p className="px-2 py-3 text-xs text-[var(--text-muted)]">No folders created yet.</p>;
  }
  return (
    <ul className="space-y-0.5">
      {nodes.map((node) => (
        <AdminFolderNode
          key={node.id}
          node={node}
          selectedId={selectedId}
          onSelect={onSelect}
        />
      ))}
    </ul>
  );
}

function AdminFolderNode({
  node,
  selectedId,
  onSelect,
}: {
  node: FolderTreeNode;
  selectedId: string | undefined;
  onSelect: (id: string) => void;
}) {
  const [expanded, setExpanded] = useState(true);
  const hasChildren = node.children.length > 0;
  const active = selectedId === node.id;

  return (
    <li>
      <div
        className={`flex min-h-[38px] items-center gap-1 rounded-xl px-1.5 transition ${
          active
            ? "bg-[var(--brand-soft)] text-[var(--brand-text)]"
            : "text-[var(--text-secondary)] hover:bg-[var(--bg-muted)]"
        }`}
      >
        <button
          type="button"
          onClick={() => hasChildren && setExpanded((e) => !e)}
          aria-label={expanded ? `Collapse ${node.name}` : `Expand ${node.name}`}
          className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${
            hasChildren ? "text-[var(--text-muted)]" : "pointer-events-none opacity-0"
          }`}
        >
          <ChevronRight
            className={`h-3.5 w-3.5 transition-transform ${expanded ? "rotate-90" : ""}`}
            aria-hidden="true"
          />
        </button>
        <button
          type="button"
          onClick={() => onSelect(node.id)}
          className="flex min-w-0 flex-1 items-center gap-2 py-1 text-left text-sm font-medium"
        >
          {active ? (
            <FolderOpen className="h-4 w-4 shrink-0 text-[var(--brand)]" aria-hidden="true" />
          ) : (
            <Folder className="h-4 w-4 shrink-0 text-[var(--text-muted)]" aria-hidden="true" />
          )}
          <span className="truncate">{node.name}</span>
          <span className="ml-auto shrink-0 rounded bg-[var(--bg-muted)] px-1.5 py-0.5 text-[10px] font-bold tabular-nums text-[var(--text-muted)]">
            {node.stats.direct_total}/{node.stats.subtree_total}
          </span>
        </button>
      </div>
      {hasChildren && expanded && (
        <div className="ml-4 border-l border-[var(--border-subtle)] pl-1.5">
          <AdminFolderTree
            nodes={node.children}
            selectedId={selectedId}
            onSelect={onSelect}
          />
        </div>
      )}
    </li>
  );
}

export default function AdminUserDetailPage() {
  const { userId } = useParams<{ userId: string }>();
  const [selectedFolderId, setSelectedFolderId] = useState<string | undefined>(undefined);
  const [page, setPage] = useState(1);
  const [mobilePickerOpen, setMobilePickerOpen] = useState(false);
  const [resetModalOpen, setResetModalOpen] = useState(false);

  const { data: userFoldersData, isLoading, isError, error } = useAdminUserFoldersQuery(userId);
  const { data: qData, isLoading: qLoading } = useAdminUserFolderQuestionsQuery(
    userId,
    selectedFolderId,
    page,
  );

  // Select first folder automatically once loaded
  useEffect(() => {
    if (!selectedFolderId && userFoldersData?.folders.length) {
      const firstWithCards =
        userFoldersData.folders.find((f) => f.stats.direct_total > 0) ??
        userFoldersData.folders[0];
      setSelectedFolderId(firstWithCards.id);
    }
  }, [selectedFolderId, userFoldersData]);

  if (isLoading) return <PageSkeleton />;
  if (isError || !userFoldersData) {
    return (
      <div className="mx-auto max-w-4xl p-6">
        <div role="alert" className="surface-card p-6 text-sm text-rose-600">
          {error instanceof Error ? error.message : "User not found."}
        </div>
      </div>
    );
  }

  const activeFolder = userFoldersData.folders.find((f) => f.id === selectedFolderId);

  return (
    <div className="mx-auto w-full max-w-7xl space-y-5 p-4 sm:p-6 lg:p-8">
      <SeoHead
        title={`${userFoldersData.user.name} — Admin Explorer`}
        description="Read-only folder and question inspector."
        noIndex
      />

      {/* Breadcrumbs */}
      <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-1.5 text-xs font-semibold text-[var(--text-muted)]">
        <Link to="/admin" className="hover:text-[var(--brand)]">Admin</Link>
        <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
        <Link to="/admin/users" className="hover:text-[var(--brand)]">Users</Link>
        <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
        <span className="text-[var(--text-primary)]">{userFoldersData.user.name}</span>
        {activeFolder && (
          <>
            <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="text-[var(--text-primary)]">{activeFolder.name}</span>
          </>
        )}
      </nav>

      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-extrabold tracking-tight sm:text-3xl">
            {userFoldersData.user.name}
          </h1>
          <p className="text-sm text-[var(--text-secondary)]">
            {userFoldersData.user.email} · {userFoldersData.user.folder_count} folders ·{" "}
            {userFoldersData.user.question_count} cards ·{" "}
            {userFoldersData.user.practiced_count} practiced
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setResetModalOpen(true)}
            data-testid="admin-open-reset-pw-btn"
            className="touch-target inline-flex items-center gap-2 rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 text-sm font-bold text-amber-800 transition hover:bg-amber-500/20 dark:text-amber-200"
          >
            <KeyRound className="h-4 w-4" aria-hidden="true" />
            Reset Password
          </button>

          {/* Mobile Folder Picker Trigger */}
          <button
            type="button"
            onClick={() => setMobilePickerOpen(true)}
            className="touch-target inline-flex items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 text-sm font-semibold lg:hidden"
          >
            <ListTree className="h-4 w-4 text-[var(--brand)]" aria-hidden="true" />
            Browse Folders
          </button>
        </div>
      </div>

      {/* Split Pane on Desktop / Full-width cards on Mobile */}
      <div className="grid gap-5 lg:grid-cols-12">
        <aside className="surface-card hidden h-[calc(100dvh-16rem)] flex-col overflow-hidden p-3 lg:col-span-4 lg:flex">
          <div className="mb-2 flex items-center justify-between px-2">
            <span className="text-[11px] font-bold tracking-wider text-[var(--text-muted)] uppercase">
              Nested Folder Tree
            </span>
            <span className="text-[10px] text-[var(--text-muted)]">Direct / Total</span>
          </div>
          <div className="thin-scroll min-h-0 flex-1 overflow-y-auto">
            <AdminFolderTree
              nodes={userFoldersData.tree}
              selectedId={selectedFolderId}
              onSelect={(id) => {
                setSelectedFolderId(id);
                setPage(1);
              }}
            />
          </div>
        </aside>

        <section className="min-w-0 space-y-3 lg:col-span-8">
          <div className="surface-card flex flex-wrap items-center justify-between gap-2 px-4 py-3">
            <div className="min-w-0">
              <h2 className="truncate text-sm font-bold text-[var(--text-primary)]">
                {activeFolder ? activeFolder.breadcrumb : "Select a folder"}
              </h2>
              {activeFolder && (
                <p className="text-xs text-[var(--text-muted)] tabular-nums">
                  {activeFolder.stats.direct_total} direct cards · {activeFolder.stats.direct_due} due ·{" "}
                  {activeFolder.stats.direct_practiced} practiced
                </p>
              )}
            </div>
          </div>

          {!selectedFolderId ? (
            <div className="surface-card p-8 text-center text-sm text-[var(--text-muted)]">
              This user has no folders yet.
            </div>
          ) : qLoading ? (
            <div className="surface-card h-48 animate-pulse" />
          ) : !qData || qData.items.length === 0 ? (
            <div className="surface-card p-8 text-center text-sm text-[var(--text-muted)]">
              No direct cards inside this folder.
            </div>
          ) : (
            <div className="space-y-3">
              {qData.items.map((q) => (
                <AdminQuestionCard key={q.id} question={q} />
              ))}
              {qData.total_pages > 1 && (
                <div className="flex items-center justify-between pt-1 text-xs font-semibold">
                  <button
                    type="button"
                    disabled={page <= 1}
                    onClick={() => setPage((p) => p - 1)}
                    className="touch-target rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 disabled:opacity-40"
                  >
                    Previous
                  </button>
                  <span className="text-[var(--text-muted)] tabular-nums">
                    Page {qData.page} of {qData.total_pages}
                  </span>
                  <button
                    type="button"
                    disabled={page >= qData.total_pages}
                    onClick={() => setPage((p) => p + 1)}
                    className="touch-target rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 disabled:opacity-40"
                  >
                    Next
                  </button>
                </div>
              )}
            </div>
          )}
        </section>
      </div>

      {/* Mobile Slide-Over Folder Picker */}
      <AnimatePresence>
        {mobilePickerOpen && (
          <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Select folder">
            <m.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setMobilePickerOpen(false)}
              className="absolute inset-0 bg-slate-950/50 backdrop-blur-xs"
            />
            <m.aside
              initial={{ x: "-100%" }}
              animate={{ x: 0 }}
              exit={{ x: "-100%" }}
              transition={{ type: "spring", stiffness: 360, damping: 34 }}
              className="relative z-10 flex h-full w-[min(86vw,320px)] flex-col bg-[var(--bg-surface)] shadow-2xl"
            >
              <div className="flex h-14 items-center justify-between border-b border-[var(--border-subtle)] px-4">
                <span className="font-display text-sm font-bold">Folders</span>
                <button
                  type="button"
                  onClick={() => setMobilePickerOpen(false)}
                  aria-label="Close folder picker"
                  className="touch-target inline-flex items-center justify-center rounded-xl text-[var(--text-muted)]"
                >
                  <X className="h-5 w-5" aria-hidden="true" />
                </button>
              </div>
              <div className="thin-scroll flex-1 overflow-y-auto p-3">
                <AdminFolderTree
                  nodes={userFoldersData.tree}
                  selectedId={selectedFolderId}
                  onSelect={(id) => {
                    setSelectedFolderId(id);
                    setPage(1);
                    setMobilePickerOpen(false);
                  }}
                />
              </div>
            </m.aside>
          </div>
        )}
      </AnimatePresence>

      <AdminPasswordResetModal
        user={resetModalOpen ? userFoldersData.user : null}
        onClose={() => setResetModalOpen(false)}
      />
    </div>
  );
}
