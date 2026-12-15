"use client";

// The hero picture of the home page: the workspace PLAYING one article, in a loop.
//   1. research   "Searching your archive…"
//   2. write      the draft appears word by word (like the real SSE stream, step 10)
//   3. check      each claim gets its verdict, one by one (fact_check, step 8)
//   4. ready      "Ready for review": the editor can approve
// One clock (`tick`, every 70 ms) drives everything. The server renders the FINAL
// state, so the picture is complete without JavaScript and for "reduced motion" users.

import { Check, CircleHelp, FileText, Inbox, Loader2, Send, UserRound } from "lucide-react";
import { useEffect, useState } from "react";

import { Logo } from "@/components/ui";

type Mark = "ok" | "warn" | undefined;
type Word = { w: string; m: Mark; sup?: number };

// The draft, as segments: [text, mark?, footnote?]
const PARAS: [string, Mark?, number?][][] = [
  [["Tunisia and Italy signed a"], ["EUR 200 million financing agreement", "ok"],
   ["on Wednesday for ELMED, the undersea cable that will connect the two countries' grids."]],
  [["The"], ["220 km link", "ok"], ["is expected to be"], ["operational by 2028", "warn"],
   [", the ministry said.", undefined, 1]],
  [["Officials said the link would let Tunisia export solar power to Europe at peak hours.", undefined, 2]],
];

// split every segment into words (a word keeps the mark of its segment)
const WORDS: Word[][] = PARAS.map((segs) =>
  segs.flatMap(([text, m, sup]) => {
    const parts = text.split(" ");
    return parts.map((w, i) => ({ w, m, sup: i === parts.length - 1 ? sup : undefined }));
  }),
);
const TOTAL = WORDS.reduce((n, p) => n + p.length, 0);
const STARTS = WORDS.map((_, i) => WORDS.slice(0, i).reduce((n, p) => n + p.length, 0));

const CLAIMS: [string, boolean][] = [
  ["EUR 200 million agreement", true],
  ["Cable length of 220 km", true],
  ["Operational by 2028", false],
];

// the timeline, in ticks of 70 ms
const TICK_MS = 70;
const WRITE = 20;                         // research lasts 20 ticks (1.4 s)
const CHECK = WRITE + TOTAL + 6;          // then the words, then a short pause
const PER_CLAIM = 11;                     // 0.8 s per claim
const READY = CHECK + CLAIMS.length * PER_CLAIM;
const LOOP = READY + 60;                  // "ready" stays 4 s, then start again

