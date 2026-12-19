"use client";

// Step 11.3 (2/2): one article (handbook §16.1 "Generation view" + read view).
//   QUEUED / GENERATING  -> live view: the 5 steps of the agent + the draft word by word (SSE)
//   other statuses       -> the article, its fact-check and the press release it came from
//   FAILED               -> the reason + "Try again" (POST /retry)
// The article is also re-read every 5 s while it is live: if the stream is lost, the page still updates.
//
// Step 11.4: the editor (handbook §16.1 "Editor: draft, fact-check panel, related news, diff view").
//   Edit      -> change the text, Save = PATCH /draft with If-Match (a NEW "edited" version)
//   Changes   -> word diff: the AI draft vs the current text
//   Rewrite   -> POST /regenerate with instructions: the AI writes again, the page goes live
//   side tab  -> "Related news" from the archive (GET /retrieval/search)
// Only the article's owner (or an admin) can edit or rewrite, and only before approval (API rules).
//
// Step 11.5: review + feedback (handbook §16.1 "Review: approve / request changes / rate", §16.2).
//   Review card   -> editor/admin: Approve or Request changes (+ comment), then Publish
//                    everyone: the editor's last comment (review_note)
//   Feedback card -> rating 1-5 + correction tags + comment (POST /feedback, for Team 3 / Team 4)
//   History link  -> /articles/{id}/history: every version + diff between any two

