import { useMemo, useState } from "react";
import { AnimatePresence, m } from "motion/react";
import { KeyRound, Loader2, Mail, X } from "lucide-react";
import { PasswordInput } from "../common/PasswordInput";
import { PasswordStrengthMeter } from "../common/PasswordStrengthMeter";
import { apiFetch } from "../../lib/apiClient";
import { evaluatePasswordStrength } from "../../lib/passwordPolicy";
import { useUiStore } from "../../stores/uiStore";
import type { AdminUserSummary } from "../../types/api";

interface AdminPasswordResetModalProps {
  user: AdminUserSummary | null;
  onClose: () => void;
}

export function AdminPasswordResetModal({ user, onClose }: AdminPasswordResetModalProps) {
  const pushToast = useUiStore((s) => s.pushToast);
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [busyDirect, setBusyDirect] = useState(false);
  const [busyEmail, setBusyEmail] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const strength = useMemo(
    () =>
      evaluatePasswordStrength(newPassword, {
        name: user?.name,
        email: user?.email,
      }),
    [newPassword, user?.name, user?.email],
  );
  const mismatch = confirmPassword.length > 0 && newPassword !== confirmPassword;
  const canSubmit =
    strength.isValid &&
    confirmPassword.length > 0 &&
    newPassword === confirmPassword &&
    !busyDirect;

  const resetAndClose = () => {
    setNewPassword("");
    setConfirmPassword("");
    setErrorMsg(null);
    onClose();
  };

  const handleDirectReset = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!user || !canSubmit) return;
    setErrorMsg(null);
    setBusyDirect(true);
    try {
      const res = await apiFetch<{ message: string }>(
        `/admin/users/${user.id}/reset-password`,
        {
          method: "POST",
          body: {
            new_password: newPassword,
            confirm_new_password: confirmPassword,
          },
        },
      );
      pushToast({ title: "Password reset", description: res.message, variant: "success" });
      resetAndClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not reset password.");
    } finally {
      setBusyDirect(false);
    }
  };

  const handleSendEmailLink = async () => {
    if (!user || busyEmail) return;
    setErrorMsg(null);
    setBusyEmail(true);
    try {
      const res = await apiFetch<{ message: string }>(
        `/admin/users/${user.id}/send-reset-link`,
        { method: "POST" },
      );
      pushToast({ title: "Reset link sent", description: res.message, variant: "success" });
      resetAndClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not send reset email.");
    } finally {
      setBusyEmail(false);
    }
  };

  return (
    <AnimatePresence>
      {user && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center sm:items-center sm:p-4"
          role="dialog"
          aria-modal="true"
          aria-label={`Reset password for ${user.email}`}
          data-testid="admin-reset-password-modal"
        >
          <m.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={resetAndClose}
            className="absolute inset-0 bg-slate-950/50 backdrop-blur-xs"
          />
          <m.div
            initial={{ opacity: 0, y: 24, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 20, scale: 0.97 }}
            transition={{ type: "spring", stiffness: 360, damping: 32 }}
            className="surface-elevated relative z-10 w-full max-w-md rounded-t-3xl p-5 sm:rounded-2xl sm:p-6"
          >
            <div className="mb-4 flex items-start justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-amber-500/15 text-amber-700 dark:text-amber-300">
                  <KeyRound className="h-5 w-5" aria-hidden="true" />
                </span>
                <div className="min-w-0">
                  <h2 className="font-display text-base font-bold text-[var(--text-primary)]">
                    Reset User Password
                  </h2>
                  <p className="truncate text-xs text-[var(--text-muted)]">
                    {user.name} · {user.email}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={resetAndClose}
                aria-label="Close modal"
                className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-[var(--text-muted)] hover:bg-[var(--bg-muted)]"
              >
                <X className="h-5 w-5" aria-hidden="true" />
              </button>
            </div>

            <div className="mb-5 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5">
              <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
                Send a single-use reset link to <strong>{user.email}</strong>, or set a new password directly below (signs out all active sessions for this user).
              </p>
              <button
                type="button"
                disabled={busyEmail || busyDirect}
                onClick={() => void handleSendEmailLink()}
                className="touch-target mt-3 inline-flex w-full items-center justify-center gap-2 rounded-xl border border-indigo-400/40 bg-indigo-500/10 px-4 py-2 text-xs font-bold text-indigo-700 transition hover:bg-indigo-500/20 disabled:opacity-50 dark:text-indigo-200"
              >
                {busyEmail ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Mail className="h-4 w-4" aria-hidden="true" />
                )}
                {busyEmail ? "Sending link…" : "Email Reset Link Instead"}
              </button>
            </div>

            <form onSubmit={handleDirectReset} className="space-y-4">
              <label className="block space-y-1.5">
                <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
                  New Password
                </span>
                <PasswordInput
                  name="admin_new_password"
                  autoComplete="new-password"
                  minLength={12}
                  value={newPassword}
                  onChange={setNewPassword}
                  placeholder="At least 12 characters"
                />
                <PasswordStrengthMeter
                  password={newPassword}
                  name={user.name}
                  email={user.email}
                />
              </label>

              <label className="block space-y-1.5">
                <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
                  Confirm New Password
                </span>
                <PasswordInput
                  name="admin_confirm_new_password"
                  autoComplete="new-password"
                  minLength={12}
                  value={confirmPassword}
                  onChange={setConfirmPassword}
                  placeholder="Re-enter new password"
                  ariaInvalid={mismatch}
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

              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={resetAndClose}
                  className="touch-target rounded-xl border border-[var(--border-subtle)] px-4 text-sm font-semibold hover:bg-[var(--bg-muted)]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={!canSubmit}
                  className="touch-target inline-flex items-center justify-center gap-2 rounded-xl bg-[var(--brand)] px-5 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)] disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {busyDirect && <Loader2 className="h-4 w-4 animate-spin" />}
                  {busyDirect ? "Resetting…" : "Set New Password"}
                </button>
              </div>
            </form>
          </m.div>
        </div>
      )}
    </AnimatePresence>
  );
}
