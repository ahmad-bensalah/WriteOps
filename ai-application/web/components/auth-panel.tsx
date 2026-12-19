// The frame of the sign-in and sign-up pages.
//   left  (large screens): dark panel, a headline and one article moving through the desk
//   right: a small top bar (logo / link to the other page) and the form, centred

import { ArrowLeft, Check, Loader2, Lock } from "lucide-react";
import Link from "next/link";

import { Logo } from "@/components/ui";

export function AuthLayout({ headline, text, topLink, children }: {
  headline: React.ReactNode;
  text: string;
  topLink: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <main className="grid min-h-dvh bg-page lg:grid-cols-[minmax(0,6fr)_minmax(0,7fr)]">
      <AuthPanel headline={headline} text={text} />
      <section className="flex flex-col px-6 py-6 sm:px-10">
        <div className="flex items-center justify-between gap-4">
          <Link href="/" className="lg:invisible" aria-label="WriteOps home"><Logo /></Link>
          <p className="text-sm text-ink-2">{topLink}</p>
        </div>
        <div className="flex flex-1 items-center justify-center py-12">
          <div className="w-full max-w-[400px]">{children}</div>
        </div>
        <p className="flex items-center justify-center gap-1.5 text-xs text-ink-3">
          <Lock className="h-3.5 w-3.5" aria-hidden />
          Secure sign-in. Your session is kept in protected cookies.
        </p>
      </section>
    </main>
  );
}

// --- left panel ------------------------------------------------------------------------------
const STAGES: [string, string, "done" | "now" | "next"][] = [
  ["Research", "6 sources from your archive", "done"],
  ["Draft", "412 words", "done"],
  ["Fact-check", "2 supported · 1 to verify", "now"],
  ["Editor review", "Karim Haddad", "next"],
];

function AuthPanel({ headline, text }: { headline: React.ReactNode; text: string }) {
  return (
    <aside className="relative hidden overflow-hidden bg-ink text-white lg:flex lg:flex-col">
      {/* fine dot grid, like paper under the desk */}
      <div aria-hidden className="absolute inset-0 opacity-[0.07] [background-image:radial-gradient(#fff_1px,transparent_1px)] [background-size:24px_24px]" />

      <div className="relative flex flex-1 flex-col px-12 py-10 xl:px-16">
        <div className="flex items-center justify-between">
          <Link href="/" aria-label="WriteOps home"><Logo light /></Link>
          <Link href="/" className="inline-flex items-center gap-1.5 text-sm text-white/55 hover:text-white">
            <ArrowLeft className="h-4 w-4" aria-hidden /> Home
          </Link>
        </div>

        <div className="my-auto max-w-[460px] py-14">
          <h2 className="font-serif text-[44px] font-semibold leading-[1.05] tracking-[-0.02em]">{headline}</h2>
          <p className="mt-5 text-[15px] leading-relaxed text-white/60">{text}</p>

          {/* one article on its way through the desk */}
          <div className="mt-12 rounded-xl border border-white/10 bg-white/[0.04] p-5">
            <div className="flex items-center justify-between gap-4">
              <p className="text-[11px] font-medium uppercase tracking-wider text-white/45">Energy · Draft 2</p>
              <span className="rounded-full bg-white/10 px-2 py-0.5 text-[11px] text-white/70">In progress</span>
            </div>
            <p className="mt-2 font-serif text-lg leading-snug">
              Tunisia and Italy sign financing deal for the ELMED power link
            </p>
            <ol className="mt-5 space-y-3 border-t border-white/10 pt-4">
              {STAGES.map(([name, detail, state]) => (
                <li key={name} className="flex items-center gap-3 text-sm">
                  <StageDot state={state} />
                  <span className={state === "next" ? "text-white/45" : "text-white/90"}>{name}</span>
                  <span className="ml-auto text-xs text-white/45">{detail}</span>
                </li>
              ))}
            </ol>
          </div>
        </div>

        <p className="text-xs text-white/35">© 2026 WriteOps</p>
      </div>
    </aside>
  );
}

function StageDot({ state }: { state: "done" | "now" | "next" }) {
  if (state === "done")
    return <span className="grid h-5 w-5 place-items-center rounded-full bg-[#7fd1a8]/15 text-[#7fd1a8]"><Check className="h-3 w-3" aria-hidden /></span>;
  if (state === "now")
    return <span className="grid h-5 w-5 place-items-center rounded-full bg-[#f2c879]/15 text-[#f2c879]"><Loader2 className="h-3 w-3 animate-spin motion-reduce:animate-none" aria-hidden /></span>;
  return <span className="h-5 w-5 rounded-full border border-dashed border-white/25" aria-hidden />;
}