import { AlertTriangle, ArrowLeft, Check, CircleHelp, ExternalLink, History, Loader2, MessageSquare, Pencil, RotateCcw, Send, Sparkles, Star, XCircle } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { DiffText } from "@/components/diff-text";
import { Alert, Button, inputClass } from "@/components/ui";
import {
  ApiError, CORRECTION_TAGS, getArticle, getSuggestedTags, getVersions, giveFeedback, publishArticle, regenerateArticle,
  retryArticle, reviewArticle, saveDraft, searchNews,
  type Article, type CorrectionTag, type FactCheck, type NewsHit,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { STATUS, ago } from "@/lib/status";
import { useArticleStream, type NodeState } from "@/lib/useArticleStream";

// statuses where the API accepts an edit or a rewrite (services/articles.py TRANSITIONS)
const EDITABLE = new Set(["DRAFT_READY", "IN_REVIEW", "CHANGES_REQUESTED"]);
// feedback is accepted once there is a draft to judge (services/articles.py FEEDBACK_STATUSES)
const FEEDBACK_STATUSES = new Set(["DRAFT_READY", "IN_REVIEW", "CHANGES_REQUESTED", "APPROVED", "PUBLISHED"]);
const REVIEWERS = new Set(["editor", "admin"]);

const errorText = (err: unknown) =>
  err instanceof ApiError ? err.detail || err.title : "Cannot reach the server.";

const STEPS: [string, string, string][] = [
  ["extract", "Facts", "Reading the press release"],
  ["research", "Research", "Searching your archive"],
  ["write", "Draft", "Writing the article"],
  ["fact_check", "Fact-check", "Checking every claim"],
  ["editorial", "Editorial check", "Tone, structure, length"],
];
const POLL_MS = 5000;

export default function ArticlePage() {
  const { id } = useParams<{ id: string }>();
  const [article, setArticle] = useState<Article | null>(null);
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0);          // +1 = read the article again

  const live = article ? !!STATUS[article.status]?.live : false;
  const stream = useArticleStream(id, live);

  useEffect(() => {
    let stopped = false;
    const load = () => getArticle(id).then(
      (a) => { if (!stopped) { setArticle(a); setError(""); } },
      (err) => {
        if (stopped) return;
        setError(err instanceof ApiError && err.status === 404 ? "This article does not exist, or you cannot open it."
               : "Cannot load the article. Is the API running?");
      });
    void load();
    const timer = live ? window.setInterval(() => { if (!document.hidden) void load(); }, POLL_MS) : undefined;
    return () => { stopped = true; window.clearInterval(timer); };
  }, [id, live, version, stream.end]);   // stream.end: the stream said "done" -> read the final article

  if (error && !article) {
    return (
      <div className="mx-auto max-w-[1180px]">
        <BackLink />
        <div className="mt-6 max-w-xl"><Alert>{error}</Alert></div>
      </div>
    );
  }
  if (!article) return <PageSkeleton />;

  const s = STATUS[article.status];
  return (
    <div className="mx-auto max-w-[1180px]">
      <BackLink />
      <header className="mb-8 mt-4 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 max-w-3xl">
          <p className="mb-2 flex flex-wrap items-center gap-2 text-xs font-medium uppercase tracking-wider text-ink-3">
            {article.section && <><span>{article.section}</span><span aria-hidden>·</span></>}
            <span>{article.language}</span><span aria-hidden>·</span>
            <span className="normal-case tracking-normal">created {ago(article.created_at)}</span>
          </p>
          <h1 className="font-serif text-[32px] font-semibold leading-tight tracking-[-0.01em]">{article.title}</h1>
        </div>
        <div className="flex items-center gap-2">
          <Link href={`/articles/${encodeURIComponent(article.article_id)}/history`}
                className="inline-flex h-9 items-center gap-1.5 rounded-[var(--radius-ui)] px-3 text-sm text-ink-2 hover:bg-subtle hover:text-ink">
            <History className="h-4 w-4" aria-hidden /> History
          </Link>
          <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm font-medium ${s?.tone}`}>
            <span className={`h-2 w-2 rounded-full ${s?.dot} ${s?.live ? "animate-pulse" : ""}`} aria-hidden />
            {s?.label ?? article.status}
          </span>
        </div>
      </header>

      {live ? <LiveView article={article} draft={stream.draft} nodes={stream.nodes} />
        : article.status === "FAILED" ? <FailedView article={article} onRetried={() => setVersion((v) => v + 1)} />
        : <ReadView article={article} onChange={setArticle} />}
    </div>
  );
}

// --- live: the 5 steps + the draft arriving --------------------------------------------------
function LiveView({ article, draft, nodes }: { article: Article; draft: string; nodes: Record<string, NodeState> }) {
  // a step is "done" if it said so, or if a LATER step already started (we may have joined late)
  const lastSeen = Math.max(-1, ...STEPS.map(([key], i) => (nodes[key] ? i : -1)));
  const state = (key: string, i: number): "done" | "now" | "next" =>
    nodes[key] === "done" || i < lastSeen ? "done" : nodes[key] === "started" ? "now" : "next";

  return (
    <div className="grid gap-6 lg:grid-cols-[280px_minmax(0,1fr)]">
      <aside className="h-fit rounded-xl border border-line bg-surface p-5">
        <p className="text-sm font-semibold">Progress</p>
        <ol className="mt-4 space-y-4">
          {STEPS.map(([key, label, hint], i) => {
            const st = state(key, i);
            return (
              <li key={key} className="flex gap-3">
                <StepDot state={st} />
                <span>
                  <span className={`block text-sm ${st === "next" ? "text-ink-3" : "font-medium text-ink"}`}>{label}</span>
                  <span className="block text-xs text-ink-3">{hint}</span>
                </span>
              </li>
            );
          })}
        </ol>
        <p className="mt-5 border-t border-line pt-4 text-xs leading-relaxed text-ink-3">
          {article.status === "QUEUED" ? "Waiting for the AI worker to start…" : "You can leave this page: the work continues."}
        </p>
      </aside>

      <article className="min-h-[420px] rounded-xl border border-line bg-surface px-6 py-8 md:px-12">
        <p className="text-[11px] font-medium uppercase tracking-wider text-ink-3">Live draft</p>
        {draft ? (
          <div className="mt-4 whitespace-pre-wrap font-serif text-[17px] leading-[1.75] text-ink">
            {draft}
            <span className="ml-0.5 inline-block h-[1.1em] w-[2px] translate-y-[3px] animate-pulse bg-brand" aria-hidden />
          </div>
        ) : (
          <div className="mt-6 space-y-3" aria-label="Waiting for the first words">
            <p className="flex items-center gap-2 text-sm text-ink-3">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> The draft appears here as soon as the writing starts.
            </p>
            {[96, 88, 92, 70, 84].map((w) => <span key={w} className="block h-3 animate-pulse rounded bg-subtle" style={{ width: `${w}%` }} />)}
          </div>
        )}
      </article>
    </div>
  );
}

function StepDot({ state }: { state: "done" | "now" | "next" }) {
  if (state === "done") return <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-success-soft text-success"><Check className="h-3.5 w-3.5" aria-hidden /></span>;
  if (state === "now") return <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-brand-soft text-brand"><Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /></span>;
  return <span className="h-6 w-6 shrink-0 rounded-full border border-dashed border-line-strong" aria-hidden />;
}

// --- finished: article + fact-check + source ---------------------------------------------------
const VERDICT: Record<FactCheck["verdict"], [string, string, typeof Check]> = {
  supported: ["Supported", "bg-success-soft text-success", Check],
  unsupported: ["No evidence", "bg-warning-soft text-warning", CircleHelp],
  unverified: ["Not checked", "bg-subtle text-ink-2", CircleHelp],
  contradicted: ["Contradicted", "bg-danger-soft text-danger", XCircle],
};

type Mode = "read" | "edit" | "changes";

function ReadView({ article, onChange }: { article: Article; onChange: (a: Article) => void }) {
  const { user } = useAuth();
  const [tab, setTab] = useState<"facts" | "news" | "source">("facts");
  const [mode, setMode] = useState<Mode>("read");
  const [rewriteOpen, setRewriteOpen] = useState(false);
  const v = article.latest_version;
  const checks = article.fact_checks;
  const count = (k: FactCheck["verdict"]) => checks.filter((c) => c.verdict === k).length;

  const isOwner = user.id === article.owner_id || user.role === "admin";
  const canEdit = isOwner && EDITABLE.has(article.status) && !!v;

  const MODES: [Mode, string][] = canEdit
    ? [["read", "Read"], ["edit", "Edit"], ["changes", "Changes"]]
    : [["read", "Read"], ["changes", "Changes"]];

  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
      <div className="min-w-0">
        {v && (
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <div className="inline-flex rounded-lg border border-line bg-surface p-0.5" role="group" aria-label="View">
              {MODES.map(([k, label]) => (
                <button key={k} type="button" onClick={() => setMode(k)} aria-pressed={mode === k}
                        className={`rounded-md px-3 py-1.5 text-sm transition-colors ${
                          mode === k ? "bg-subtle font-medium text-ink" : "text-ink-2 hover:text-ink"}`}>
                  {label}
                </button>
              ))}
            </div>
            {canEdit && mode !== "edit" && (
              <Button variant="secondary" onClick={() => setRewriteOpen((o) => !o)} aria-expanded={rewriteOpen}>
                <Sparkles className="h-4 w-4" aria-hidden /> Rewrite with AI
              </Button>
            )}
          </div>
        )}

        {rewriteOpen && canEdit && mode !== "edit" && (
          <RewritePanel article={article} onDone={onChange} onClose={() => setRewriteOpen(false)} />
        )}

        <article className="rounded-xl border border-line bg-surface px-6 py-8 md:px-12 md:py-10">
          {!v ? (
            <p className="text-sm text-ink-2">No draft yet.</p>
          ) : mode === "edit" && canEdit ? (
            <EditDraft article={article} onSaved={(a) => { onChange(a); setMode("read"); }} onCancel={() => setMode("read")} />
          ) : mode === "changes" ? (
            <Changes article={article} />
          ) : (
            <>
              <p className="text-[11px] font-medium uppercase tracking-wider text-ink-3">
                {v.kind} version · {v.word_count} words · {ago(v.created_at)}
              </p>
              <Body text={v.body} />
            </>
          )}
        </article>
      </div>

      <div className="space-y-4 self-start">
      <ReviewCard article={article} onChange={onChange} />
      {FEEDBACK_STATUSES.has(article.status) && v && <FeedbackCard article={article} />}
      <aside className="overflow-hidden rounded-xl border border-line bg-surface">
        <div className="flex border-b border-line">
          {([["facts", `Fact-check (${checks.length})`], ["news", "Related news"], ["source", "Press release"]] as const).map(([k, label]) => (
            <button key={k} type="button" onClick={() => setTab(k)} aria-pressed={tab === k}
                    className={`flex-1 border-b-2 px-2 py-3 text-[13px] transition-colors ${
                      tab === k ? "border-ink font-medium text-ink" : "border-transparent text-ink-2 hover:text-ink"}`}>
              {label}
            </button>
          ))}
        </div>

        {tab === "facts" ? (
          <div className="p-5">
            {checks.length === 0 ? <p className="text-sm text-ink-2">No claims were checked for this draft.</p> : (
              <>
                <div className="grid grid-cols-3 gap-2 text-center">
                  {([["supported", "Supported", "text-success"], ["unsupported", "No evidence", "text-warning"], ["contradicted", "Contradicted", "text-danger"]] as const).map(([k, l, c]) => (
                    <div key={k} className="rounded-lg bg-subtle/70 px-2 py-3">
                      <p className={`font-serif text-2xl font-semibold ${count(k) ? c : "text-ink-3"}`}>{count(k)}</p>
                      <p className="mt-0.5 text-[11px] text-ink-3">{l}</p>
                    </div>
                  ))}
                </div>
                <ul className="-mr-2 mt-5 max-h-[calc(100dvh-300px)] space-y-3 overflow-y-auto pr-2">
                  {checks.map((c, i) => {
                    const [label, tone, Icon] = VERDICT[c.verdict] ?? VERDICT.unverified;
                    return (
                      <li key={i} className="rounded-lg border border-line p-3">
                        <p className="text-sm leading-snug text-ink">{c.claim}</p>
                        <p className="mt-2 flex flex-wrap items-center gap-2">
                          <span className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium ${tone}`}>
                            <Icon className="h-3 w-3" aria-hidden /> {label}
                          </span>
                          {c.evidence_chunk_ids.map((e) => (
                            <span key={e} className="font-mono text-[11px] text-ink-3">{e === "source" ? "press release" : `archive ${e.slice(0, 8)}`}</span>
                          ))}
                        </p>
                      </li>
                    );
                  })}
                </ul>
              </>
            )}
          </div>
        ) : tab === "news" ? (
          <RelatedNews article={article} />
        ) : (
          <div className="max-h-[560px] overflow-y-auto p-5">
            <p className="whitespace-pre-wrap text-sm leading-relaxed text-ink-2">{article.source_text}</p>
          </div>
        )}
      </aside>
      </div>
    </div>
  );
}

