"use client";

// Step 11.3 (1/2): New article = paste a press release (handbook §16.1 "New article").
// POST /api/v1/press-releases answers 202 at once; we go to the article page and watch it being written.

import { ArrowLeft, ArrowRight } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Alert, Button, Field } from "@/components/ui";
import { ApiError, submitPressRelease, type PressReleaseInput } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { canWrite } from "@/lib/roles";

const LANGUAGES: [PressReleaseInput["language"], string][] = [["en", "English"], ["fr", "French"], ["ar", "Arabic"]];
const LENGTHS: [number, string, string][] = [[300, "Brief", "~300 words"], [600, "Standard", "~600 words"], [900, "Feature", "~900 words"]];
const MIN_BODY = 200;   // same rule as the API

export default function NewArticlePage() {
  const { user } = useAuth();
  const router = useRouter();
  const [title, setTitle] = useState("");
  const [section, setSection] = useState("");
  const [language, setLanguage] = useState<PressReleaseInput["language"]>("en");
  const [length, setLength] = useState(600);
  const [body, setBody] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [idemKey] = useState(() => crypto.randomUUID());   // one key per form = no double article

  const words = body.trim() ? body.trim().split(/\s+/).length : 0;
  const ready = title.trim().length >= 5 && body.trim().length >= MIN_BODY;

  if (!canWrite(user.role)) {
    return <p className="text-sm text-ink-2">Your role cannot submit press releases.</p>;
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (!ready) {
      setError(`Add a title (5 characters or more) and paste the press release (${MIN_BODY} characters or more).`);
      return;
    }
    setBusy(true);
    try {
      const res = await submitPressRelease(
        { title: title.trim(), body: body.trim(), language, target_length_words: length, section: section.trim() || undefined },
        idemKey);
      router.push(`/articles/${res.article_id}`);
    } catch (err) {
      setError(err instanceof ApiError && err.status === 422
        ? "Some fields are not valid. Check the title and the press release."
        : err instanceof ApiError ? err.detail || err.title : "Cannot reach the server. Is the API running?");
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-[1180px]">
      <Link href="/dashboard" className="inline-flex items-center gap-1.5 text-sm text-ink-2 hover:text-ink">
        <ArrowLeft className="h-4 w-4" aria-hidden /> Articles
      </Link>
      <header className="mb-8 mt-4">
        <p className="mb-1.5 text-xs font-medium uppercase tracking-wider text-ink-3">New article</p>
        <h1 className="font-serif text-[32px] font-semibold leading-tight tracking-[-0.01em]">Start from a press release</h1>
        <p className="mt-1.5 text-sm text-ink-2">Paste it as you received it. WriteOps keeps the facts and adds context from your archive.</p>
      </header>

      <form onSubmit={onSubmit} noValidate className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="space-y-6 rounded-xl border border-line bg-surface p-6 md:p-8">
          {error && <Alert>{error}</Alert>}
          <Field id="title" label="Working title" required autoFocus value={title} onChange={(e) => setTitle(e.target.value)}
                 placeholder="Tunisia and Italy sign financing deal for ELMED" />

          <div className="grid gap-6 md:grid-cols-2">
            <Field id="section" label="Section (optional)" value={section} onChange={(e) => setSection(e.target.value)}
                   placeholder="Energy, Economy, Politics…" />
            <fieldset>
              <legend className="mb-1.5 block text-sm font-medium text-ink">Language</legend>
              <Segmented value={language} onChange={(v) => setLanguage(v as PressReleaseInput["language"])}
                         options={LANGUAGES.map(([v, l]) => [v, l])} />
            </fieldset>
          </div>

          <fieldset>
            <legend className="mb-1.5 block text-sm font-medium text-ink">Length</legend>
            <Segmented value={String(length)} onChange={(v) => setLength(Number(v))}
                       options={LENGTHS.map(([v, l, hint]) => [String(v), l, hint])} />
          </fieldset>

          <div className="space-y-1.5">
            <label htmlFor="body" className="block text-sm font-medium text-ink">Press release</label>
            <textarea id="body" value={body} onChange={(e) => setBody(e.target.value)} rows={16}
                      placeholder="Paste the full text of the press release here…"
                      className="w-full resize-y rounded-[var(--radius-ui)] border border-line-strong/70 bg-surface px-3.5 py-3 text-[15px] leading-relaxed text-ink placeholder:text-ink-3 hover:border-line-strong focus:border-brand focus:shadow-[0_0_0_3px_var(--color-brand-soft)] focus:outline-none" />
            <p className="flex justify-between text-xs text-ink-3">
              <span>{body.trim().length < MIN_BODY ? `At least ${MIN_BODY} characters (${body.trim().length} now)` : "Ready"}</span>
              <span className="font-mono">{words} words</span>
            </p>
          </div>

          <div className="flex items-center justify-end gap-3 border-t border-line pt-6">
            <Link href="/dashboard" className="rounded-[var(--radius-ui)] px-4 py-2 text-sm font-medium text-ink-2 hover:bg-subtle hover:text-ink">Cancel</Link>
            <Button type="submit" className="h-10 px-5" loading={busy} disabled={!ready}>
              Generate draft {!busy && <ArrowRight className="h-4 w-4" aria-hidden />}
            </Button>
          </div>
        </div>

        <aside className="h-fit rounded-xl border border-line bg-subtle/50 p-6 lg:sticky lg:top-8">
          <p className="text-sm font-semibold">What happens next</p>
          <ol className="mt-5 space-y-5">
            {[["Facts", "The key facts are pulled out of the release."],
              ["Research", "Your archive is searched for recent context."],
              ["Draft", "The article is written live on your screen."],
              ["Fact-check", "Every claim is checked against the sources."]].map(([t, d], i) => (
              <li key={t} className="flex gap-3">
                <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full border border-line-strong bg-surface font-mono text-[11px] text-ink-2">{i + 1}</span>
                <span>
                  <span className="block text-sm font-medium">{t}</span>
                  <span className="block text-xs leading-relaxed text-ink-2">{d}</span>
                </span>
              </li>
            ))}
          </ol>
          <p className="mt-6 border-t border-line pt-4 text-xs leading-relaxed text-ink-3">
            It usually takes about a minute. You can leave the page: the work continues.
          </p>
        </aside>
      </form>
    </div>
  );
}

function Segmented({ value, onChange, options }: {
  value: string; onChange: (v: string) => void; options: (string[])[];
}) {
  return (
    <div className="grid auto-cols-fr grid-flow-col gap-1 rounded-[var(--radius-ui)] border border-line bg-subtle p-1">
      {options.map(([v, label, hint]) => (
        <button key={v} type="button" onClick={() => onChange(v)} aria-pressed={value === v}
                className={`rounded-[5px] px-3 py-2 text-sm transition-colors ${
                  value === v ? "bg-surface font-medium text-ink shadow-[0_1px_2px_rgba(28,27,25,0.12)]" : "text-ink-2 hover:text-ink"}`}>
          {label}
          {hint && <span className="block text-[11px] font-normal text-ink-3">{hint}</span>}
        </button>
      ))}
    </div>
  );
}
