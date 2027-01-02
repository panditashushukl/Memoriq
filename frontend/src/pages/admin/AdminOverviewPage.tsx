import { Link } from "react-router-dom";
import {
  ArrowRight,
  BookOpen,
  FolderTree,
  Layers,
  ShieldCheck,
  Users,
  Zap,
} from "lucide-react";
import { PageSkeleton } from "../../components/common/Skeletons";
import { SeoHead } from "../../components/seo/SeoHead";
import { useAdminOverviewQuery } from "../../hooks/useQueries";

export default function AdminOverviewPage() {
  const { data, isLoading, isError, error } = useAdminOverviewQuery();

  if (isLoading) return <PageSkeleton />;
  if (isError || !data) {
    return (
      <div className="mx-auto max-w-4xl p-6">
        <div role="alert" className="surface-card p-6 text-sm text-rose-600">
          {error instanceof Error ? error.message : "Could not load overview."}
        </div>
      </div>
    );
  }

  const cards = [
    { label: "Total Users", value: data.total_users, sub: `${data.active_users} active`, icon: Users, color: "text-indigo-600 dark:text-indigo-300", bg: "bg-indigo-500/10" },
    { label: "Folders", value: data.total_folders, sub: "Across all accounts", icon: FolderTree, color: "text-sky-600 dark:text-sky-300", bg: "bg-sky-500/10" },
    { label: "Questions", value: data.total_questions, sub: `${data.mcq_count} MCQ · ${data.qa_count} Q/A`, icon: Layers, color: "text-violet-600 dark:text-violet-300", bg: "bg-violet-500/10" },
    { label: "Total Reviews", value: data.total_reviews, sub: "Practiced submissions", icon: Zap, color: "text-emerald-600 dark:text-emerald-300", bg: "bg-emerald-500/10" },
  ];

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 p-4 sm:p-6 lg:p-8">
      <SeoHead title="Admin Overview — Memoriq" description="Platform overview console." noIndex />

      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500/15 px-2.5 py-1 text-[11px] font-bold text-amber-800 uppercase dark:text-amber-200">
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
            Admin Console
          </span>
          <h1 className="mt-2 font-display text-2xl font-extrabold tracking-tight sm:text-3xl">
            Platform Overview
          </h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Read-only inspection across users, nested folders, and study cards. All access is audited.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            to="/admin/users"
            className="touch-target inline-flex items-center gap-2 rounded-xl bg-[var(--brand)] px-4 py-2.5 text-sm font-bold text-white hover:bg-[var(--brand-hover)]"
          >
            <Users className="h-4 w-4" aria-hidden="true" />
            Browse Users
          </Link>
          <Link
            to="/admin/questions"
            className="touch-target inline-flex items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2.5 text-sm font-semibold hover:bg-[var(--bg-muted)]"
          >
            <BookOpen className="h-4 w-4" aria-hidden="true" />
            Question Inspector
          </Link>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
        {cards.map(({ label, value, sub, icon: Icon, color, bg }) => (
          <div key={label} className="surface-card p-4 sm:p-5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-[var(--text-muted)]">{label}</span>
              <span className={`inline-flex h-8 w-8 items-center justify-center rounded-xl ${bg} ${color}`}>
                <Icon className="h-4 w-4" aria-hidden="true" />
              </span>
            </div>
            <p className="mt-2 font-display text-2xl font-extrabold tabular-nums sm:text-3xl">
              {value}
            </p>
            <p className="mt-0.5 text-xs text-[var(--text-muted)]">{sub}</p>
          </div>
        ))}
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Link
          to="/admin/users"
          className="surface-card group flex items-center justify-between gap-4 p-6 transition hover:border-indigo-400/50"
        >
          <div>
            <h2 className="text-base font-bold group-hover:text-[var(--brand)]">
              Users Directory
            </h2>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              Search accounts and drill down into any user&apos;s nested folder tree and cards.
            </p>
          </div>
          <ArrowRight className="h-5 w-5 shrink-0 text-[var(--text-muted)] group-hover:text-[var(--brand)]" />
        </Link>

        <Link
          to="/admin/questions"
          className="surface-card group flex items-center justify-between gap-4 p-6 transition hover:border-indigo-400/50"
        >
          <div>
            <h2 className="text-base font-bold group-hover:text-[var(--brand)]">
              Global Questions Inspector
            </h2>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              Search MCQ and Q/A cards across the entire platform with owner metadata.
            </p>
          </div>
          <ArrowRight className="h-5 w-5 shrink-0 text-[var(--text-muted)] group-hover:text-[var(--brand)]" />
        </Link>
      </div>
    </div>
  );
}