// --- 11.4 editor ----------------------------------------------------------------------------

/** Edit the text. Save = a NEW "edited" version; the AI draft is kept (versions are never overwritten). */
function EditDraft({ article, onSaved, onCancel }: { article: Article; onSaved: (a: Article) => void; onCancel: () => void }) {
  const original = article.latest_version?.body ?? "";
  const [text, setText] = useState(original);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [stale, setStale] = useState(false);   // 412: someone changed the article since we read it
  const words = text.trim() ? text.trim().split(/\s+/).length : 0;
  const changed = text.trim() !== original.trim();

  async function save() {
    setBusy(true);
    setError("");
    try {
      onSaved(await saveDraft(article.article_id, text, article.lock_version));
    } catch (err) {
      if (err instanceof ApiError && err.status === 412) {
        setStale(true);
        setError("This article changed since you opened it. Copy your text, reload the page, then edit again.");
      } else {
        setError(errorText(err));
      }
    }
    setBusy(false);
  }

  return (
    <div>
      <p className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-wider text-ink-3">
        <Pencil className="h-3 w-3" aria-hidden /> Editing · {words} words · target {article.target_length_words}
      </p>
      <label htmlFor="draft" className="sr-only">Article text</label>
      <textarea id="draft" value={text} onChange={(e) => setText(e.target.value)} spellCheck
                className={`${inputClass} mt-4 min-h-[520px] resize-y py-3 font-serif text-[17px] leading-[1.75]`} />
      <p className="mt-2 text-xs text-ink-3">Leave an empty line between paragraphs. The first short line is the headline.</p>
      {error && <div className="mt-4"><Alert>{error}</Alert></div>}
      <div className="mt-5 flex flex-wrap gap-2">
        {stale ? (
          <Button onClick={() => window.location.reload()}><RotateCcw className="h-4 w-4" aria-hidden /> Reload</Button>
        ) : (
          <Button onClick={save} loading={busy} disabled={!changed || !text.trim()}>Save changes</Button>
        )}
        <Button variant="ghost" onClick={onCancel} disabled={busy}>Cancel</Button>
      </div>
    </div>
  );
}

