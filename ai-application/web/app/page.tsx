// The public home page: introduces WriteOps, in a professional product style.
// Static (no data, no login): Next.js builds it once and serves it instantly.
// The product pictures are in components/home-visuals.tsx.

import { ArrowRight, Check, Plus } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { LiveScreen } from "@/components/home-live";
import { BeforeAfter, ResearchPanel, ReviewPanel, VerifyPanel } from "@/components/home-visuals";
import { Logo } from "@/components/ui";

export const metadata: Metadata = {
  title: "WriteOps · Verified articles from press releases",
  description: "WriteOps turns press releases into sourced, fact-checked drafts your editors approve.",
};

const container = "mx-auto w-full max-w-[1200px] px-6";

export default function HomePage() {
  return (
    <div className="bg-page text-ink">
      <SiteHeader />
      <main>
        <Hero />
        <HowItWorks />
        <InOut />
        <Chapter id="product" n="01" kicker="Research"
                 title="Context from your own archive, not the open web."
                 text="WriteOps pulls the key facts out of the press release, rewrites them into precise searches and reads your newsroom's recent coverage. Results are ranked twice, by meaning and by exact names and numbers, and only the six most relevant passages reach the draft."
                 points={["Searches by meaning and by exact terms", "Only coverage from the last 30 days", "Every passage keeps its link"]}
                 visual={<ResearchPanel />} />
        <Chapter n="02" kicker="Verify" flip
                 title="Every claim checked before anyone reads it."
                 text="Each statement in the draft is compared with the press release and the archive. Supported claims are marked, contradictions are flagged, and when nothing can confirm a claim, WriteOps says so plainly."
                 points={["Supported, contradicted or unverified", "Evidence shown next to each claim", "A warning when the archive is unavailable"]}
                 visual={<VerifyPanel />} />
        <Chapter n="03" kicker="Review"
                 title="Editors stay in charge of what is published."
                 text="Journalists edit the draft or ask for a rewrite with instructions. Editors approve or send it back. The generated, edited and published versions are all kept, so you always know what changed and who changed it."
                 points={["Approval required before publishing", "Rewrite on request, with instructions", "Three versions kept for every article"]}
                 visual={<ReviewPanel />} />
        <Standards />
        <Faq />
        <FinalCta />
      </main>
      <SiteFooter />
    </div>
  );
}

// --- header -------------------------------------------------------------------------------
function SiteHeader() {
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-page/85 backdrop-blur-md">
      <div className={`${container} flex h-16 items-center gap-10`}>
        <Link href="/" aria-label="WriteOps home"><Logo /></Link>
        <nav aria-label="Sections" className="hidden gap-7 text-sm text-ink-2 md:flex">
          <a href="#product" className="hover:text-ink">Product</a>
          <a href="#how" className="hover:text-ink">How it works</a>
          <a href="#faq" className="hover:text-ink">FAQ</a>
        </nav>
        <div className="ml-auto flex items-center gap-1">
          <Link href="/login" className="whitespace-nowrap px-3 py-2 text-sm font-medium text-ink-2 hover:text-ink">Log in</Link>
          <Link href="/signup" className="hidden h-9 items-center whitespace-nowrap rounded-[var(--radius-ui)] bg-ink px-4 text-sm font-medium text-white hover:bg-ink-2 sm:inline-flex">
            Get started
          </Link>
        </div>
      </div>
    </header>
  );
}

// --- hero: split headline, then the product on an ink stage ------------------------------------------
function Hero() {
  return (
    <section>
      <div className={`${container} grid gap-10 pb-14 pt-16 md:pt-24 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] lg:items-end`}>
        <h1 className="font-serif text-[44px] font-semibold leading-[1.02] tracking-[-0.02em] md:text-[72px]">
          The newsroom desk that checks its own work.
        </h1>
        <div className="lg:pb-2">
          <p className="text-lg leading-relaxed text-ink-2">
            Turn press releases into sourced, fact-checked drafts in minutes. Your editors approve every word
            before it goes out.
          </p>
          <div className="mt-7 flex flex-wrap gap-3">
            <Link href="/signup" className="inline-flex h-11 items-center gap-2 rounded-[var(--radius-ui)] bg-brand px-5 text-sm font-medium text-white hover:bg-brand-hover">
              Get started <ArrowRight className="h-4 w-4" aria-hidden />
            </Link>
            <a href="#product" className="inline-flex h-11 items-center rounded-[var(--radius-ui)] border border-line-strong bg-surface px-5 text-sm font-medium hover:bg-subtle">
              Take the tour
            </a>
          </div>
        </div>
      </div>
      <div className="relative">
        <div className="absolute inset-x-0 bottom-0 top-24 bg-ink" aria-hidden />
        <div className={`${container} relative pb-16 md:pb-24`}>
          <LiveScreen />
        </div>
      </div>
    </section>
  );
}

