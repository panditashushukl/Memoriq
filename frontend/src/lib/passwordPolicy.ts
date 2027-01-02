/** Local client-side password strength checker (never sends passwords externally). */

export interface PasswordRuleResult {
  id: string;
  label: string;
  passed: boolean;
}

export interface PasswordStrengthResult {
  score: 0 | 1 | 2 | 3 | 4;
  label: string;
  barColor: string;
  rules: PasswordRuleResult[];
  isValid: boolean;
}

const COMMON_PASSWORDS = new Set([
  "password123!",
  "password1234",
  "password1234!",
  "admin123456!",
  "welcome1234!",
  "qwerty12345!",
  "qwertyuiop1!",
  "letmein1234!",
  "iloveyou123!",
  "123456789012",
  "memoriq1234!",
  "memoriqdemo123!",
  "strongpass123!",
]);

export function evaluatePasswordStrength(
  password: string,
  context?: { name?: string; email?: string },
): PasswordStrengthResult {
  const lowered = password.toLowerCase();
  const emailLocal = context?.email?.split("@")[0]?.trim().toLowerCase() ?? "";
  const nameTokens = (context?.name ?? "")
    .toLowerCase()
    .split(/[\s._-]+/)
    .filter((t) => t.length >= 3);

  const containsPersonal =
    (emailLocal.length >= 3 && lowered.includes(emailLocal)) ||
    nameTokens.some((tok) => lowered.includes(tok));

  const isCommon = COMMON_PASSWORDS.has(lowered);

  const rules: PasswordRuleResult[] = [
    { id: "len", label: "At least 12 characters", passed: password.length >= 12 && password.length <= 128 },
    { id: "upper", label: "One uppercase letter", passed: /[A-Z]/.test(password) },
    { id: "lower", label: "One lowercase letter", passed: /[a-z]/.test(password) },
    { id: "digit", label: "One number", passed: /\d/.test(password) },
    { id: "symbol", label: "One symbol", passed: /[^A-Za-z0-9]/.test(password) },
    { id: "unique", label: "No name, email, or common phrase", passed: password.length > 0 && !containsPersonal && !isCommon },
  ];

  const passedCount = rules.filter((r) => r.passed).length;
  const isValid = rules.every((r) => r.passed);

  let score: 0 | 1 | 2 | 3 | 4 = 0;
  if (password.length > 0) {
    if (passedCount <= 2) score = 1;
    else if (passedCount <= 4) score = 2;
    else if (!isValid || password.length < 14) score = 3;
    else score = 4;
  }

  const labelMap: Record<number, string> = {
    0: "Too short",
    1: "Weak",
    2: "Fair",
    3: "Strong",
    4: "Very strong",
  };
  const colorMap: Record<number, string> = {
    0: "bg-[var(--bg-muted)]",
    1: "bg-rose-500",
    2: "bg-amber-500",
    3: "bg-sky-500",
    4: "bg-emerald-500",
  };

  return {
    score,
    label: labelMap[score],
    barColor: colorMap[score],
    rules,
    isValid,
  };
}