/** Ask the AI for a new draft. 202 -> the article goes back to QUEUED and the page shows the live view. */
function RewritePanel({ article, onDone, onClose }: { article: Article; onDone: (a: Article) => void; onClose: () => void }) {
  const [instructions, setInstructions] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function rewrite() {
    setBusy(true);
    setError("");
    try {
      onDone(await regenerateArticle(article.article_id, instructions));
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <div className="mb-4 rounded-xl border border-line bg-surface p-5">
      <label htmlFor="instructions" className="text-sm font-semibold">What should the AI change?</label>
      <p className="mt-1 text-xs text-ink-3">
        The AI writes a new draft from the same facts and research. Your saved versions are kept.
      </p>
      <textarea id="instructions" value={instructions} onChange={(e) => setInstructions(e.target.value)}
                maxLength={2000} rows={3} placeholder="e.g. Shorter, and put the date of the signing in the first paragraph."
                className={`${inputClass} mt-3 h-auto resize-y py-2`} />
      {error && <div className="mt-3"><Alert>{error}</Alert></div>}
      <div className="mt-3 flex gap-2">
        <Button onClick={rewrite} loading={busy}>{!busy && <Sparkles className="h-4 w-4" aria-hidden />} Rewrite</Button>
        <Button variant="ghost" onClick={onClose} disabled={busy}>Cancel</Button>
      </div>
    </div>
  );
}

/** Diff view: the last AI draft vs the current text (what the journalist changed). */
function Changes({ article }: { article: Article }) {
  const [ai, setAi] = useState<string | null>(null);
  const [error, setError] = useState("");
  const current = article.latest_version;

  useEffect(() => {
    getVersions(article.article_id).then(
      (list) => setAi([...list].reverse().find((x) => x.kind === "generated")?.body ?? ""),
      (err) => setError(errorText(err)));
  }, [article.article_id, current?.version_id]);

  if (error) return <Alert>{error}</Alert>;
  if (ai === null || !current) return <p className="flex items-center gap-2 text-sm text-ink-3"><Loader2 className="h-4 w-4 animate-spin" aria-hidden /> Loading versions…</p>;

  return <DiffText before={ai} after={current.body} label={`AI draft → ${current.kind} version`} />;
}

/** News from the archive about the same subject (the agent's own RAG search, Step 9). */
function RelatedNews({ article }: { article: Article }) {
  const [hits, setHits] = useState<NewsHit[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    searchNews(article.title, article.language).then(
      (r) => setHits(r.results),
      (err) => setError(err instanceof ApiError && err.status === 503
        ? "The news archive is offline right now." : errorText(err)));
  }, [article.title, article.language]);

  if (error) return <div className="p-5"><p className="text-sm text-ink-2">{error}</p></div>;
  if (!hits) return <p className="flex items-center gap-2 p-5 text-sm text-ink-3"><Loader2 className="h-4 w-4 animate-spin" aria-hidden /> Searching the archive…</p>;
  if (hits.length === 0) return <p className="p-5 text-sm text-ink-2">No related news in the archive.</p>;

  return (
    <ul className="max-h-[560px] divide-y divide-line overflow-y-auto">
      {hits.map((h) => (
        <li key={h.chunk_id} className="p-4">
          <p className="text-sm font-medium leading-snug text-ink">
            {h.url ? (
              <a href={h.url} target="_blank" rel="noreferrer" className="hover:underline">
                {h.title ?? "Untitled"} <ExternalLink className="inline h-3 w-3 text-ink-3" aria-hidden />
              </a>
            ) : (h.title ?? "Untitled")}
          </p>
          <p className="mt-1 line-clamp-3 text-xs leading-relaxed text-ink-2">{h.text}</p>
          {h.published_at && <p className="mt-1.5 text-[11px] text-ink-3">{ago(h.published_at)}</p>}
        </li>
      ))}
    </ul>
  );
}

