import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronRight, KeyRound, Search, ShieldCheck } from "lucide-react";
import { AdminPasswordResetModal } from "../../components/admin/AdminPasswordResetModal";
import { SeoHead } from "../../components/seo/SeoHead";
import { useAdminUsersQuery } from "../../hooks/useQueries";
import type { AdminUserSummary } from "../../types/api";

function formatShortDate(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

export default function AdminUsersPage() {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [resetTarget, setResetTarget] = useState<AdminUserSummary | null>(null);
  const { data, isLoading, isError, error } = useAdminUsersQuery({ search, page, limit: 20 });

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 p-4 sm:p-6 lg:p-8">
      <SeoHead title="Admin Users — Memoriq" description="Search and inspect accounts." noIndex />

      <div className="space-y-2">
        <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-xs font-semibold text-[var(--text-muted)]">
          <Link to="/admin" className="hover:text-[var(--brand)]">Admin</Link>
          <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
          <span className="text-[var(--text-primary)]">Users</span>
        </nav>
        <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
          <div>
            <h1 className="font-display text-2xl font-extrabold tracking-tight sm:text-3xl">
              Users Directory
            </h1>
            <p className="mt-1 text-sm text-[var(--text-secondary)]">
              {data ? `${data.total} account${data.total === 1 ? "" : "s"} found.` : "Loading accounts…"}
            </p>
          </div>
          <div className="relative w-full sm:w-80">
            <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]" />
            <input
              type="search"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              placeholder="Search name or email…"
              aria-label="Search users"
              className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] pr-3 pl-9 text-sm focus:border-[var(--brand)] focus:outline-none"
            />
          </div>
        </div>
      </div>

      {isError && (
        <div role="alert" className="surface-card p-6 text-sm text-rose-600">
          {error instanceof Error ? error.message : "Could not load users."}
        </div>
      )}

      {isLoading ? (
        <div className="surface-card h-56 animate-pulse" />
      ) : !data || data.items.length === 0 ? (
        <div className="surface-card p-10 text-center text-sm font-semibold text-[var(--text-muted)]">
          No users match your search.
        </div>
      ) : (
        <>
          {/* Desktop Table */}
          <div className="surface-card hidden overflow-x-auto md:block">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-muted)]/50 text-xs font-bold tracking-wide text-[var(--text-muted)] uppercase">
                <tr>
                  <th className="px-4 py-3">User</th>
                  <th className="px-4 py-3">Role</th>
                  <th className="px-4 py-3 text-right">Folders</th>
                  <th className="px-4 py-3 text-right">Cards</th>
                  <th className="px-4 py-3 text-right">Practiced</th>
                  <th className="px-4 py-3">Last Active</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {data.items.map((u) => (
                  <tr key={u.id} className="hover:bg-[var(--bg-muted)]/30">
                    <td className="px-4 py-3.5">
                      <p className="font-semibold text-[var(--text-primary)]">{u.name}</p>
                      <p className="text-xs text-[var(--text-muted)]">{u.email}</p>
                    </td>
                    <td className="px-4 py-3.5">
                      <span
                        className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-bold uppercase ${
                          u.role === "admin"
                            ? "bg-amber-500/15 text-amber-800 dark:text-amber-200"
                            : "bg-[var(--bg-muted)] text-[var(--text-secondary)]"
                        }`}
                      >
                        {u.role === "admin" && <ShieldCheck className="h-3 w-3" aria-hidden="true" />}
                        {u.role}
                      </span>
                    </td>
                    <td className="px-4 py-3.5 text-right font-semibold tabular-nums">{u.folder_count}</td>
                    <td className="px-4 py-3.5 text-right font-semibold tabular-nums">{u.question_count}</td>
                    <td className="px-4 py-3.5 text-right font-semibold tabular-nums">{u.practiced_count}</td>
                    <td className="px-4 py-3.5 text-xs text-[var(--text-muted)]">{formatShortDate(u.last_active_at)}</td>
                    <td className="px-4 py-3.5 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => setResetTarget(u)}
                          title={`Reset password for ${u.email}`}
                          className="inline-flex min-h-[36px] items-center gap-1 rounded-lg border border-amber-500/35 bg-amber-500/10 px-2.5 text-xs font-bold text-amber-800 hover:bg-amber-500/20 dark:text-amber-200"
                        >
                          <KeyRound className="h-3.5 w-3.5" aria-hidden="true" />
                          Reset
                        </button>
                        <Link
                          to={`/admin/users/${u.id}`}
                          className="inline-flex min-h-[36px] items-center rounded-lg bg-[var(--brand-soft)] px-3 text-xs font-bold text-[var(--brand-text)] hover:bg-indigo-500/20"
                        >
                          Inspect
                        </Link>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Mobile Summary Cards */}
          <div className="space-y-3 md:hidden">
            {data.items.map((u) => (
              <div key={u.id} className="surface-card space-y-3 p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate font-bold text-[var(--text-primary)]">{u.name}</p>
                    <p className="truncate text-xs text-[var(--text-muted)]">{u.email}</p>
                  </div>
                  <span
                    className={`rounded-md px-2 py-0.5 text-[10px] font-bold uppercase ${
                      u.role === "admin"
                        ? "bg-amber-500/15 text-amber-800 dark:text-amber-200"
                        : "bg-[var(--bg-muted)] text-[var(--text-secondary)]"
                    }`}
                  >
                    {u.role}
                  </span>
                </div>
                <div className="flex flex-wrap gap-2 text-xs tabular-nums">
                  <span className="rounded bg-[var(--bg-muted)] px-2 py-1">{u.folder_count} folders</span>
                  <span className="rounded bg-[var(--bg-muted)] px-2 py-1">{u.question_count} cards</span>
                  <span className="rounded bg-[var(--bg-muted)] px-2 py-1">{u.practiced_count} practiced</span>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => setResetTarget(u)}
                    className="touch-target inline-flex items-center justify-center gap-1.5 rounded-xl border border-amber-500/35 bg-amber-500/10 text-xs font-bold text-amber-800 dark:text-amber-200"
                  >
                    <KeyRound className="h-3.5 w-3.5" aria-hidden="true" />
                    Reset Password
                  </button>
                  <Link
                    to={`/admin/users/${u.id}`}
                    className="touch-target inline-flex items-center justify-center rounded-xl bg-[var(--brand-soft)] text-xs font-bold text-[var(--brand-text)]"
                  >
                    Inspect
                  </Link>
                </div>
              </div>
            ))}
          </div>

          {data.total_pages > 1 && (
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
                Page {data.page} of {data.total_pages}
              </span>
              <button
                type="button"
                disabled={page >= data.total_pages}
                onClick={() => setPage((p) => p + 1)}
                className="touch-target rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 disabled:opacity-40"
              >
                Next
              </button>
            </div>
          )}
        </>
      )}

      <AdminPasswordResetModal user={resetTarget} onClose={() => setResetTarget(null)} />
    </div>
  );
}
