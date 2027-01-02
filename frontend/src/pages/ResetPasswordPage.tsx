import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { AlertTriangle, ArrowLeft, CheckCircle2, Loader2 } from "lucide-react";
import { Logo } from "../components/brand/Logo";
import { PasswordInput } from "../components/common/PasswordInput";
import { PasswordStrengthMeter } from "../components/common/PasswordStrengthMeter";
import { SeoHead } from "../components/seo/SeoHead";
import { apiFetch } from "../lib/apiClient";
import { evaluatePasswordStrength } from "../lib/passwordPolicy";

export default function ResetPasswordPage() {
  const [params] = useSearchParams();
  const token = (params.get("token") || "").trim();

  const [newPassword, setNewPassword] = useState("");
  const [confirmNewPassword, setConfirmNewPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [doneMsg, setDoneMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const strength = useMemo(() => evaluatePasswordStrength(newPassword), [newPassword]);
  const mismatch =
    confirmNewPassword.length > 0 && newPassword !== confirmNewPassword;
  const canSubmit =
    token.length >= 10 &&
    strength.isValid &&
    confirmNewPassword.length > 0 &&
    newPassword === confirmNewPassword &&
    !loading;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (!token) {
      setErrorMsg("Reset link is missing or incomplete. Please request a new email link.");
      return;
    }
    if (newPassword !== confirmNewPassword) {
      setErrorMsg("Passwords do not match.");
      return;
    }
    setLoading(true);
    try {
      const res = await apiFetch<{ message: string }>("/auth/reset-password", {
        method: "POST",
        body: {
          token,
          new_password: newPassword,
          confirm_new_password: confirmNewPassword,
        },
        skipAuth: true,
      });
      setDoneMsg(res.message);
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "This reset link is invalid or expired. Please request a new one.",
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-dvh flex-col items-center justify-center bg-[var(--bg-canvas)] px-4 py-10">
      <SeoHead
        title="Choose a new password — Memoriq"
        description="Complete your Memoriq password reset using your emailed link."
        noIndex
      />
      <Link to="/" className="mb-6">
        <Logo />
      </Link>

      <main className="surface-card w-full max-w-md p-6 sm:p-8">
        <h1 className="font-display text-2xl font-extrabold tracking-tight">
          Choose a new password
        </h1>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">
          Set a strong new password to regain access to your account.
        </p>

        {doneMsg ? (
          <div className="mt-6 space-y-4">
            <div className="flex items-start gap-2.5 rounded-2xl border border-emerald-500/30 bg-emerald-500/10 p-4 text-sm text-emerald-800 dark:text-emerald-200">
              <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0" />
              <p>{doneMsg}</p>
            </div>
            <Link
              to="/login"
              className="touch-target inline-flex w-full items-center justify-center rounded-xl bg-[var(--brand)] px-5 py-3 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)]"
            >
              Sign in with new password
            </Link>
          </div>
        ) : token.length < 10 ? (
          <div className="mt-6 space-y-4">
            <div
              role="alert"
              className="flex items-start gap-2.5 rounded-2xl border border-amber-500/35 bg-amber-500/10 p-4 text-sm text-amber-900 dark:text-amber-200"
            >
              <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" />
              <p>
                This password reset link is missing or incomplete. Please open the full link from your email or request a new one.
              </p>
            </div>
            <Link
              to="/forgot-password"
              className="touch-target inline-flex w-full items-center justify-center rounded-xl bg-[var(--brand)] px-5 py-3 text-sm font-bold text-white"
            >
              Request new reset link
            </Link>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
            <label className="block space-y-1.5">
              <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
                New password
              </span>
              <PasswordInput
                name="new_password"
                autoComplete="new-password"
                minLength={12}
                value={newPassword}
                onChange={setNewPassword}
                placeholder="At least 12 characters"
                testId="reset-pw-new"
              />
              <PasswordStrengthMeter password={newPassword} />
            </label>

            <label className="block space-y-1.5">
              <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
                Confirm new password
              </span>
              <PasswordInput
                name="confirm_new_password"
                autoComplete="new-password"
                minLength={12}
                value={confirmNewPassword}
                onChange={setConfirmNewPassword}
                placeholder="Re-enter your new password"
                ariaInvalid={mismatch}
                testId="reset-pw-confirm"
              />
              {mismatch && (
                <p role="alert" className="text-xs font-medium text-rose-600 dark:text-rose-400">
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
              data-testid="reset-pw-submit"
              className="touch-target inline-flex w-full items-center justify-center gap-2 rounded-xl bg-[var(--brand)] px-5 py-3 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {loading && <Loader2 className="h-4 w-4 animate-spin" />}
              Update password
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
