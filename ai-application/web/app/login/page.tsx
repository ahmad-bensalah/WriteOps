"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useRef, useState } from "react";

import { AuthLayout } from "@/components/auth-panel";
import { PasswordField } from "@/components/password-field";
import { Alert, Button, Field } from "@/components/ui";
import { ApiError, login } from "@/lib/api";

// Demo accounts (made by `make seed-users`). Shown only in development.
// Their password is DEMO_USER_PASSWORD in the API's .env (never written in the web code).
const DEMO = [
  { email: "sara@writeops.dev", name: "Sara Ben Ali", role: "Journalist" },
  { email: "karim@writeops.dev", name: "Karim Haddad", role: "Editor" },
  { email: "admin@writeops.dev", name: "Admin", role: "Admin" },
  { email: "lina@writeops.dev", name: "Lina Trabelsi", role: "Prompt reviewer" },
];

export default function LoginPage() {
  return (
    <AuthLayout
      headline={<>Welcome back<br />to the desk.</>}
      text="Your drafts, sources and fact-checks are where you left them."
      topLink={<><span className="hidden sm:inline">New to WriteOps? </span>
        <Link href="/signup" className="font-medium text-brand hover:underline">Create an account</Link></>}
    >
      <Suspense>
        <LoginForm />
      </Suspense>
    </AuthLayout>
  );
}

function LoginForm() {
  const next = useSafeNext();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const passwordRef = useRef<HTMLInputElement>(null);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      await login(email.trim(), password);
      window.location.assign(next); // full load: the app starts fresh for this user
    } catch (err) {
      setError(err instanceof ApiError && err.status === 401
        ? "Wrong email or password."
        : "Cannot reach the server. Is the API running?");
      setBusy(false);
    }
  }

  function pickDemo(demoEmail: string) {
    setEmail(demoEmail);
    passwordRef.current?.focus();
  }

  return (
    <>
      <h1 className="font-serif text-[34px] font-semibold leading-tight tracking-[-0.01em]">Sign in</h1>
      <p className="mt-2 text-[15px] text-ink-2">Use the email and password of your WriteOps account.</p>

      <form onSubmit={onSubmit} className="mt-9 space-y-5" noValidate>
        {error && <Alert>{error}</Alert>}
        <Field id="email" label="Email" type="email" autoComplete="username" required autoFocus
               value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@newsroom.com" />
        <PasswordField id="password" label="Password" autoComplete="current-password" required ref={passwordRef}
                       value={password} onChange={(e) => setPassword(e.target.value)} />
        <Button type="submit" className="h-11 w-full text-[15px]" loading={busy} disabled={!email || !password}>
          Sign in {!busy && <ArrowRight className="h-4 w-4" aria-hidden />}
        </Button>
      </form>

      {process.env.NODE_ENV !== "production" && (
        <div className="mt-12">
          <div className="flex items-center gap-3 text-xs text-ink-3">
            <span className="h-px flex-1 bg-line" aria-hidden />
            Demo accounts · development only
            <span className="h-px flex-1 bg-line" aria-hidden />
          </div>
          <ul className="mt-4 grid grid-cols-2 gap-2">
            {DEMO.map((d) => (
              <li key={d.email}>
                <button type="button" onClick={() => pickDemo(d.email)}
                        className={`w-full rounded-[var(--radius-ui)] border px-3 py-2.5 text-left transition-colors hover:border-line-strong hover:bg-surface ${
                          email === d.email ? "border-brand bg-surface" : "border-line"}`}>
                  <span className="block text-sm font-medium text-ink">{d.name}</span>
                  <span className="block text-xs text-ink-3">{d.role}</span>
                </button>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-center text-xs text-ink-3">
            Pick one, then type the demo password (<code className="font-mono">DEMO_USER_PASSWORD</code> in the API&apos;s .env).
          </p>
        </div>
      )}
    </>
  );
}

/** Where to go after login. Only our own pages (never another website: "open redirect"). */
function useSafeNext(): string {
  const next = useSearchParams().get("next") ?? "";
  return next.startsWith("/") && !next.startsWith("//") && next !== "/login" ? next : "/dashboard";
}
