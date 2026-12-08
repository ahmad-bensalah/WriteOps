"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { AuthLayout } from "@/components/auth-panel";
import { PasswordField } from "@/components/password-field";
import { Alert, Button, Field } from "@/components/ui";
import { ApiError, register } from "@/lib/api";

export default function SignupPage() {
  return (
    <AuthLayout
      headline={<>Set up your desk<br />in minutes.</>}
      text="Send a press release, get a sourced and fact-checked draft, and let your editor decide."
      topLink={<><span className="hidden sm:inline">Already have an account? </span>
        <Link href="/login" className="font-medium text-brand hover:underline">Sign in</Link></>}
    >
      <SignupForm />
    </AuthLayout>
  );
}

// Password strength: 0..4 points. Only "8 characters" is required (the API checks it too).
function strength(pw: string): number {
  if (pw.length < 8) return pw.length ? 1 : 0;
  return 1 + Number(pw.length >= 12) + Number(/\d/.test(pw)) + Number(/[^A-Za-z0-9]/.test(pw) || /[A-Z]/.test(pw));
}
const LEVELS = ["", "Too short", "Fair", "Good", "Strong"];
const BAR = ["", "bg-danger", "bg-warning", "bg-brand", "bg-success"];

function SignupForm() {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const score = strength(password);
  const ready = name.trim().length >= 2 && email.includes("@") && password.length >= 8;

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (!ready) {
      setError("Fill in your name, a valid email and a password of 8 characters or more.");
      return;
    }
    setBusy(true);
    try {
      await register(name.trim(), email.trim(), password);
      // full load (same reason as logout): the app starts fresh for the new user
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- on purpose
      window.location.assign("/dashboard");
    } catch (err) {
      setError(messageFor(err));
      setBusy(false);
    }
  }

  return (
    <>
      <h1 className="font-serif text-[34px] font-semibold leading-tight tracking-[-0.01em]">Create your account</h1>
      <p className="mt-2 text-[15px] text-ink-2">It takes less than a minute.</p>

      <form onSubmit={onSubmit} className="mt-9 space-y-5" noValidate>
        {error && <Alert>{error}</Alert>}
        <Field id="name" label="Full name" autoComplete="name" required autoFocus
               value={name} onChange={(e) => setName(e.target.value)} placeholder="Nour Ben Salah" />
        <Field id="email" label="Work email" type="email" autoComplete="email" required
               value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@newsroom.com" />
        <div>
          <PasswordField id="password" label="Password" autoComplete="new-password" required
                         value={password} onChange={(e) => setPassword(e.target.value)}
                         placeholder="At least 8 characters" />
          <div className="mt-2.5 flex items-center gap-3" aria-live="polite">
            <div className="grid flex-1 grid-cols-4 gap-1.5" aria-hidden>
              {[1, 2, 3, 4].map((i) => (
                <span key={i} className={`h-1 rounded-full transition-colors ${i <= score ? BAR[score] : "bg-line"}`} />
              ))}
            </div>
            <span className="w-16 text-right text-xs text-ink-3">{LEVELS[score]}</span>
          </div>
        </div>
        <Button type="submit" className="h-11 w-full text-[15px]" loading={busy}>
          Create account {!busy && <ArrowRight className="h-4 w-4" aria-hidden />}
        </Button>
      </form>

      <div className="mt-8 rounded-[var(--radius-ui)] border border-line bg-surface px-4 py-3.5 text-sm leading-relaxed text-ink-2">
        New accounts start as <span className="font-medium text-ink">Journalist</span>. Editor and admin
        access is given by your newsroom admin.
      </div>
    </>
  );
}

function messageFor(err: unknown): string {
  if (!(err instanceof ApiError)) return "Cannot reach the server. Is the API running?";
  if (err.status === 409) return "An account with this email already exists. Sign in instead.";
  if (err.status === 403) return "Sign-up is closed. Ask your newsroom admin for an account.";
  if (err.status === 422) return "Check your email address and use a password of 8 characters or more.";
  return err.detail || "Something went wrong. Please try again.";
}
