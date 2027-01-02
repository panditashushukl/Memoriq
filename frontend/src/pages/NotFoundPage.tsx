import { Link } from "react-router-dom";
import { ArrowLeft, Home } from "lucide-react";
import { Logo } from "../components/brand/Logo";
import { SeoHead } from "../components/seo/SeoHead";
import { useAuthStore } from "../stores/authStore";

export default function NotFoundPage() {
  const user = useAuthStore((s) => s.user);
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center bg-[var(--bg-canvas)] px-4 text-center">
      <SeoHead
        title="Page not found — Memoriq"
        description="The requested Memoriq page could not be found."
        noIndex
      />
      <Logo />
      <p className="mt-8 font-mono text-sm font-bold text-[var(--brand)]">404</p>
      <h1 className="mt-1 font-display text-3xl font-extrabold tracking-tight">
        This card slipped out of the deck
      </h1>
      <p className="mt-2 max-w-md text-sm text-[var(--text-secondary)]">
        The page you are looking for doesn’t exist or may have moved.
      </p>
      <div className="mt-6 flex flex-wrap justify-center gap-3">
        <Link
          to={user ? "/dashboard" : "/"}
          className="touch-target inline-flex items-center gap-2 rounded-xl bg-[var(--brand)] px-5 py-2.5 text-sm font-bold text-white hover:bg-[var(--brand-hover)]"
        >
          <Home className="h-4 w-4" />
          {user ? "Open Dashboard" : "Go Home"}
        </Link>
        <Link
          to="/"
          className="touch-target inline-flex items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-5 py-2.5 text-sm font-semibold hover:bg-[var(--bg-muted)]"
        >
          <ArrowLeft className="h-4 w-4" />
          Landing page
        </Link>
      </div>
    </div>
  );
}
