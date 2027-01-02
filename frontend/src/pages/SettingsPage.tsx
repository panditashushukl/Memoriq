import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  Download,
  KeyRound,
  Loader2,
  Mail,
  MailCheck,
  Monitor,
  Moon,
  PackagePlus,
  Sun,
} from "lucide-react";
import { PasswordInput } from "../components/common/PasswordInput";
import { PasswordStrengthMeter } from "../components/common/PasswordStrengthMeter";
import { SeoHead } from "../components/seo/SeoHead";
import { exportLibraryToAnki } from "../lib/ankiExport";
import { apiFetch } from "../lib/apiClient";
import { evaluatePasswordStrength } from "../lib/passwordPolicy";
import { useAuthStore } from "../stores/authStore";
import { useUiStore } from "../stores/uiStore";
import type { AuthResponse, ThemePreference, UserOut } from "../types/api";

const THEMES: { id: ThemePreference; label: string; icon: typeof Sun }[] = [
  { id: "light", label: "Light", icon: Sun },
  { id: "dark", label: "Dark", icon: Moon },
  { id: "system", label: "System", icon: Monitor },
];

export default function SettingsPage() {
  const user = useAuthStore((s) => s.user);
  const setUser = useAuthStore((s) => s.setUser);
  const theme = useUiStore((s) => s.theme);
  const setTheme = useUiStore((s) => s.setTheme);
  const reducedMotion = useUiStore((s) => s.reducedMotion);
  const setReducedMotion = useUiStore((s) => s.setReducedMotion);
  const pushToast = useUiStore((s) => s.pushToast);

  // Profile & preferences state
  const [name, setName] = useState(user?.name ?? "");
  const [savingProfile, setSavingProfile] = useState(false);

  // Update email state
  const [newEmail, setNewEmail] = useState("");
  const [emailCurrentPassword, setEmailCurrentPassword] = useState("");
  const [savingEmail, setSavingEmail] = useState(false);
  const [emailError, setEmailError] = useState<string | null>(null);

  // Change password state
  const [pwCurrent, setPwCurrent] = useState("");
  const [pwNew, setPwNew] = useState("");
  const [pwConfirm, setPwConfirm] = useState("");
  const [savingPw, setSavingPw] = useState(false);
  const [pwError, setPwError] = useState<string | null>(null);
  const [sendingResetLink, setSendingResetLink] = useState(false);
  const [resetLinkMessage, setResetLinkMessage] = useState<string | null>(null);
  const [exportingLibrary, setExportingLibrary] = useState(false);

  const handleExportFullLibrary = async () => {
    setExportingLibrary(true);
    try {
      const filename = await exportLibraryToAnki();
      pushToast({
        title: "Library exported",
        description: `Downloaded ${filename}`,
        variant: "success",
      });
    } catch (err) {
      pushToast({
        title: "Export failed",
        description: err instanceof Error ? err.message : undefined,
        variant: "error",
      });
    } finally {
      setExportingLibrary(false);
    }
  };

  const pwStrength = useMemo(
    () => evaluatePasswordStrength(pwNew, { name: user?.name, email: user?.email }),
    [pwNew, user?.name, user?.email],
  );
  const pwMismatch = pwConfirm.length > 0 && pwNew !== pwConfirm;
  const canSubmitPassword =
    pwCurrent.length > 0 &&
    pwStrength.isValid &&
    pwConfirm.length > 0 &&
    pwNew === pwConfirm &&
    !savingPw;

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    try {
      const updated = await apiFetch<UserOut>("/auth/me", {
        method: "PATCH",
        body: {
          name: name.trim(),
          preferences: { theme, reduced_motion: reducedMotion },
        },
      });
      setUser(updated);
      pushToast({ title: "Preferences saved", variant: "success" });
    } catch (err) {
      pushToast({
        title: "Failed to save",
        description: err instanceof Error ? err.message : undefined,
        variant: "error",
      });
    } finally {
      setSavingProfile(false);
    }
  };

  const handleUpdateEmail = async (e: React.FormEvent) => {
    e.preventDefault();
    setEmailError(null);
    if (!newEmail.trim() || !emailCurrentPassword) {
      setEmailError("Please enter your new email and current password.");
      return;
    }
    setSavingEmail(true);
    try {
      const res = await apiFetch<AuthResponse>("/users/me/email", {
        method: "PATCH",
        body: {
          new_email: newEmail.trim(),
          current_password: emailCurrentPassword,
        },
      });
      setUser(res.user);
      setNewEmail("");
      setEmailCurrentPassword("");
      pushToast({
        title: "Email address updated",
        description: `Signed in as ${res.user.email}.`,
        variant: "success",
      });
    } catch (err) {
      setEmailError(err instanceof Error ? err.message : "Could not update email address.");
    } finally {
      setSavingEmail(false);
    }
  };

  const handleUpdatePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setPwError(null);
    if (pwNew !== pwConfirm) {
      setPwError("New passwords do not match.");
      return;
    }
    if (!pwStrength.isValid) {
      setPwError("Please choose a stronger password that meets all requirements.");
      return;
    }
    setSavingPw(true);
    try {
      const res = await apiFetch<AuthResponse>("/users/me/password", {
        method: "PATCH",
        body: {
          current_password: pwCurrent,
          new_password: pwNew,
          confirm_new_password: pwConfirm,
        },
      });
      setUser(res.user);
      setPwCurrent("");
      setPwNew("");
      setPwConfirm("");
      pushToast({
        title: "Password updated",
        description: "Other active sessions have been signed out for your security.",
        variant: "success",
      });
    } catch (err) {
      setPwError(err instanceof Error ? err.message : "Could not update password.");
    } finally {
      setSavingPw(false);
    }
  };

  const handleSendResetLink = async () => {
    if (!user?.email || sendingResetLink) return;
    setPwError(null);
    setResetLinkMessage(null);
    setSendingResetLink(true);
    try {
      const res = await apiFetch<{ message: string }>("/auth/forgot-password", {
        method: "POST",
        body: { email: user.email },
        skipAuth: true,
      });
      setResetLinkMessage(res.message);
      pushToast({
        title: "Reset link sent",
        description: `Check ${user.email} for your password reset link.`,
        variant: "success",
      });
    } catch (err) {
      setPwError(err instanceof Error ? err.message : "Could not send password reset link.");
    } finally {
      setSendingResetLink(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-3xl space-y-6 p-4 sm:p-6 lg:p-8">
      <SeoHead
        title="Settings — Memoriq"
        description="Manage your account security, email, password, and display preferences."
        noIndex
      />

      <div>
        <h1 className="font-display text-2xl font-extrabold tracking-tight sm:text-3xl">
          Settings
        </h1>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">
          Manage your profile, appearance, and account security.
        </p>
      </div>

      {/* Profile & Preferences */}
      <form onSubmit={handleSaveProfile} className="surface-card space-y-6 p-5 sm:p-7">
        <h2 className="font-display text-base font-bold text-[var(--text-primary)]">
          Profile &amp; Appearance
        </h2>

        <label className="block space-y-1.5">
          <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
            Display Name
          </span>
          <input
            type="text"
            autoComplete="name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 text-sm focus:border-[var(--brand)] focus:outline-none"
          />
        </label>

        <div className="space-y-1.5">
          <span className="block text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
            Current Email
          </span>
          <p className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-muted)]/50 px-3.5 py-2.5 text-sm text-[var(--text-secondary)]">
            {user?.email}
          </p>
        </div>

        <div className="space-y-2">
          <span className="block text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
            Appearance
          </span>
          <div className="grid grid-cols-3 gap-2.5">
            {THEMES.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                aria-pressed={theme === id}
                onClick={() => setTheme(id)}
                className={`touch-target flex items-center justify-center gap-2 rounded-xl border px-3 py-2.5 text-sm font-semibold transition ${
                  theme === id
                    ? "border-[var(--brand)] bg-[var(--brand-soft)] text-[var(--brand-text)]"
                    : "border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-secondary)] hover:bg-[var(--bg-muted)]"
                }`}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                {label}
              </button>
            ))}
          </div>
        </div>

        <label className="flex min-h-[44px] cursor-pointer items-center justify-between gap-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-4 py-3">
          <div>
            <p className="text-sm font-semibold text-[var(--text-primary)]">Reduced Motion</p>
            <p className="text-xs text-[var(--text-muted)]">
              Minimizes card flips and slide transitions.
            </p>
          </div>
          <input
            type="checkbox"
            checked={reducedMotion}
            onChange={(e) => setReducedMotion(e.target.checked)}
            className="h-5 w-5 accent-indigo-600"
          />
        </label>

        <button
          type="submit"
          disabled={savingProfile}
          className="touch-target inline-flex items-center justify-center rounded-xl bg-[var(--brand)] px-6 py-2.5 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)] disabled:opacity-50"
        >
          {savingProfile ? "Saving…" : "Save Preferences"}
        </button>
      </form>

      {/* Account Security: Update Email */}
      <form
        onSubmit={handleUpdateEmail}
        className="surface-card space-y-5 p-5 sm:p-7"
        data-testid="update-email-form"
      >
        <div className="flex items-center gap-2.5">
          <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-[var(--brand-soft)] text-[var(--brand)]">
            <Mail className="h-4.5 w-4.5" aria-hidden="true" />
          </span>
          <div>
            <h2 className="font-display text-base font-bold text-[var(--text-primary)]">
              Account Security — Update Email
            </h2>
            <p className="text-xs text-[var(--text-muted)]">
              Confirm your current password to switch your sign-in email address.
            </p>
          </div>
        </div>

        <div
          role="note"
          data-testid="authentic-email-warning"
          className="flex items-start gap-2 rounded-xl border border-amber-500/35 bg-amber-500/10 px-3.5 py-2.5 text-xs leading-relaxed text-amber-900 dark:text-amber-200"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>
            Please use your <strong>real, authentic email address</strong> — not a random one. If you forget your password, your reset link will only be sent to this email; without access to it, your saved study data will be lost.
          </span>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block space-y-1.5">
            <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              New Email
            </span>
            <input
              type="email"
              name="new_email"
              autoComplete="email"
              required
              value={newEmail}
              onChange={(e) => setNewEmail(e.target.value)}
              placeholder="new-email@example.com"
              className="min-h-[44px] w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 text-sm focus:border-[var(--brand)] focus:outline-none"
            />
          </label>
          <label className="block space-y-1.5">
            <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              Current Password
            </span>
            <PasswordInput
              name="email_current_password"
              autoComplete="current-password"
              value={emailCurrentPassword}
              onChange={setEmailCurrentPassword}
              placeholder="Enter current password"
            />
          </label>
        </div>

        {emailError && (
          <p role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs font-medium text-rose-700 dark:text-rose-200">
            {emailError}
          </p>
        )}

        <button
          type="submit"
          disabled={savingEmail || !newEmail.trim() || !emailCurrentPassword}
          className="touch-target inline-flex items-center justify-center rounded-xl bg-[var(--brand)] px-6 py-2.5 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)] disabled:cursor-not-allowed disabled:opacity-50"
        >
          {savingEmail ? "Updating email…" : "Update Email"}
        </button>
      </form>

      {/* Account Security: Change Password */}
      <form
        onSubmit={handleUpdatePassword}
        className="surface-card space-y-5 p-5 sm:p-7"
        data-testid="update-password-form"
      >
        <div className="flex items-center gap-2.5">
          <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-500/12 text-emerald-700 dark:text-emerald-300">
            <KeyRound className="h-4.5 w-4.5" aria-hidden="true" />
          </span>
          <div>
            <h2 className="font-display text-base font-bold text-[var(--text-primary)]">
              Account Security — Change Password
            </h2>
            <p className="text-xs text-[var(--text-muted)]">
              Changing your password signs out all other active devices immediately.
            </p>
          </div>
        </div>

        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <label
              htmlFor="change-pw-current-input"
              className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase"
            >
              Current Password
            </label>
            <button
              type="button"
              data-testid="profile-forgot-password-btn"
              onClick={handleSendResetLink}
              disabled={sendingResetLink}
              className="inline-flex items-center gap-1 text-xs font-semibold text-[var(--brand)] transition hover:underline disabled:opacity-60"
            >
              {sendingResetLink && <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />}
              Forgot password?
            </button>
          </div>
          <PasswordInput
            id="change-pw-current-input"
            name="current_password"
            autoComplete="current-password"
            value={pwCurrent}
            onChange={setPwCurrent}
            placeholder="Enter your current password"
            testId="change-pw-current"
          />
        </div>

        {resetLinkMessage && (
          <div
            role="status"
            data-testid="profile-reset-link-sent"
            className="flex items-start gap-2 rounded-xl border border-emerald-500/35 bg-emerald-500/10 px-3.5 py-2.5 text-xs leading-relaxed text-emerald-900 dark:text-emerald-200"
          >
            <MailCheck className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>
              <strong>{resetLinkMessage}</strong> We sent a single-use reset link to{" "}
              <span className="font-semibold">{user?.email}</span>. Check your inbox (and spam folder) to set a new password.
            </span>
          </div>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block space-y-1.5">
            <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              New Password
            </span>
            <PasswordInput
              name="new_password"
              autoComplete="new-password"
              minLength={12}
              value={pwNew}
              onChange={setPwNew}
              placeholder="At least 12 characters"
              testId="change-pw-new"
            />
          </label>
          <label className="block space-y-1.5">
            <span className="text-xs font-bold tracking-wide text-[var(--text-secondary)] uppercase">
              Confirm New Password
            </span>
            <PasswordInput
              name="confirm_new_password"
              autoComplete="new-password"
              minLength={12}
              value={pwConfirm}
              onChange={setPwConfirm}
              placeholder="Re-enter new password"
              ariaInvalid={pwMismatch}
              testId="change-pw-confirm"
            />
          </label>
        </div>

        <PasswordStrengthMeter password={pwNew} name={user?.name} email={user?.email} />

        {pwMismatch && (
          <p role="alert" className="text-xs font-medium text-rose-600 dark:text-rose-400">
            New passwords do not match.
          </p>
        )}

        {pwError && (
          <p role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs font-medium text-rose-700 dark:text-rose-200">
            {pwError}
          </p>
        )}

        <button
          type="submit"
          disabled={!canSubmitPassword}
          data-testid="change-pw-submit"
          className="touch-target inline-flex items-center justify-center rounded-xl bg-[var(--brand)] px-6 py-2.5 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)] disabled:cursor-not-allowed disabled:opacity-50"
        >
          {savingPw ? "Updating password…" : "Update Password"}
        </button>
      </form>

      {/* Data & Portability */}
      <section className="surface-card space-y-4 p-5 sm:p-7" data-testid="data-portability-section">
        <div className="flex items-center gap-2.5">
          <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-500/12 text-[var(--brand)]">
            <Download className="h-4.5 w-4.5" aria-hidden="true" />
          </span>
          <div>
            <h2 className="font-display text-base font-bold text-[var(--text-primary)]">
              Data &amp; Portability
            </h2>
            <p className="text-xs text-[var(--text-muted)]">
              Move your entire flashcard library between Memoriq and Anki anytime.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap gap-2.5">
          <button
            type="button"
            disabled={exportingLibrary}
            onClick={() => void handleExportFullLibrary()}
            data-testid="settings-export-all-anki"
            className="touch-target inline-flex items-center justify-center gap-2 rounded-xl bg-[var(--brand)] px-5 py-2.5 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)] disabled:opacity-50"
          >
            {exportingLibrary ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Download className="h-4 w-4" aria-hidden="true" />
            )}
            {exportingLibrary ? "Preparing deck…" : "Export Full Library (.apkg)"}
          </button>

          <Link
            to="/create?tab=anki"
            className="touch-target inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-5 py-2.5 text-sm font-semibold text-[var(--text-primary)] hover:bg-[var(--bg-muted)]"
          >
            <PackagePlus className="h-4 w-4" aria-hidden="true" />
            Import Anki Deck
          </Link>
        </div>
      </section>
    </div>
  );
}
