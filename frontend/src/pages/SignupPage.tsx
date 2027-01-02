import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AlertTriangle, ArrowRight, Loader2 } from "lucide-react";
import { Logo } from "../components/brand/Logo";
import { PasswordInput } from "../components/common/PasswordInput";
import { PasswordStrengthMeter } from "../components/common/PasswordStrengthMeter";
import { SeoHead } from "../components/seo/SeoHead";
import { apiFetch } from "../lib/apiClient";
import { evaluatePasswordStrength } from "../lib/passwordPolicy";
import { useAuthStore } from "../stores/authStore";
import type { AuthResponse } from "../types/api";

export default function SignupPage() {
  const navigate = useNavigate();
  const setUser = useAuthStore((s) => s.setUser);

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const strength = useMemo(
    () => evaluatePasswordStrength(password, { name, email }),
    [password, name, email],
  );
  const mismatch = confirmPassword.length > 0 && password !== confirmPassword;
  const canSubmit =
    name.trim().length > 0 &&
    email.trim().length > 0 &&
    strength.isValid &&
    confirmPassword.length > 0 &&
    password === confirmPassword &&
    !loading;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (!strength.isValid) {
      setErrorMsg("Please choose a stronger password that meets all requirements.");
      return;
    }
    if (password !== confirmPassword) {
      setErrorMsg("Passwords do not match.");
      return;
    }

    setLoading(true);
    try {
      const res = await apiFetch<AuthResponse>("/auth/signup", {
        method: "POST",
        body: {
          name: name.trim(),
          email: email.trim(),
          password,
          confirm_password: confirmPassword,
        },
        skipAuth: true,
      });
      setUser(res.user);
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not create your account.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-dvh flex-col items-center justify-center bg-[var(--bg-canvas)] px-4 py-10">
      <SeoHead
        title="Create your account — Memoriq"
        description="Start memorizing faster with Memoriq. Organize nested folders and review with adaptive flashcards."
        canonicalPath="/signup"
      />
      <Link to="/" className="mb-6">
        <Logo />
      </Link>

      <main className="surface-card w-full max-w-md p-6 sm:p-8">
        <h1 className="font-display text-2xl font-extrabold tracking-tight text-[var(--text-primary)]">
          Create your account
        </h1>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">
          Start building high-retention decks in under a minute.
        </p>

        <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          <label className="block space-y-1.5">
            <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              Full name
            </span>
            <input
              type="text"
              name="name"
              autoComplete="name"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Alex Rivera"
              className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 text-sm text-[var(--text-primary)] focus:border-[var(--brand)] focus:outline-none"
            />
          </label>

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
            <div
              role="note"
              data-testid="authentic-email-warning"
              className="flex items-start gap-2 rounded-xl border border-amber-500/35 bg-amber-500/10 px-3 py-2 text-[11px] leading-relaxed text-amber-900 dark:text-amber-200"
            >
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>
                Please use your <strong>real, authentic email address</strong> — not a random one. Password reset links are sent only to this email, and if you forget your password without access to it, your study data will be lost.
              </span>
            </div>
          </label>

          <label className="block space-y-1.5">
            <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              Password
            </span>
            <PasswordInput
              name="password"
              autoComplete="new-password"
              minLength={12}
              value={password}
              onChange={setPassword}
              placeholder="At least 12 characters"
              testId="signup-password"
            />
            <PasswordStrengthMeter password={password} name={name} email={email} />
          </label>

          <label className="block space-y-1.5">
            <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              Confirm password
            </span>
            <PasswordInput
              name="confirm_password"
              autoComplete="new-password"
              minLength={12}
              value={confirmPassword}
              onChange={setConfirmPassword}
              placeholder="Re-enter your password"
              ariaInvalid={mismatch}
              ariaDescribedBy={mismatch ? "signup-confirm-error" : undefined}
              testId="signup-confirm-password"
            />
            {mismatch && (
              <p
                id="signup-confirm-error"
                role="alert"
                className="text-xs font-medium text-rose-600 dark:text-rose-400"
              >
                Passwords do not match.
              </p>
            )}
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
            disabled={!canSubmit}
            data-testid="signup-submit"
            className="touch-target inline-flex w-full items-center justify-center gap-2 rounded-xl bg-[var(--brand)] px-5 py-3 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {loading && <Loader2 className="h-4 w-4 animate-spin" />}
            {loading ? "Creating account…" : "Create account"}
            {!loading && <ArrowRight className="h-4 w-4" aria-hidden="true" />}
          </button>
        </form>

        <p className="mt-5 text-center text-xs text-[var(--text-secondary)]">
          Already have an account?{" "}
          <Link to="/login" className="font-bold text-[var(--brand)] hover:underline">
            Sign in
          </Link>
        </p>
      </main>
    </div>
  );
}
