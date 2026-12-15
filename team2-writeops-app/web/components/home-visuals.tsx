// The product pictures of the home page, drawn with HTML (not images):
// sharp at any size, same fonts and colors as the real app.
//   (the animated hero screen is in components/home-live.tsx)
//   ResearchPanel  archive search: rewritten queries, ranked results
//   VerifyPanel    claims and their verdicts
//   ReviewPanel    editor review: changes + approve

import { Check, Link2, X } from "lucide-react";

const frame = "overflow-hidden rounded-xl border border-line-strong bg-surface shadow-[0_30px_60px_-30px_rgba(28,27,25,0.35)]";

// --- 01 research ------------------------------------------------------------------------------
export function ResearchPanel() {
  const results = [
    ["Italy and Tunisia finalise ELMED cable route", "Energy desk", "2 Dec", "0.94"],
    ["EU grant of EUR 307 million for Tunisia link", "Economy", "28 Nov", "0.88"],
    ["Terna names contractor for the subsea section", "Business", "19 Nov", "0.81"],
  ];
  return (
    <div className={frame}>
      <div className="border-b border-line px-5 py-4">
        <p className="text-[11px] font-medium uppercase tracking-wider text-ink-3">Searching your archive</p>
        <div className="mt-3 flex flex-wrap gap-2">
          {["ELMED interconnector financing", "Tunisia Italy power cable", "Terna STEG 2028"].map((q) => (
            <span key={q} className="rounded-md border border-line bg-page px-2 py-1 font-mono text-[11px] text-ink-2">{q}</span>
          ))}
        </div>
      </div>
      <ul className="divide-y divide-line">
        {results.map(([title, desk, date, score], i) => (
          <li key={title} className="flex items-start gap-4 px-5 py-3.5">
            <span className="font-mono text-xs text-ink-3">{i + 1}</span>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-ink">{title}</p>
              <p className="mt-0.5 flex items-center gap-1.5 text-xs text-ink-3">
                <Link2 className="h-3 w-3" aria-hidden /> {desk} · {date}
              </p>
            </div>
            <span className="rounded bg-brand-soft px-1.5 py-0.5 font-mono text-[11px] text-brand">{score}</span>
          </li>
        ))}
      </ul>
      <p className="border-t border-line bg-page/60 px-5 py-2.5 text-xs text-ink-3">30 candidates · best 6 kept · last 30 days</p>
    </div>
  );
}

