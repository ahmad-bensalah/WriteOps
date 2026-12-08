"use client";

// Step 11.5: article history (handbook §16.1 "Article history + versions").
// Every version is a row in article_versions (never overwritten): generated (AI), edited (human),
// published. Left: the timeline. Right: the chosen version, as text or as changes from the one before.

import { ArrowLeft, Bot, FileCheck2, Loader2, PenLine } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { DiffText } from "@/components/diff-text";
import { Alert } from "@/components/ui";
import { ApiError, getArticle, getVersions, type Article, type Version } from "@/lib/api";
import { ago } from "@/lib/status";

const KIND: Record<string, [string, typeof Bot, string]> = {
  generated: ["AI draft", Bot, "bg-brand-soft text-brand"],
  edited: ["Human edit", PenLine, "bg-warning-soft text-warning"],
  published: ["Published", FileCheck2, "bg-success-soft text-success"],
};

const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export default function HistoryPage() {
  const { id } = useParams<{ id: string }>();
  const [article, setArticle] = useState<Article | null>(null);
  const [versions, setVersions] = useState<Version[] | null>(null);
  const [error, setError] = useState("");
  const [picked, setPicked] = useState<number | null>(null);   // index in versions; null = the latest
  const [view, setView] = useState<"text" | "changes">("changes");

  useEffect(() => {
    Promise.all([getArticle(id), getVersions(id)]).then(
      ([a, v]) => { setArticle(a); setVersions(v); },
      (err) => setError(err instanceof ApiError && err.status === 404
        ? "This article does not exist, or you cannot open it." : "Cannot load the history. Is the API running?"));
  }, [id]);

  const back = (
    <Link href={`/articles/${encodeURIComponent(id)}`} className="inline-flex items-center gap-1.5 text-sm text-ink-2 hover:text-ink">
      <ArrowLeft className="h-4 w-4" aria-hidden /> Back to the article
    </Link>
  );
  if (error) return <div className="mx-auto max-w-[1180px]">{back}<div className="mt-6 max-w-xl"><Alert>{error}</Alert></div></div>;
  if (!article || !versions) {
    return <div className="mx-auto max-w-[1180px]">{back}<p className="mt-6 flex items-center gap-2 text-sm text-ink-3"><Loader2 className="h-4 w-4 animate-spin" aria-hidden /> Loading history…</p></div>;
  }

  const i = picked ?? versions.length - 1;
  const cur = versions[i];
  const prev = i > 0 ? versions[i - 1] : null;

  return (
    <div className="mx-auto max-w-[1180px]">
      {back}
      <header className="mb-8 mt-4">
        <p className="mb-2 text-xs font-medium uppercase tracking-wider text-ink-3">History · {versions.length} versions</p>
        <h1 className="font-serif text-[32px] font-semibold leading-tight tracking-[-0.01em]">{article.title}</h1>
      </header>

      {versions.length === 0 ? (
        <p className="text-sm text-ink-2">No version yet: the AI has not written a draft.</p>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[300px_minmax(0,1fr)]">
          <ol className="h-fit space-y-2" aria-label="Versions, oldest first">
            {versions.map((v, n) => {
              const [label, Icon, tone] = KIND[v.kind] ?? [v.kind, PenLine, "bg-subtle text-ink-2"];
              const on = n === i;
              return (
                <li key={v.version_id}>
                  <button type="button" onClick={() => setPicked(n)} aria-current={on ? "true" : undefined}
                          className={`flex w-full items-start gap-3 rounded-xl border p-3 text-left transition-colors ${
                            on ? "border-ink bg-surface" : "border-line bg-surface/60 hover:bg-surface"}`}>
                    <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-full ${tone}`}><Icon className="h-4 w-4" aria-hidden /></span>
                    <span className="min-w-0">
                      <span className="block text-sm font-medium text-ink">{n + 1}. {label}</span>
                      <span className="block text-xs text-ink-3">{v.word_count} words · {when(v.created_at)} · {ago(v.created_at)}</span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ol>

          <article className="rounded-xl border border-line bg-surface px-6 py-8 md:px-10">
            <div className="mb-5 inline-flex rounded-lg border border-line p-0.5" role="group" aria-label="View">
              {([["changes", "Changes from previous"], ["text", "Full text"]] as const).map(([k, label]) => (
                <button key={k} type="button" onClick={() => setView(k)} aria-pressed={view === k}
                        className={`rounded-md px-3 py-1.5 text-sm ${view === k ? "bg-subtle font-medium text-ink" : "text-ink-2 hover:text-ink"}`}>
                  {label}
                </button>
              ))}
            </div>
            {view === "changes" && prev ? (
              <DiffText before={prev.body} after={cur.body}
                        label={`version ${i} (${KIND[prev.kind]?.[0] ?? prev.kind}) → version ${i + 1} (${KIND[cur.kind]?.[0] ?? cur.kind})`} />
            ) : (
              <>
                {view === "changes" && <p className="mb-4 text-sm text-ink-2">This is the first version: nothing to compare with.</p>}
                <p className="text-[11px] font-medium uppercase tracking-wider text-ink-3">version {i + 1} · {cur.word_count} words</p>
                <div className="mt-4 whitespace-pre-wrap font-serif text-[17px] leading-[1.75] text-ink">{cur.body}</div>
              </>
            )}
          </article>
        </div>
      )}
    </div>
  );
}