// --- in / out: the press release and the article --------------------------------------------------
function InOut() {
  return (
    <section className="border-b border-line">
      <div className={`${container} py-20 md:py-28`}>
        <div className="max-w-2xl">
          <p className="text-sm font-medium text-brand">One example</p>
          <h2 className="mt-3 font-serif text-4xl font-semibold leading-[1.1] tracking-[-0.01em] md:text-5xl">
            What goes in. What comes out.
          </h2>
          <p className="mt-4 text-ink-2">
            Official language in, a clear article out. The facts are kept, the context is added from your own
            archive, and every sentence points to where it comes from.
          </p>
        </div>
        <div className="reveal mt-14"><BeforeAfter /></div>
      </div>
    </section>
  );
}

// --- how it works: the 4 steps of one article -----------------------------------------------
const STEPS = [
  ["Submit", "A journalist pastes the press release. WriteOps answers at once and works in the background."],
  ["Research", "The key facts become precise searches in your archive. The best passages are kept, with links."],
  ["Draft and check", "The draft is written word by word on screen, then every claim is checked against the sources."],
  ["Review", "The editor reads the draft and the fact-check, then approves it or sends it back with notes."],
];

function HowItWorks() {
  return (
    <section id="how" className="scroll-mt-16 border-b border-line bg-surface">
      <div className={`${container} py-20 md:py-28`}>
        <div className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:items-end">
          <h2 className="font-serif text-4xl font-semibold leading-[1.1] tracking-[-0.01em] md:text-5xl">
            From press release to approved article.
          </h2>
          <p className="max-w-xl text-ink-2 lg:justify-self-end">
            Four steps, the same for every article. The machine does the reading and the checking;
            people make the decisions.
          </p>
        </div>
        <ol className="mt-16 grid gap-10 sm:grid-cols-2 lg:grid-cols-4 lg:gap-8">
          {STEPS.map(([title, text], i) => (
            <li key={title} className="reveal border-t-2 border-ink pt-5">
              <p className="font-mono text-xs text-ink-3">Step {i + 1}</p>
              <p className="mt-2 text-lg font-semibold">{title}</p>
              <p className="mt-2 text-sm leading-relaxed text-ink-2">{text}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

// --- one chapter: text on one side, a product picture on the other -----------------------------
function Chapter({ id, n, kicker, title, text, points, visual, flip = false }: {
  id?: string; n: string; kicker: string; title: string; text: string; points: string[];
  visual: React.ReactNode; flip?: boolean;
}) {
  return (
    <section id={id} className="scroll-mt-16 border-b border-line">
      <div className={`${container} grid items-center gap-12 py-20 md:py-28 lg:grid-cols-2 lg:gap-20`}>
        <div className={flip ? "lg:order-2" : ""}>
          <p className="flex items-center gap-3 text-sm">
            <span className="font-mono text-ink-3">{n}</span>
            <span className="h-px w-8 bg-line-strong" aria-hidden />
            <span className="font-medium text-brand">{kicker}</span>
          </p>
          <h2 className="mt-5 font-serif text-4xl font-semibold leading-[1.1] tracking-[-0.01em] md:text-[44px]">{title}</h2>
          <p className="mt-5 text-base leading-relaxed text-ink-2">{text}</p>
          <ul className="mt-7 space-y-2.5">
            {points.map((p) => (
              <li key={p} className="flex items-start gap-2.5 text-sm text-ink">
                <Check className="mt-0.5 h-4 w-4 shrink-0 text-brand" aria-hidden /> {p}
              </li>
            ))}
          </ul>
        </div>
        <div className={`reveal ${flip ? "lg:order-1" : ""}`}>{visual}</div>
      </div>
    </section>
  );
}

// --- editorial standards: the rules the product follows (each one is enforced in the code) ------------
const RULES: [string, string][] = [
  ["No article goes out without an editor.",
   "Publishing needs an editor's approval. Journalists write and edit; only editors approve."],
  ["Every claim is checked.",
   "Each statement is compared with the press release and the archive. What cannot be confirmed is marked, never hidden."],
  ["Every source is shown.",
   "Background passages keep a link to the coverage they come from, so anyone can check them."],
  ["Nothing is overwritten.",
   "The generated, edited and published versions are all kept, with who changed what."],
  ["The desk does not stop.",
   "If one AI provider is busy, the next one answers. An interrupted draft resumes where it stopped."],
];

function Standards() {
  return (
    <section className="bg-ink text-white">
      <div className={`${container} grid gap-12 py-20 md:py-28 lg:grid-cols-[minmax(0,4fr)_minmax(0,8fr)] lg:gap-20`}>
        <div>
          <p className="text-sm font-medium text-white/50">Editorial standards</p>
          <h2 className="mt-3 font-serif text-4xl font-semibold leading-[1.1] tracking-[-0.01em] md:text-5xl">
            Five rules the desk never breaks.
          </h2>
          <p className="mt-5 max-w-sm text-white/60">
            They are not settings you can forget to turn on. They are how WriteOps works, for every article.
          </p>
        </div>
        <ol className="border-t border-white/15">
          {RULES.map(([rule, why], i) => (
            <li key={rule}
                className="grid gap-2 border-b border-white/15 py-6 md:grid-cols-[56px_minmax(0,5fr)_minmax(0,6fr)] md:gap-6">
              <span className="font-mono text-sm text-white/40">{String(i + 1).padStart(2, "0")}</span>
              <p className="font-serif text-xl font-semibold leading-snug">{rule}</p>
              <p className="text-sm leading-relaxed text-white/60">{why}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

// --- FAQ (native <details>: works without JavaScript) ---------------------------------------------------
const FAQ = [
  ["Does the AI publish on its own?",
   "No. A draft can only be published after an editor approves it. Journalists cannot approve articles."],
  ["Where does the background information come from?",
   "From your own newsroom archive, searched for each article. Every passage used in a draft keeps a link to its source."],
  ["What happens when a fact cannot be checked?",
   "The claim is marked unverified and the editor sees a warning. WriteOps never presents an unchecked claim as confirmed."],
  ["Which AI models do you use?",
   "Several providers sit behind one interface. If one is busy or down, the next one answers, so your desk is never blocked."],
  ["Can we keep our own style?",
   "Yes. Your editorial guidelines are part of the research, and an editorial check reviews tone, structure and length before review."],
];

function Faq() {
  return (
    <section id="faq" className="scroll-mt-16 border-b border-line bg-surface">
      <div className={`${container} grid gap-12 py-20 md:py-28 lg:grid-cols-[minmax(0,4fr)_minmax(0,8fr)]`}>
        <h2 className="font-serif text-4xl font-semibold tracking-[-0.01em]">Questions, answered.</h2>
        <div className="divide-y divide-line border-y border-line">
          {FAQ.map(([q, a]) => (
            <details key={q} className="group py-5">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-6 text-base font-medium [&::-webkit-details-marker]:hidden">
                {q}
                <Plus className="h-4 w-4 shrink-0 text-ink-3 transition-transform group-open:rotate-45" aria-hidden />
              </summary>
              <p className="mt-3 max-w-2xl text-sm leading-relaxed text-ink-2">{a}</p>
            </details>
          ))}
        </div>
      </div>
    </section>
  );
}

// --- final call to action --------------------------------------------------------------------------
function FinalCta() {
  return (
    <section>
      <div className={`${container} py-24 text-center md:py-32`}>
        <h2 className="mx-auto max-w-3xl font-serif text-4xl font-semibold leading-tight tracking-[-0.01em] md:text-6xl">
          Your next press release deserves a better first draft.
        </h2>
        <div className="mt-9 flex justify-center gap-3">
          <Link href="/signup" className="inline-flex h-11 items-center gap-2 rounded-[var(--radius-ui)] bg-brand px-5 text-sm font-medium text-white hover:bg-brand-hover">
            Get started <ArrowRight className="h-4 w-4" aria-hidden />
          </Link>
          <Link href="/login" className="inline-flex h-11 items-center rounded-[var(--radius-ui)] border border-line-strong bg-surface px-5 text-sm font-medium hover:bg-subtle">
            Log in
          </Link>
        </div>
      </div>
    </section>
  );
}

// --- footer -------------------------------------------------------------------------------------
function SiteFooter() {
  const cols: [string, [string, string][]][] = [
    ["Product", [["#product", "Research"], ["#product", "Fact-check"], ["#how", "How it works"], ["#faq", "FAQ"]]],
    ["Account", [["/login", "Log in"], ["/signup", "Create an account"]]],
  ];
  return (
    <footer className="border-t border-line bg-surface">
      <div className={`${container} grid gap-10 py-14 md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)]`}>
        <div>
          <Logo />
          <p className="mt-3 max-w-xs text-sm text-ink-2">Sourced, fact-checked drafts from press releases, approved by your editors.</p>
        </div>
        {cols.map(([title, links]) => (
          <div key={title}>
            <p className="text-sm font-medium">{title}</p>
            <ul className="mt-3 space-y-2 text-sm text-ink-2">
              {links.map(([href, label]) => (
                <li key={label}>
                  {href.startsWith("/") ? <Link href={href} className="hover:text-ink">{label}</Link>
                                        : <a href={href} className="hover:text-ink">{label}</a>}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <div className={`${container} border-t border-line py-6 text-xs text-ink-3`}>© 2026 WriteOps. All rights reserved.</div>
    </footer>
  );
}
