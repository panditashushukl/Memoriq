import { useState } from "react";
import { Eye, EyeOff } from "lucide-react";

interface PasswordInputProps {
  id?: string;
  name?: string;
  autoComplete: "current-password" | "new-password";
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  required?: boolean;
  minLength?: number;
  maxLength?: number;
  ariaInvalid?: boolean;
  ariaDescribedBy?: string;
  testId?: string;
}

export function PasswordInput({
  id,
  name,
  autoComplete,
  value,
  onChange,
  placeholder = "••••••••••••",
  required = true,
  minLength,
  maxLength = 128,
  ariaInvalid,
  ariaDescribedBy,
  testId,
}: PasswordInputProps) {
  const [visible, setVisible] = useState(false);

  return (
    <div className="relative">
      <input
        id={id}
        name={name}
        type={visible ? "text" : "password"}
        autoComplete={autoComplete}
        required={required}
        minLength={minLength}
        maxLength={maxLength}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        aria-invalid={ariaInvalid}
        aria-describedby={ariaDescribedBy}
        data-testid={testId}
        className={`min-h-[44px] w-full rounded-xl border bg-[var(--bg-canvas)] py-2.5 pr-12 pl-3.5 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none ${
          ariaInvalid
            ? "border-rose-500 focus:border-rose-500"
            : "border-[var(--border-subtle)] focus:border-[var(--brand)]"
        }`}
      />
      <button
        type="button"
        onClick={() => setVisible((v) => !v)}
        aria-label={visible ? "Hide password" : "Show password"}
        className="absolute inset-y-0 right-0 flex w-11 items-center justify-center rounded-r-xl text-[var(--text-muted)] transition hover:text-[var(--text-primary)]"
      >
        {visible ? (
          <EyeOff className="h-4 w-4" aria-hidden="true" />
        ) : (
          <Eye className="h-4 w-4" aria-hidden="true" />
        )}
      </button>
    </div>
  );
}
