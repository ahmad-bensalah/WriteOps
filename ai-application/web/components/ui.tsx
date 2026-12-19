// Small building blocks used by every screen. One look everywhere.

import { Loader2 } from "lucide-react";
import type { ButtonHTMLAttributes, InputHTMLAttributes } from "react";

const cx = (...c: (string | false | undefined)[]) => c.filter(Boolean).join(" ");

// --- Button -------------------------------------------------------------------------------
type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  loading?: boolean;
};

const VARIANTS = {
  primary: "bg-brand text-white hover:bg-brand-hover",
  secondary: "bg-surface text-ink border border-line hover:bg-subtle",
  ghost: "text-ink-2 hover:bg-subtle hover:text-ink",
  danger: "bg-surface text-danger border border-line hover:bg-danger-soft",
};

export function Button({ variant = "primary", loading, className, children, disabled, ...rest }: ButtonProps) {
  return (
    <button
      {...rest}
      disabled={disabled || loading}
      className={cx(
        "inline-flex h-9 items-center justify-center gap-2 rounded-[var(--radius-ui)] px-3.5 text-sm font-medium",
        "transition-colors disabled:cursor-not-allowed disabled:opacity-60",
        VARIANTS[variant],
        className,
      )}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

// --- Text field with its label ------------------------------------------------------------
export const inputClass = cx(
  "h-11 w-full rounded-[var(--radius-ui)] border border-line-strong/70 bg-surface px-3.5 text-[15px] text-ink",
  "shadow-[0_1px_0_rgba(28,27,25,0.04)] transition-[border-color,box-shadow]",
  "placeholder:text-ink-3 hover:border-line-strong",
  "focus:border-brand focus:shadow-[0_0_0_3px_var(--color-brand-soft)] focus:outline-none",
);

export function Field({ label, id, ...rest }: InputHTMLAttributes<HTMLInputElement> & { label: string; id: string }) {
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-sm font-medium text-ink">
        {label}
      </label>
      <input id={id} {...rest} className={inputClass} />
    </div>
  );
}

// --- Badge (role, status) ---------------------------------------------------------------
export function Badge({ children, tone = "neutral" }: { children: React.ReactNode; tone?: "neutral" | "brand" }) {
  const tones = { neutral: "bg-subtle text-ink-2", brand: "bg-brand-soft text-brand" };
  return (
    <span className={cx("inline-flex items-center rounded px-1.5 py-0.5 text-xs font-medium", tones[tone])}>
      {children}
    </span>
  );
}

// --- Avatar: the user's initials ------------------------------------------------------------
export function Avatar({ text, size = "sm" }: { text: string; size?: "sm" | "lg" }) {
  return (
    <span
      aria-hidden
      className={cx(
        "inline-grid shrink-0 place-items-center rounded-full bg-brand-soft font-medium text-brand",
        size === "sm" ? "h-8 w-8 text-xs" : "h-14 w-14 text-lg",
      )}
    >
      {text}
    </span>
  );
}

// --- Logo: a word mark, no picture ------------------------------------------------------------
export function Logo({ light = false }: { light?: boolean }) {
  return (
    <span className={cx("inline-flex items-baseline gap-0.5 font-serif text-xl font-semibold tracking-tight",
                        light ? "text-white" : "text-ink")}>
      WriteOps<span className={light ? "text-[#f0806f]" : "text-danger"}>.</span>
    </span>
  );
}

// --- Error message box ----------------------------------------------------------------------
export function Alert({ children }: { children: React.ReactNode }) {
  return (
    <div role="alert" className="rounded-[var(--radius-ui)] border border-danger/20 bg-danger-soft px-3 py-2 text-sm text-danger">
      {children}
    </div>
  );
}