// --- 11.5 review + feedback ---------------------------------------------------------------------

/** The review step. What it shows depends on the status and on who you are (the API checks it again). */
function ReviewCard({ article, onChange }: { article: Article; onChange: (a: Article) => void }) {
  const { user } = useAuth();
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState<"" | "approve" | "request_changes" | "publish">("");
  const [error, setError] = useState("");
  const reviewer = REVIEWERS.has(user.role);
  const owner = user.id === article.owner_id;
  const note = article.review_note;

  async function run(action: "approve" | "request_changes" | "publish") {
    setBusy(action);
    setError("");
    try {
      onChange(action === "publish" ? await publishArticle(article.article_id)
                                    : await reviewArticle(article.article_id, action, comment));
      setComment("");
    } catch (err) {
      setError(errorText(err));
    }
    setBusy("");
  }

  const noteBox = note ? (
    <p className="mt-3 flex gap-2 rounded-lg bg-subtle/70 p-3 text-sm leading-relaxed text-ink">
      <MessageSquare className="mt-0.5 h-4 w-4 shrink-0 text-ink-3" aria-hidden /> <span>{note}</span>
    </p>
  ) : null;

  let body: React.ReactNode = null;
  if (article.status === "IN_REVIEW" && reviewer) {
    body = (
      <>
        <p className="text-sm font-semibold">Your review</p>
        <label htmlFor="review-comment" className="mt-1 block text-xs text-ink-3">
          Comment for the journalist (needed to request changes)
        </label>
        <textarea id="review-comment" value={comment} onChange={(e) => setComment(e.target.value)} rows={3} maxLength={5000}
                  placeholder="e.g. Add the amount of the deal in the first paragraph."
                  className={`${inputClass} mt-2 h-auto resize-y py-2 text-sm`} />
        <div className="mt-3 flex flex-wrap gap-2">
          <Button onClick={() => run("approve")} loading={busy === "approve"} disabled={!!busy}>
            {busy !== "approve" && <Check className="h-4 w-4" aria-hidden />} Approve
          </Button>
          <Button variant="secondary" onClick={() => run("request_changes")} loading={busy === "request_changes"}
                  disabled={!!busy || !comment.trim()}>
            Request changes
          </Button>
        </div>
      </>
    );
  } else if (article.status === "IN_REVIEW") {
    body = <><p className="text-sm font-semibold">In review</p><p className="mt-1 text-sm text-ink-2">An editor will approve it or ask for changes.</p></>;
  } else if (article.status === "DRAFT_READY" && reviewer && !owner) {
    body = <><p className="text-sm font-semibold">Not in review yet</p><p className="mt-1 text-sm text-ink-2">The journalist has not opened this draft. You can review it once it is in review.</p></>;
  } else if (article.status === "CHANGES_REQUESTED") {
    body = (
      <>
        <p className="text-sm font-semibold text-warning">Changes requested</p>
        {noteBox}
        <p className="mt-3 text-xs text-ink-3">
          {owner ? "Edit the text (or rewrite it with AI) and save: it goes back to review." : "Waiting for the journalist to update the text."}
        </p>
      </>
    );
  } else if (article.status === "APPROVED") {
    body = (
      <>
        <p className="flex items-center gap-1.5 text-sm font-semibold text-success"><Check className="h-4 w-4" aria-hidden /> Approved</p>
        {noteBox}
        {reviewer ? (
          <Button className="mt-3" onClick={() => run("publish")} loading={busy === "publish"}>
            {busy !== "publish" && <Send className="h-4 w-4" aria-hidden />} Publish
          </Button>
        ) : <p className="mt-2 text-sm text-ink-2">Ready to be published by an editor.</p>}
      </>
    );
  } else if (article.status === "PUBLISHED") {
    body = <><p className="flex items-center gap-1.5 text-sm font-semibold text-success"><Send className="h-4 w-4" aria-hidden /> Published {ago(article.updated_at)}</p>{noteBox}</>;
  }

  if (!body) return null;
  return (
    <section className="rounded-xl border border-line bg-surface p-5" aria-label="Review">
      {body}
      {error && <div className="mt-3"><Alert>{error}</Alert></div>}
    </section>
  );
}

