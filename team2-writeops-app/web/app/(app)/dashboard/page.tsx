"use client";

// Step 11.2: the dashboard = the article list (handbook §16.1 "Dashboard: my articles").
//   journalist        -> their own articles      (the API filters, not the browser)
//   editor / admin    -> all articles, review queue first
//   prompt_reviewer   -> no access to articles   (API answers 403)
// While an article is being written (QUEUED / GENERATING) the list refreshes every 4 s.

import { ArrowRight, ChevronRight, FileText, Plus, Search } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { PageHeader } from "@/components/app-shell";
import { Alert } from "@/components/ui";
import { ApiError, listArticles, type ArticleSummary } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { canWrite } from "@/lib/roles";
import { STATUS, ago, type Group } from "@/lib/status";

type Tab = "all" | Group;
const REFRESH_MS = 4000;

export default function DashboardPage() {
  const { user } = useAuth();
  const reviewer = user.role === "editor" || user.role === "admin";
  const writer = canWrite(user.role);   // prompt_reviewer: no article access
  const [items, setItems] = useState<ArticleSummary[] | null>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<Tab>("all");
  const [query, setQuery] = useState("");
  const [now, setNow] = useState(() => Date.now());

  // Load the list once; while something is being written ("live"), load it again every 4 s.
  const live = items?.some((a) => STATUS[a.status]?.live) ?? false;
  useEffect(() => {
    if (!writer) return;
    let stopped = false;
    const load = () => listArticles().then(
      (page) => { if (!stopped) { setItems(page.items); setError(""); setNow(Date.now()); } },
      (err) => {
        if (stopped) return;
        setError(err instanceof ApiError && err.status === 403
          ? "Your role has no access to articles."
          : "Cannot load articles. Is the API running?");
        setItems((old) => old ?? []);
      });
    void load();
    const id = live ? window.setInterval(() => { if (!document.hidden) void load(); }, REFRESH_MS) : undefined;
    return () => { stopped = true; window.clearInterval(id); };
  }, [live, writer]);

  const counts = useMemo(() => {
    const c: Record<Tab, number> = { all: 0, progress: 0, draft: 0, review: 0, done: 0, failed: 0 };
    for (const a of items ?? []) { c.all++; c[STATUS[a.status]?.group ?? "draft"]++; }
    return c;
  }, [items]);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (items ?? []).filter((a) =>
      (tab === "all" || STATUS[a.status]?.group === tab) &&
      (!q || a.title.toLowerCase().includes(q) || (a.section ?? "").toLowerCase().includes(q)));
  }, [items, tab, query]);

  const firstName = user.full_name.split(" ")[0];

  if (!writer) {
    return (
      <div className="mx-auto max-w-[1180px]">
        <PageHeader kicker={today()} title={`${greeting()}, ${firstName}`} />
        <div className="max-w-xl rounded-xl border border-line bg-surface p-8">
          <h2 className="font-serif text-2xl font-semibold">Articles are not part of your role.</h2>
          <p className="mt-3 text-sm leading-relaxed text-ink-2">
            Prompt reviewers work on the AI prompts (Team 3 tools), not on articles. Your profile shows what
            your role can do.
          </p>
          <Link href="/profile" className="mt-6 inline-flex items-center gap-1.5 text-sm font-medium text-brand hover:underline">
            Open your profile <ArrowRight className="h-4 w-4" aria-hidden />
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-[1180px]">
      <PageHeader
        kicker={today()}
        title={`${greeting()}, ${firstName}`}
        description={reviewer ? "Every article in the newsroom, with the review queue first."
                              : "Your press releases and drafts, newest first."}
        actions={writer && (
          <Link href="/articles/new"
                className="inline-flex h-10 items-center gap-2 rounded-[var(--radius-ui)] bg-brand px-4 text-sm font-medium text-white hover:bg-brand-hover">
            <Plus className="h-4 w-4" aria-hidden /> New article
          </Link>
        )}
      />

      {error && <div className="mb-6"><Alert>{error}</Alert></div>}

      {/* the 4 numbers: click one to filter the list */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {(reviewer
          ? [["review", "Waiting for review", "Approve or send back"], ["progress", "Being written", "Research, draft, fact-check"],
             ["draft", "With journalists", "Drafts and changes"], ["done", "Approved & published", "Done"]]
          : [["draft", "Needs your action", "Drafts and requested changes"], ["progress", "Being written", "Research, draft, fact-check"],
             ["review", "With the editor", "Waiting for approval"], ["done", "Approved & published", "Done"]]
        ).map(([key, label, hint], i) => (
          <StatCard key={key} label={label} hint={hint} value={items ? counts[key as Tab] : null}
                    primary={i === 0} active={tab === key} pulse={key === "progress" && live}
                    onClick={() => setTab(tab === key ? "all" : key as Tab)} />
        ))}
      </div>

      {/* tabs + search */}
      <div className="mt-10 flex flex-col gap-4 border-b border-line xl:flex-row xl:items-end xl:justify-between">
        <nav aria-label="Filter articles" className="-mb-px flex gap-1 overflow-x-auto [scrollbar-width:none]">
          {([["all", "All"], ["progress", "In progress"], ["draft", "Drafts"], ["review", "In review"],
             ["done", "Done"], ["failed", "Failed"]] as [Tab, string][]).map(([key, label]) => (
            <button key={key} type="button" onClick={() => setTab(key)} aria-pressed={tab === key}
                    className={`flex shrink-0 items-center gap-2 border-b-2 px-3 pb-3 pt-1 text-sm transition-colors ${
                      tab === key ? "border-ink font-medium text-ink" : "border-transparent text-ink-2 hover:text-ink"}`}>
              {label}
              <span className={`rounded-full px-1.5 py-px font-mono text-[11px] ${tab === key ? "bg-ink text-white" : "bg-subtle text-ink-3"}`}>
                {counts[key]}
              </span>
            </button>
          ))}
        </nav>
        <label className="relative mb-3 block xl:w-72">
          <span className="sr-only">Search articles</span>
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-3" aria-hidden />
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search by title or section"
                 className="h-9 w-full rounded-[var(--radius-ui)] border border-line bg-surface pl-9 pr-3 text-sm placeholder:text-ink-3 hover:border-line-strong focus:border-brand focus:outline-none" />
        </label>
      </div>

      {/* the list */}
      <div className="mt-4">
        {items === null ? <Skeleton />
          : items.length === 0 ? (error ? null : <FirstArticle writer={writer} />)
          : shown.length === 0 ? (
            <p className="rounded-xl border border-line bg-surface px-6 py-14 text-center text-sm text-ink-2">
              No articles match this filter.
            </p>
          ) : (
            <ArticleTable items={shown} now={now} live={live} />
          )}
      </div>
    </div>
  );
}

// --- pieces ----------------------------------------------------------------------------------
function StatCard({ label, hint, value, primary, active, pulse, onClick }: {
  label: string; hint: string; value: number | null; primary: boolean; active: boolean; pulse: boolean; onClick: () => void;
}) {
  return (
    <button type="button" onClick={onClick} aria-pressed={active}
            className={`group rounded-xl border p-5 text-left transition-colors ${
              active ? "border-ink bg-surface" : primary ? "border-brand/30 bg-surface hover:border-brand/60" : "border-line bg-surface hover:border-line-strong"}`}>
      <p className="flex items-center gap-2 text-sm font-medium text-ink-2">
        {pulse && <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-brand" aria-hidden />}
        {label}
      </p>
      <p className={`mt-3 font-serif text-4xl font-semibold tracking-tight ${primary && value ? "text-brand" : "text-ink"}`}>
        {value ?? <span className="inline-block h-9 w-10 animate-pulse rounded bg-subtle align-middle" />}
      </p>
      <p className="mt-1 text-xs text-ink-3">{hint}</p>
    </button>
  );
}

function ArticleTable({ items, now, live }: { items: ArticleSummary[]; now: number; live: boolean }) {
  return (
    <div className="overflow-hidden rounded-xl border border-line bg-surface">
      <div className="hidden gap-4 border-b border-line bg-subtle/60 px-5 py-2.5 text-xs font-medium text-ink-3 md:grid md:grid-cols-[minmax(0,1fr)_170px_24px] xl:grid-cols-[minmax(0,1fr)_170px_120px_120px_24px]">
        <span>Article</span><span>Status</span><span className="hidden xl:block">Created</span><span className="hidden xl:block">Updated</span><span />
      </div>
      <ul className="divide-y divide-line">
        {items.map((a) => {
          const s = STATUS[a.status];
          return (
            <li key={a.article_id}>
              <Link href={`/articles/${a.article_id}`}
                    className="group grid grid-cols-[minmax(0,1fr)_24px] items-center gap-x-4 gap-y-2 px-5 py-4 transition-colors hover:bg-page md:grid-cols-[minmax(0,1fr)_170px_24px] xl:grid-cols-[minmax(0,1fr)_170px_120px_120px_24px]">
                <div className="min-w-0">
                  <p className="truncate font-serif text-[17px] font-semibold text-ink group-hover:text-brand">{a.title}</p>
                  <p className="mt-0.5 flex items-center gap-2 text-xs text-ink-3">
                    {a.section && <span className="capitalize">{a.section}</span>}
                    {a.section && <span aria-hidden>·</span>}
                    <span className="uppercase">{a.language}</span>
                    <span aria-hidden>·</span>
                    <span className="font-mono">{a.article_id.slice(-8)}</span>
                  </p>
                </div>
                <ChevronRight className="h-4 w-4 text-ink-3 transition-transform group-hover:translate-x-0.5 md:order-last" aria-hidden />
                <span className="col-span-2 md:col-span-1">
                  <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${s?.tone ?? "bg-subtle text-ink-2"}`}>
                    <span className={`h-1.5 w-1.5 rounded-full ${s?.dot ?? "bg-ink-3"} ${s?.live ? "animate-pulse" : ""}`} aria-hidden />
                    {s?.label ?? a.status}
                  </span>
                </span>
                <span className="hidden text-sm text-ink-2 xl:block">{ago(a.created_at, now)}</span>
                <span className="hidden text-sm text-ink-2 xl:block">{ago(a.updated_at, now)}</span>
              </Link>
            </li>
          );
        })}
      </ul>
      <p className="flex items-center justify-between border-t border-line bg-subtle/40 px-5 py-2.5 text-xs text-ink-3">
        <span>{items.length} article{items.length === 1 ? "" : "s"}</span>
        {live && (
          <span className="inline-flex items-center gap-1.5">
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-brand" aria-hidden /> Updating automatically
          </span>
        )}
      </p>
    </div>
  );
}

function FirstArticle({ writer }: { writer: boolean }) {
  return (
    <div className="grid gap-10 rounded-xl border border-line bg-surface p-8 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] md:p-12">
      <div>
        <FileText className="h-6 w-6 text-brand" aria-hidden />
        <h2 className="mt-4 font-serif text-3xl font-semibold leading-tight">Your desk is ready.</h2>
        <p className="mt-3 text-ink-2">
          {writer ? "Paste a press release and WriteOps researches your archive, writes a sourced draft and checks every claim."
                  : "When journalists submit press releases, their articles appear here."}
        </p>
        {writer && (
          <Link href="/articles/new"
                className="mt-7 inline-flex h-10 items-center gap-2 rounded-[var(--radius-ui)] bg-brand px-4 text-sm font-medium text-white hover:bg-brand-hover">
            Submit your first press release <ArrowRight className="h-4 w-4" aria-hidden />
          </Link>
        )}
      </div>
      <ol className="space-y-4 self-center">
        {["Paste the press release", "Watch the draft being written", "Check the facts, edit, send to review"].map((t, i) => (
          <li key={t} className="flex items-center gap-4 text-sm">
            <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full border border-line-strong font-mono text-xs text-ink-2">{i + 1}</span>
            {t}
          </li>
        ))}
      </ol>
    </div>
  );
}

function Skeleton() {
  return (
    <div className="overflow-hidden rounded-xl border border-line bg-surface" aria-label="Loading articles">
      {[0, 1, 2, 3].map((i) => (
        <div key={i} className="flex items-center gap-6 border-b border-line px-5 py-5 last:border-b-0">
          <div className="flex-1 space-y-2">
            <span className="block h-4 w-2/3 animate-pulse rounded bg-subtle" />
            <span className="block h-3 w-1/4 animate-pulse rounded bg-subtle" />
          </div>
          <span className="h-6 w-24 animate-pulse rounded-full bg-subtle" />
        </div>
      ))}
    </div>
  );
}

function greeting(): string {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

function today(): string {
  return new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
}

