import { useState } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, Loader2, MailCheck } from "lucide-react";
import { Logo } from "../components/brand/Logo";
import { SeoHead } from "../components/seo/SeoHead";
import { apiFetch } from "../lib/apiClient";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [loading, setLoading] = useState(false);
  const [submittedMsg, setSubmittedMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setLoading(true);
    try {
      const res = await apiFetch<{ message: string }>("/auth/forgot-password", {
        method: "POST",
        body: { email: email.trim() },
        skipAuth: true,
      });
      setSubmittedMsg(res.message);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not send reset link.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-dvh flex-col items-center justify-center bg-[var(--bg-canvas)] px-4 py-10">
      <SeoHead
        title="Forgot password — Memoriq"
        description="Request a single-use password reset link delivered to your email inbox."
        canonicalPath="/forgot-password"
      />
      <Link to="/" className="mb-6">
        <Logo />
      </Link>

      <main className="surface-card w-full max-w-md p-6 sm:p-8">
        <h1 className="font-display text-2xl font-extrabold tracking-tight">
          Reset your password
        </h1>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">
          Enter your registered email address and we&apos;ll send you a time-limited, single-use reset link.
        </p>

        {submittedMsg ? (
          <div className="mt-6 space-y-4">
            <div className="flex items-start gap-2.5 rounded-2xl border border-emerald-500/30 bg-emerald-500/10 p-4 text-sm text-emerald-800 dark:text-emerald-200">
              <MailCheck className="mt-0.5 h-5 w-5 shrink-0" />
              <div className="space-y-1">
                <p className="font-semibold">{submittedMsg}</p>
                <p className="text-xs opacity-90">
                  Check your inbox (and spam folder) and click the link to choose a new password. The link expires in 30 minutes.
                </p>
              </div>
            </div>
            <Link
              to="/login"
              className="touch-target inline-flex w-full items-center justify-center gap-2 rounded-xl border border-[var(--border-subtle)] text-sm font-semibold hover:bg-[var(--bg-muted)]"
            >
              <ArrowLeft className="h-4 w-4" />
              Back to sign in
            </Link>
          </div>
        ) : (
          <form onSubmit={handleRequest} className="mt-6 space-y-4">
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
                placeholder="you@gmail.com"
                className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 text-sm focus:border-[var(--brand)] focus:outline-none"
              />
            </label>
            {errorMsg && (
              <p role="alert" className="text-xs font-medium text-rose-600 dark:text-rose-400">
                {errorMsg}
              </p>
            )}
            <button
              type="submit"
              disabled={loading}
              className="touch-target inline-flex w-full items-center justify-center gap-2 rounded-xl bg-[var(--brand)] px-5 py-3 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)] disabled:opacity-60"
            >
              {loading && <Loader2 className="h-4 w-4 animate-spin" />}
              Send Reset Link
            </button>
            <Link
              to="/login"
              className="flex items-center justify-center gap-1.5 pt-1 text-xs font-semibold text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to sign in
            </Link>
          </form>
        )}
      </main>
    </div>
  );
}