export function LiveScreen() {
  const [tick, setTick] = useState(READY); // server + first paint: the finished article

  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const id = window.setInterval(() => {
      if (document.hidden) return;
      setTick((t) => (t + 1) % LOOP);
    }, TICK_MS);
    return () => window.clearInterval(id);
  }, []);

  const shown = Math.max(0, Math.min(TOTAL, tick - WRITE));          // words on screen
  const checked = Math.max(0, Math.min(CLAIMS.length, Math.floor((tick - CHECK) / PER_CLAIM)));   // claims already done
  const phase = tick < WRITE ? "research" : tick < CHECK ? "write" : tick < READY ? "check" : "ready";

  return (
    <div className="overflow-hidden rounded-xl border border-line-strong bg-surface shadow-[0_40px_80px_-40px_rgba(28,27,25,0.45)]">
      <div className="flex items-center gap-2 border-b border-line bg-subtle px-4 py-2.5" aria-hidden>
        <span className="h-2.5 w-2.5 rounded-full bg-line-strong" />
        <span className="h-2.5 w-2.5 rounded-full bg-line-strong" />
        <span className="h-2.5 w-2.5 rounded-full bg-line-strong" />
        <span className="mx-auto rounded bg-surface px-16 py-0.5 font-mono text-[11px] text-ink-3">app.writeops.com</span>
      </div>

      <div className="grid md:grid-cols-[190px_minmax(0,1fr)]">
        <Sidebar />

        <div className="min-w-0">
          {/* top bar: where the article is */}
          <div className="flex flex-wrap items-center gap-3 border-b border-line px-5 py-3">
            <span className="text-xs text-ink-3">Articles /</span>
            <span className="truncate text-xs font-medium text-ink">ELMED power interconnector</span>
            <Status phase={phase} />
            <div className="ml-auto flex gap-2">
              <span className="rounded-md border border-line px-2.5 py-1 text-[11px] font-medium text-ink-2">Request changes</span>
              <span className={`rounded-md px-2.5 py-1 text-[11px] font-medium text-white transition-colors duration-500 ${
                phase === "ready" ? "bg-brand" : "bg-brand/35"}`}>Approve</span>
            </div>
          </div>

          <Stages phase={phase} />

          <div className="grid lg:grid-cols-[minmax(0,1fr)_250px]">
            {/* the article, written word by word */}
            <article className="px-6 py-6 md:px-8">
              <p className="text-[11px] font-medium uppercase tracking-wider text-ink-3">Energy · 412 words · Draft 2</p>
              <h3 className="mt-2 font-serif text-xl font-semibold leading-tight text-ink md:text-2xl">
                Tunisia and Italy sign financing deal for the ELMED power link
              </h3>
              {/* same cell: an invisible full draft keeps the height fixed (no page jump) */}
              <div className="grid [&>*]:col-start-1 [&>*]:row-start-1">
              <div className="invisible" aria-hidden><Draft shown={TOTAL} writing={false} /></div>
              {phase === "research" ? (
                <div className="mt-5 space-y-2.5" aria-hidden>
                  <p className="flex items-center gap-2 text-xs text-ink-3">
                    <Loader2 className="h-3.5 w-3.5 animate-spin" /> Searching your archive…
                  </p>
                  {[92, 78, 85, 60].map((w) => (
                    <span key={w} className="block h-2.5 animate-pulse rounded bg-subtle" style={{ width: `${w}%` }} />
                  ))}
                </div>
              ) : (
                <Draft shown={shown} writing={phase === "write"} />
              )}
              </div>
            </article>

            {/* fact-check panel */}
            <aside className="border-t border-line bg-page/50 p-4 lg:border-l lg:border-t-0">
              <div className="flex gap-3 border-b border-line pb-2 text-[11px]">
                <span className="font-semibold text-ink">Fact-check</span>
                <span className="text-ink-3">Sources</span>
                <span className="text-ink-3">History</span>
              </div>
              <ul className="mt-3 space-y-2">
                {CLAIMS.map(([text, ok], i) => (
                  <ClaimRow key={text} text={text} ok={ok}
                            state={phase === "ready" || i < checked && phase === "check" ? "done"
                                 : phase === "check" && i === checked ? "checking" : "waiting"} />
                ))}
              </ul>
              <p className="mt-3 text-[11px] text-ink-3">
                {phase === "ready" ? "2 supported · 1 to verify" : phase === "check" ? "Checking claims…" : "Waiting for the draft"}
              </p>
            </aside>
          </div>
        </div>
      </div>
    </div>
  );
}

/** Join neighbour words with the same mark, so one claim is ONE highlight (not one per word). */
function groups(words: Word[]): { text: string; m: Mark; sup?: number }[] {
  const out: { text: string; m: Mark; sup?: number }[] = [];
  for (const t of words) {
    const prev = out.at(-1);
    if (prev && prev.m === t.m && !prev.sup && !/^[,.]/.test(t.w)) {
      prev.text += " " + t.w;
      prev.sup = t.sup;
    } else {
      out.push({ text: t.w, m: t.m, sup: t.sup });
    }
  }
  return out;
}

function Draft({ shown, writing }: { shown: number; writing: boolean }) {
  return (
    <div className="mt-4 space-y-3 font-serif text-[14px] leading-relaxed text-ink-2">
      {WORDS.map((para, pi) => {
        const start = STARTS[pi];                         // index of this paragraph's first word
        const visible = para.slice(0, Math.max(0, shown - start));
        if (!visible.length) return null;
        const last = writing && shown <= start + para.length;   // the caret sits in this paragraph
        return (
          <p key={pi} className={pi === 2 ? "hidden sm:block" : ""}>
            {groups(visible).map((g, i) => (
              <span key={i}>
                {i > 0 && !/^[,.]/.test(g.text) ? " " : ""}
                {g.m ? (
                  <mark className={`rounded-sm px-0.5 text-ink ${g.m === "ok" ? "bg-success-soft" : "bg-warning-soft"}`}>{g.text}</mark>
                ) : g.text}
                {g.sup && <sup className="ml-0.5 font-sans text-[10px] text-brand">{g.sup}</sup>}
              </span>
            ))}
            {last && <span className="ml-0.5 inline-block h-[1.05em] w-[2px] translate-y-[2px] animate-pulse bg-brand" aria-hidden />}
          </p>
        );
      })}
    </div>
  );
}

