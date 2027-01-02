import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronRight, Search } from "lucide-react";
import { AdminQuestionCard } from "../../components/admin/AdminQuestionCard";
import { SeoHead } from "../../components/seo/SeoHead";
import { useAdminQuestionsQuery } from "../../hooks/useQueries";

export default function AdminQuestionsPage() {
  const [search, setSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState<"" | "mcq" | "qa">("");
  const [page, setPage] = useState(1);

  const { data, isLoading, isError, error } = useAdminQuestionsQuery({
    search,
    type: typeFilter,
    page,
    limit: 20,
  });

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 p-4 sm:p-6 lg:p-8">
      <SeoHead title="Admin Questions — Memoriq" description="Global question inspector." noIndex />

      <div className="space-y-2">
        <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-xs font-semibold text-[var(--text-muted)]">
          <Link to="/admin" className="hover:text-[var(--brand)]">Admin</Link>
          <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
          <span className="text-[var(--text-primary)]">Questions</span>
        </nav>
        <div>
          <h1 className="font-display text-2xl font-extrabold tracking-tight sm:text-3xl">
            Global Question Inspector
          </h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            {data ? `${data.total} card${data.total === 1 ? "" : "s"} across the platform.` : "Loading cards…"}
          </p>
        </div>
      </div>

      <div className="surface-card grid gap-3 p-4 sm:grid-cols-3">
        <div className="relative sm:col-span-2">
          <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]" />
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search stems, fronts, backs, or options…"
            aria-label="Search all questions"
            className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] pr-3 pl-9 text-sm focus:border-[var(--brand)] focus:outline-none"
          />
        </div>
        <select
          value={typeFilter}
          onChange={(e) => {
            setTypeFilter(e.target.value as "" | "mcq" | "qa");
            setPage(1);
          }}
          aria-label="Filter by question type"
          className="min-h-[44px] rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
        >
          <option value="">All types</option>
          <option value="mcq">MCQ only</option>
          <option value="qa">Q/A only</option>
        </select>
      </div>

      {isError && (
        <div role="alert" className="surface-card p-6 text-sm text-rose-600">
          {error instanceof Error ? error.message : "Could not load questions."}
        </div>
      )}

      {isLoading ? (
        <div className="surface-card h-56 animate-pulse" />
      ) : !data || data.items.length === 0 ? (
        <div className="surface-card p-10 text-center text-sm font-semibold text-[var(--text-muted)]">
          No cards match your filters.
        </div>
      ) : (
        <div className="space-y-3">
          {data.items.map((q) => (
            <AdminQuestionCard key={q.id} question={q} showOwner />
          ))}
          {data.total_pages > 1 && (
            <div className="flex items-center justify-between pt-2 text-xs font-semibold">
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
        </div>
      )}
    </div>
  );
}