const TAG_LABEL: Record<CorrectionTag, string> = {
  factual_error: "Factual error", missing_info: "Missing info", style: "Style", grammar: "Grammar",
  structure: "Structure", tone: "Tone", other: "Other",
};

/** Structured feedback on the AI draft (handbook §16.2): Team 3 uses it to improve the prompts. */
function FeedbackCard({ article }: { article: Article }) {
  const [rating, setRating] = useState(0);
  const [tags, setTags] = useState<CorrectionTag[]>([]);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sent, setSent] = useState<number | null>(null);
  const [suggested, setSuggested] = useState<CorrectionTag[]>([]);

  // Step 12: Team 4's classifier pre-selects tags; the journalist confirms or changes them (§16.2)
  const textId = article.latest_version?.version_id;
  useEffect(() => {
    let alive = true;
    getSuggestedTags(article.article_id).then((r) => {
      if (!alive) return;
      const known = r.tags.map((t) => t.label).filter((l): l is CorrectionTag => (CORRECTION_TAGS as readonly string[]).includes(l));
      setSuggested(known);
      setTags((cur) => (cur.length ? cur : known));
    }, () => undefined);   // classifier down: no suggestion, the form still works
    return () => { alive = false; };
  }, [article.article_id, textId]);

  const toggle = (t: CorrectionTag) => setTags((cur) => cur.includes(t) ? cur.filter((x) => x !== t) : [...cur, t]);

  async function send() {
    setBusy(true);
    setError("");
    try {
      const fb = await giveFeedback(article.article_id, rating, tags, comment);
      setSent(fb.rating);
      setRating(0); setTags([]); setComment("");
    } catch (err) {
      setError(errorText(err));
    }
    setBusy(false);
  }

  if (sent !== null) {
    return (
      <section className="rounded-xl border border-line bg-surface p-5" aria-label="Feedback">
        <p className="flex items-center gap-1.5 text-sm font-semibold text-success"><Check className="h-4 w-4" aria-hidden /> Feedback sent ({sent}/5)</p>
        <p className="mt-1 text-sm text-ink-2">Thank you. It helps improve the AI prompts.</p>
        <button type="button" onClick={() => setSent(null)} className="mt-2 text-sm text-brand hover:underline">Send another</button>
      </section>
    );
  }

  return (
    <section className="rounded-xl border border-line bg-surface p-5" aria-label="Feedback">
      <p className="text-sm font-semibold">Rate the AI draft</p>
      <div className="mt-2 flex gap-1" role="radiogroup" aria-label="Rating from 1 to 5">
        {[1, 2, 3, 4, 5].map((n) => (
          <button key={n} type="button" role="radio" aria-checked={rating === n} aria-label={`${n} out of 5`}
                  onClick={() => setRating(n)} className="grid h-9 w-9 place-items-center rounded-md hover:bg-subtle">
            <Star className={`h-5 w-5 ${n <= rating ? "fill-warning text-warning" : "text-line-strong"}`} aria-hidden />
          </button>
        ))}
      </div>
      <p className="mt-3 text-xs text-ink-3">
        What needed fixing?{suggested.length > 0 && " Tags with a sparkle were suggested from your edits: keep or change them."}
      </p>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {CORRECTION_TAGS.map((t) => (
          <button key={t} type="button" onClick={() => toggle(t)} aria-pressed={tags.includes(t)}
                  className={`rounded-full border px-2.5 py-1 text-xs transition-colors ${
                    tags.includes(t) ? "border-brand bg-brand-soft font-medium text-brand" : "border-line text-ink-2 hover:bg-subtle"}`}>
            {TAG_LABEL[t]}{suggested.includes(t) && <Sparkles className="ml-1 inline h-3 w-3" aria-label="suggested" />}
          </button>
        ))}
      </div>
      <label htmlFor="fb-comment" className="sr-only">Comment</label>
      <textarea id="fb-comment" value={comment} onChange={(e) => setComment(e.target.value)} rows={2} maxLength={5000}
                placeholder="Optional comment" className={`${inputClass} mt-3 h-auto resize-y py-2 text-sm`} />
      {error && <div className="mt-3"><Alert>{error}</Alert></div>}
      <Button className="mt-3" onClick={send} loading={busy} disabled={rating === 0}>Send feedback</Button>
    </section>
  );
}

