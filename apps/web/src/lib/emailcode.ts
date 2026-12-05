// The one-time code in the sign-in email (Supabase Auth's email OTP, `{{ .Token }}` in the Magic Link template).
// Its length is a project setting (Authentication > Email, "Email OTP Length"; GOTRUE_MAILER_OTP_LENGTH), 6 to 10
// digits, and some projects are provisioned with 8 rather than 6. So the field takes any length in that range, and what iOS autofill, a paste or the owner adds around
// the digits ("123 456", "1234-5678") is dropped before the check. Pure, so the field and the tests share it.

export const EMAIL_CODE_MIN = 6;
export const EMAIL_CODE_MAX = 10;

/** The code as Supabase wants it: spaces (incl. no-break and thin ones) and any kind of dash removed. */
export const cleanEmailCode = (s: string): string => s.replace(/[\s   \-‐-―−]/g, "");

/** 6 to 10 digits once cleaned, and nothing else. */
export const isEmailCode = (s: string): boolean =>
  new RegExp(`^\\d{${EMAIL_CODE_MIN},${EMAIL_CODE_MAX}}$`).test(cleanEmailCode(s));
