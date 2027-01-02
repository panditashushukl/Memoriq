import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ArrowRight, Loader2 } from "lucide-react";
import { Logo } from "../components/brand/Logo";
import { PasswordInput } from "../components/common/PasswordInput";
import { SeoHead } from "../components/seo/SeoHead";
import { apiFetch } from "../lib/apiClient";
import { useAuthStore } from "../stores/authStore";
import type { AuthResponse } from "../types/api";

export default function LoginPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const setUser = useAuthStore((s) => s.setUser);

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const redirectTo = params.get("redirectTo") || "/dashboard";
  const safeRedirect =
    redirectTo.startsWith("/") && !redirectTo.startsWith("//")
      ? redirectTo
      : "/dashboard";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (!email.trim() || !password) {
      setErrorMsg("Please enter your email and password.");
      return;
    }

    setLoading(true);
    try {
      const res = await apiFetch<AuthResponse>("/auth/login", {
        method: "POST",
        body: { email: email.trim(), password },
        skipAuth: true,
      });
      setUser(res.user);
      navigate(safeRedirect, { replace: true });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Invalid email or password.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-dvh flex-col items-center justify-center bg-[var(--bg-canvas)] px-4 py-10">
      <SeoHead
        title="Sign in — Memoriq"
        description="Sign in to Memoriq to resume your study queue and folders."
        canonicalPath="/login"
      />
      <Link to="/" className="mb-6">
        <Logo />
      </Link>

      <main className="surface-card w-full max-w-md p-6 sm:p-8">
        <h1 className="font-display text-2xl font-extrabold tracking-tight text-[var(--text-primary)]">
          Welcome back
        </h1>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">
          Sign in to pick up right where your study session left off.
        </p>

        <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          <label className="block space-y-1.5">
            <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              Email
            </span>
            <input
              type="email"
              name="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 text-sm text-[var(--text-primary)] focus:border-[var(--brand)] focus:outline-none"
            />
          </label>

          <label className="block space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
                Password
              </span>
              <Link
                to="/forgot-password"
                className="text-xs font-semibold text-[var(--brand)] hover:underline"
              >
                Forgot password?
              </Link>
            </div>
            <PasswordInput
              name="password"
              autoComplete="current-password"
              value={password}
              onChange={setPassword}
              placeholder="Enter your password"
            />
          </label>

          {errorMsg && (
            <p
              role="alert"
              className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs font-medium text-rose-700 dark:text-rose-200"
            >
              {errorMsg}
            </p>
          )}

          <button
            type="submit"
            disabled={loading}
            className="touch-target inline-flex w-full items-center justify-center gap-2 rounded-xl bg-[var(--brand)] px-5 py-3 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)] disabled:opacity-60"
          >
            {loading && <Loader2 className="h-4 w-4 animate-spin" />}
            {loading ? "Signing in…" : "Sign in"}
            {!loading && <ArrowRight className="h-4 w-4" aria-hidden="true" />}
          </button>
        </form>

        <p className="mt-5 text-center text-xs text-[var(--text-secondary)]">
          New to Memoriq?{" "}
          <Link to="/signup" className="font-bold text-[var(--brand)] hover:underline">
            Create an account
          </Link>
        </p>
      </main>
    </div>
  );
}