/** The draft text. If the first paragraph is a short line without a final period, it is the headline. */
function Body({ text }: { text: string }) {
  const paras = text.split(/\n\s*\n/).map((p) => p.trim().replace(/^#+\s*/, "")).filter(Boolean);
  const head = paras[0] && paras[0].length < 160 && !/[.!?]$/.test(paras[0]) ? paras[0] : null;
  return (
    <div className="mt-5">
      {head && <h2 className="font-serif text-[26px] font-semibold leading-snug text-ink">{head}</h2>}
      <div className="mt-5 space-y-5 font-serif text-[17px] leading-[1.75] text-ink">
        {(head ? paras.slice(1) : paras).map((p, i) => <p key={i}>{p}</p>)}
      </div>
    </div>
  );
}

function FailedView({ article, onRetried }: { article: Article; onRetried: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function retry() {
    setBusy(true);
    setError("");
    try {
      await retryArticle(article.article_id);
      onRetried();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail || err.title : "Cannot reach the server.");
    }
    setBusy(false);
  }
  return (
    <div className="max-w-2xl rounded-xl border border-danger/20 bg-surface p-8">
      <AlertTriangle className="h-6 w-6 text-danger" aria-hidden />
      <h2 className="mt-4 font-serif text-2xl font-semibold">The draft could not be generated.</h2>
      <p className="mt-2 text-sm leading-relaxed text-ink-2">{article.error ?? "Something went wrong while writing this article."}</p>
      {error && <div className="mt-4"><Alert>{error}</Alert></div>}
      <Button className="mt-6 h-10 px-4" onClick={retry} loading={busy}>
        {!busy && <RotateCcw className="h-4 w-4" aria-hidden />} Try again
      </Button>
    </div>
  );
}

function BackLink() {
  return (
    <Link href="/dashboard" className="inline-flex items-center gap-1.5 text-sm text-ink-2 hover:text-ink">
      <ArrowLeft className="h-4 w-4" aria-hidden /> Articles
    </Link>
  );
}

function PageSkeleton() {
  return (
    <div className="mx-auto max-w-[1180px] space-y-4" aria-label="Loading article">
      <span className="block h-4 w-24 animate-pulse rounded bg-subtle" />
      <span className="block h-9 w-2/3 animate-pulse rounded bg-subtle" />
      <span className="block h-80 animate-pulse rounded-xl bg-subtle" />
    </div>
  );
}