// --- 02 verify --------------------------------------------------------------------------------
export function VerifyPanel() {
  const rows = [
    ["EUR 200 million financing agreement", "Supported", "Press release · Energy desk, 2 Dec", "text-success bg-success-soft"],
    ["Signed in Rome on Wednesday", "Supported", "Press release", "text-success bg-success-soft"],
    ["Operational by 2028", "Unverified", "No source in the archive", "text-warning bg-warning-soft"],
    ["Capacity of 800 MW", "Contradicted", "Archive says 600 MW · Economy, 28 Nov", "text-danger bg-danger-soft"],
  ];
  return (
    <div className={frame}>
      <div className="grid grid-cols-[minmax(0,1fr)_96px] border-b border-line bg-subtle px-5 py-2 text-[11px] font-medium text-ink-3">
        <span>Claim</span><span>Verdict</span>
      </div>
      <ul className="divide-y divide-line">
        {rows.map(([claim, verdict, evidence, tone]) => (
          <li key={claim} className="grid grid-cols-[minmax(0,1fr)_96px] items-start gap-3 px-5 py-3.5">
            <div className="min-w-0">
              <p className="text-sm text-ink">{claim}</p>
              <p className="mt-0.5 truncate text-xs text-ink-3">{evidence}</p>
            </div>
            <span className={`w-fit rounded px-1.5 py-0.5 text-[11px] font-medium ${tone}`}>{verdict}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

// --- 03 review --------------------------------------------------------------------------------
export function ReviewPanel() {
  return (
    <div className={frame}>
      <div className="flex items-center gap-1 border-b border-line px-4 py-2.5 text-xs">
        {["Generated", "Edited", "Published"].map((v, i) => (
          <span key={v} className={`rounded-md px-2.5 py-1 ${i === 1 ? "bg-subtle font-medium text-ink" : "text-ink-3"}`}>{v}</span>
        ))}
        <span className="ml-auto text-ink-3">12% changed</span>
      </div>
      <div className="space-y-3 px-6 py-5 font-serif text-[14px] leading-relaxed text-ink-2">
        <p>
          The 220 km link is expected to be operational{" "}
          <del className="bg-danger-soft text-danger decoration-danger/60">by 2028</del>{" "}
          <ins className="bg-success-soft text-success no-underline">in 2028, subject to final permits</ins>, the ministry said.
        </p>
      </div>
      <div className="border-t border-line bg-page/60 px-5 py-4">
        <div className="flex items-center gap-2">
          <span className="grid h-7 w-7 place-items-center rounded-full bg-brand-soft text-[11px] font-medium text-brand">KH</span>
          <p className="text-xs text-ink-2"><span className="font-medium text-ink">Karim Haddad</span> · Editor</p>
        </div>
        <div className="mt-3 flex gap-2">
          <span className="inline-flex items-center gap-1 rounded-md bg-brand px-3 py-1.5 text-xs font-medium text-white">
            <Check className="h-3.5 w-3.5" aria-hidden /> Approve
          </span>
          <span className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-3 py-1.5 text-xs font-medium text-ink-2">
            <X className="h-3.5 w-3.5" aria-hidden /> Request changes
          </span>
        </div>
      </div>
    </div>
  );
}

// --- before / after: the press release that goes in, the article that comes out ----------------
export function BeforeAfter() {
  const fact = "underline decoration-brand/50 decoration-dotted decoration-2 underline-offset-4 text-ink";
  return (
    <div className="grid items-stretch gap-5 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
      {/* in: a raw press release */}
      <div className="flex flex-col rounded-xl border border-line bg-subtle/60 p-6 md:p-8">
        <p className="font-mono text-[11px] uppercase tracking-wider text-ink-3">In · Press release</p>
        <p className="mt-4 text-xs font-medium uppercase tracking-wide text-ink-3">For immediate release</p>
        <p className="mt-2 text-sm font-semibold text-ink">
          Signature of the financing agreement for the Tunisia–Italy electricity interconnection project
        </p>
        <p className="mt-3 text-sm leading-relaxed text-ink-2">
          The Ministry is pleased to announce that, within the framework of the strategic partnership between the
          two countries and in line with the national energy transition strategy, a{" "}
          <span className={fact}>financing agreement of EUR 200 million</span> was signed{" "}
          <span className={fact}>on Wednesday</span> for the ELMED project, a{" "}
          <span className={fact}>220 km</span> submarine link whose commissioning is planned{" "}
          <span className={fact}>for 2028</span>, subject to the completion of the remaining procedures…
        </p>
        <p className="mt-auto pt-6 text-xs text-ink-3">4 facts found · 380 words of official language</p>
      </div>

      <div className="hidden items-center lg:flex" aria-hidden>
        <span className="grid h-10 w-10 place-items-center rounded-full border border-line-strong bg-surface text-ink-2">→</span>
      </div>

      {/* out: the article */}
      <div className="flex flex-col rounded-xl border border-line-strong bg-surface p-6 shadow-[0_30px_60px_-30px_rgba(28,27,25,0.35)] md:p-8">
        <div className="flex items-center justify-between gap-4">
          <p className="font-mono text-[11px] uppercase tracking-wider text-ink-3">Out · Article</p>
          <span className="inline-flex items-center gap-1 rounded-full bg-success-soft px-2 py-0.5 text-[11px] font-medium text-success">
            <Check className="h-3 w-3" aria-hidden /> Approved
          </span>
        </div>
        <h3 className="mt-4 font-serif text-2xl font-semibold leading-tight text-ink">
          Tunisia and Italy sign financing deal for the ELMED power link
        </h3>
        <p className="mt-2 text-xs text-ink-3">Sara Ben Ali · Energy desk</p>
        <p className="mt-4 font-serif text-[15px] leading-relaxed text-ink-2">
          Tunisia and Italy signed a EUR 200 million financing agreement on Wednesday for ELMED, the 220 km
          undersea cable linking the two grids<sup className="ml-0.5 font-sans text-[10px] text-brand">1</sup>.
          The link is expected in 2028, subject to final permits<sup className="ml-0.5 font-sans text-[10px] text-brand">1</sup>,
          and follows an EU grant announced last month<sup className="ml-0.5 font-sans text-[10px] text-brand">2</sup>.
        </p>
        <div className="mt-auto pt-6"><ol className="space-y-1 border-t border-line pt-4 text-xs text-ink-3">
          <li><span className="font-mono text-brand">1</span> Press release, Ministry of Energy</li>
          <li><span className="font-mono text-brand">2</span> Your archive · Economy desk, 28 Nov</li>
        </ol></div>
      </div>
    </div>
  );
}
