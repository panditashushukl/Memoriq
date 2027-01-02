import { Check, Circle } from "lucide-react";
import { evaluatePasswordStrength } from "../../lib/passwordPolicy";

interface PasswordStrengthMeterProps {
  password: string;
  name?: string;
  email?: string;
}

export function PasswordStrengthMeter({ password, name, email }: PasswordStrengthMeterProps) {
  if (!password) return null;
  const result = evaluatePasswordStrength(password, { name, email });

  return (
    <div className="space-y-2 pt-1.5" data-testid="password-strength-meter">
      <div className="flex gap-1" aria-hidden="true">
        {[1, 2, 3, 4].map((lvl) => (
          <span
            key={lvl}
            className={`h-1.5 flex-1 rounded-full transition-colors ${
              lvl <= result.score ? result.barColor : "bg-[var(--bg-muted)]"
            }`}
          />
        ))}
      </div>
      <div className="flex items-center justify-between text-[11px] font-semibold">
        <span className="text-[var(--text-muted)]">Strength: {result.label}</span>
        <span className={result.isValid ? "text-emerald-600 dark:text-emerald-400" : "text-[var(--text-muted)]"}>
          {result.isValid ? "Ready" : "Keep going"}
        </span>
      </div>
      <ul className="grid grid-cols-1 gap-1 sm:grid-cols-2">
        {result.rules.map((rule) => (
          <li
            key={rule.id}
            className={`flex items-center gap-1.5 text-[11px] ${
              rule.passed
                ? "text-emerald-700 dark:text-emerald-300"
                : "text-[var(--text-muted)]"
            }`}
          >
            {rule.passed ? (
              <Check className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            ) : (
              <Circle className="h-3 w-3 shrink-0 opacity-60" aria-hidden="true" />
            )}
            <span>{rule.label}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