function Status({ phase }: { phase: string }) {
  const map: Record<string, [string, string]> = {
    research: ["Researching", "bg-subtle text-ink-2"],
    write: ["Writing", "bg-brand-soft text-brand"],
    check: ["Fact-checking", "bg-warning-soft text-warning"],
    ready: ["Ready for review", "bg-success-soft text-success"],
  };
  const [label, tone] = map[phase];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] font-medium ${tone}`}>
      {phase !== "ready" && <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" aria-hidden />}
      {label}
    </span>
  );
}

function Stages({ phase }: { phase: string }) {
  const order = ["research", "write", "check", "ready"];
  const now = order.indexOf(phase);
  const names = ["Research", "Draft", "Fact-check", "Review"];
  return (
    <ol className="flex gap-1 border-b border-line px-5 py-2.5" aria-hidden>
      {names.map((n, i) => (
        <li key={n} className="flex flex-1 flex-col gap-1.5">
          <span className={`h-1 rounded-full transition-colors duration-500 ${
            i < now || phase === "ready" ? "bg-success" : i === now ? "bg-brand" : "bg-line"}`} />
          <span className={`text-[10px] ${i <= now ? "text-ink-2" : "text-ink-3"}`}>{n}</span>
        </li>
      ))}
    </ol>
  );
}

function ClaimRow({ text, ok, state }: { text: string; ok: boolean; state: "waiting" | "checking" | "done" }) {
  return (
    <li className={`rounded-md border bg-surface p-2 transition-opacity duration-300 ${
      state === "waiting" ? "border-line opacity-50" : "border-line"}`}>
      <p className="text-[11px] leading-snug text-ink-2">{text}</p>
      {state === "done" ? (
        <span className={`mt-1 inline-flex items-center gap-1 text-[10px] font-medium ${ok ? "text-success" : "text-warning"}`}>
          {ok ? <Check className="h-3 w-3" aria-hidden /> : <CircleHelp className="h-3 w-3" aria-hidden />}
          {ok ? "Supported" : "Unverified"}
        </span>
      ) : (
        <span className="mt-1 inline-flex items-center gap-1 text-[10px] text-ink-3">
          {state === "checking" && <Loader2 className="h-3 w-3 animate-spin" aria-hidden />}
          {state === "checking" ? "Checking…" : "Waiting"}
        </span>
      )}
    </li>
  );
}

function Sidebar() {
  const items: [typeof FileText, string, string, boolean][] = [
    [FileText, "Articles", "12", true],
    [Inbox, "Review queue", "3", false],
    [Send, "Published", "48", false],
    [UserRound, "Profile", "", false],
  ];
  return (
    <aside className="hidden flex-col border-r border-line bg-page/70 p-3 md:flex">
      <div className="px-2 pb-5 pt-1 [&>span]:text-base"><Logo /></div>
      {items.map(([I, label, count, active]) => (
        <div key={label}
             className={`flex items-center gap-2 rounded-md px-2 py-1.5 text-xs ${active ? "bg-surface font-medium text-ink shadow-[0_0_0_1px_var(--color-line)]" : "text-ink-2"}`}>
          <I className="h-3.5 w-3.5" aria-hidden /> {label}
          {count && <span className="ml-auto font-mono text-[10px] text-ink-3">{count}</span>}
        </div>
      ))}
      <div className="mt-auto flex items-center gap-2 border-t border-line px-2 pt-3">
        <span className="grid h-6 w-6 place-items-center rounded-full bg-brand-soft text-[10px] font-medium text-brand">SB</span>
        <span className="text-[11px] leading-tight text-ink-2">Sara Ben Ali<br /><span className="text-ink-3">Journalist</span></span>
      </div>
    </aside>
  );
}
