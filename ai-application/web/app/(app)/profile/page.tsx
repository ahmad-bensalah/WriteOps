"use client";

// Profile: who you are, your desk in numbers, what your role allows, your session.
// The permission table shows the SAME rules as the API (handbook §10); your column is highlighted.

import { ArrowRight, Check, Copy, KeyRound, LogOut, Minus, ShieldCheck, Timer } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { PageHeader } from "@/components/app-shell";
import { Avatar, Button } from "@/components/ui";
import { listArticles, type ArticleSummary, type Role } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { ROLES, canWrite, initials } from "@/lib/roles";
import { STATUS } from "@/lib/status";

const COLUMNS: Role[] = ["journalist", "editor", "admin", "prompt_reviewer"];
const RULES: [string, Role[]][] = [
  ["Submit press releases", ["journalist", "editor", "admin"]],
  ["Edit your own drafts", ["journalist", "editor", "admin"]],
  ["Ask the AI to rewrite", ["journalist", "editor", "admin"]],
  ["Read every article", ["editor", "admin"]],
  ["Approve, request changes, publish", ["editor", "admin"]],
  ["Act on any article", ["admin"]],
  ["Review AI prompts", ["prompt_reviewer"]],
];

export default function ProfilePage() {
  const { user, signOut } = useAuth();
  const [busy, setBusy] = useState(false);
  const role = ROLES[user.role];

  return (
    <div className="mx-auto max-w-[1180px]">
      <PageHeader kicker="Account" title="Profile" description="Your identity, your access and your session in WriteOps." />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        {/* newsroom pass */}
        <section className="overflow-hidden rounded-xl border border-line bg-surface">
          <div className="flex items-center justify-between bg-ink px-6 py-3 text-white">
            <span className="font-serif text-sm font-semibold">WriteOps<span className="text-[#f0806f]">.</span></span>
            <span className="text-[11px] font-medium uppercase tracking-[0.18em] text-white/60">Newsroom pass</span>
          </div>
          <div className="p-6">
            <div className="flex items-center gap-4">
              <Avatar text={initials(user.full_name)} size="lg" />
              <div className="min-w-0">
                <p className="truncate font-serif text-2xl font-semibold leading-tight">{user.full_name}</p>
                <p className="mt-0.5 truncate text-sm text-ink-2">{user.email}</p>
              </div>
            </div>
            <dl className="mt-6 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line text-sm">
              <div className="bg-surface p-4">
                <dt className="text-xs text-ink-3">Role</dt>
                <dd className="mt-1 font-medium">{role.label}</dd>
              </div>
              <div className="bg-surface p-4">
                <dt className="text-xs text-ink-3">Access</dt>
                <dd className="mt-1 font-medium">{canWrite(user.role) ? "Article workspace" : "Prompt tools"}</dd>
              </div>
              <div className="col-span-2 bg-surface p-4">
                <dt className="text-xs text-ink-3">User ID</dt>
                <dd className="mt-1 flex items-center justify-between gap-3">
                  <span className="truncate font-mono text-xs text-ink-2">{user.id}</span>
                  <CopyButton text={user.id} />
                </dd>
              </div>
            </dl>
          </div>
        </section>

        {/* desk in numbers */}
        <DeskNumbers reviewer={user.role === "editor" || user.role === "admin"} enabled={canWrite(user.role)} />
      </div>

      {/* permissions */}
      <section className="mt-6 overflow-hidden rounded-xl border border-line bg-surface">
        <div className="flex flex-wrap items-end justify-between gap-2 border-b border-line px-6 py-5">
          <div>
            <h2 className="font-semibold">Permissions</h2>
            <p className="mt-0.5 text-sm text-ink-2">What each role can do. Your column is highlighted.</p>
          </div>
          <p className="text-xs text-ink-3">Roles are set by a newsroom admin.</p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-sm">
            <thead>
              <tr className="text-left text-xs text-ink-3">
                <th className="px-6 py-3 font-medium">Action</th>
                {COLUMNS.map((r) => (
                  <th key={r} className={`px-4 py-3 text-center font-medium ${r === user.role ? "bg-brand-soft text-brand" : ""}`}>
                    {ROLES[r].label}
                    {r === user.role && <span className="ml-1.5 rounded bg-brand px-1 py-px text-[10px] text-white">You</span>}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line border-t border-line">
              {RULES.map(([action, who]) => (
                <tr key={action}>
                  <td className="px-6 py-3 text-ink">{action}</td>
                  {COLUMNS.map((r) => (
                    <td key={r} className={`px-4 py-3 text-center ${r === user.role ? "bg-brand-soft/50" : ""}`}>
                      {who.includes(r)
                        ? <Check className="mx-auto h-4 w-4 text-success" aria-label="Allowed" />
                        : <Minus className="mx-auto h-4 w-4 text-line-strong" aria-label="Not allowed" />}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* session */}
      <section className="mt-6 rounded-xl border border-line bg-surface p-6">
        <div className="flex flex-wrap items-start justify-between gap-6">
          <div>
            <h2 className="font-semibold">Session</h2>
            <p className="mt-0.5 text-sm text-ink-2">You are signed in on this browser.</p>
          </div>
          <Button variant="danger" className="h-10 px-4" loading={busy} onClick={() => { setBusy(true); signOut(); }}>
            {!busy && <LogOut className="h-4 w-4" aria-hidden />} Sign out
          </Button>
        </div>
        <ul className="mt-6 grid gap-4 border-t border-line pt-6 md:grid-cols-3">
          {([[ShieldCheck, "Protected cookies", "Your login is kept in cookies that page scripts cannot read."],
             [Timer, "Renews by itself", "Access lasts 15 minutes and is renewed while you work."],
             [KeyRound, "Up to 7 days", "After 7 days without use you sign in again."]] as const).map(([Icon, t, d]) => (
            <li key={t} className="flex gap-3">
              <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-subtle text-ink-2"><Icon className="h-4 w-4" aria-hidden /></span>
              <span>
                <span className="block text-sm font-medium">{t}</span>
                <span className="block text-xs leading-relaxed text-ink-2">{d}</span>
              </span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function DeskNumbers({ reviewer, enabled }: { reviewer: boolean; enabled: boolean }) {
  const [items, setItems] = useState<ArticleSummary[] | null>(null);
  useEffect(() => {
    if (!enabled) return;
    let stopped = false;
    listArticles().then((p) => { if (!stopped) setItems(p.items); }, () => { if (!stopped) setItems([]); });
    return () => { stopped = true; };
  }, [enabled]);

  const n = (f: (a: ArticleSummary) => boolean) => (items ?? []).filter(f).length;
  const cells: [string, number | null][] = [
    ["Articles", items ? items.length : null],
    ["Drafts", items ? n((a) => STATUS[a.status]?.group === "draft") : null],
    ["In review", items ? n((a) => a.status === "IN_REVIEW") : null],
    ["Published", items ? n((a) => a.status === "PUBLISHED" || a.status === "APPROVED") : null],
  ];

  return (
    <section className="flex flex-col rounded-xl border border-line bg-surface p-6">
      <h2 className="font-semibold">{reviewer ? "The newsroom" : "Your desk"}</h2>
      <p className="mt-0.5 text-sm text-ink-2">
        {!enabled ? "Your role works on prompts, not articles." : reviewer ? "All articles you can review." : "The articles you submitted."}
      </p>
      {enabled && (
        <dl className="mt-6 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-4">
          {cells.map(([label, value]) => (
            <div key={label} className="flex flex-col justify-between bg-surface p-4">
              <dt className="text-xs text-ink-3">{label}</dt>
              <dd className="mt-3 font-serif text-4xl font-semibold tracking-tight">
                {value ?? <span className="inline-block h-9 w-8 animate-pulse rounded bg-subtle align-middle" />}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {enabled && (
        <Link href="/dashboard" className="mt-auto inline-flex items-center gap-1.5 pt-6 text-sm font-medium text-brand hover:underline">
          Open the articles <ArrowRight className="h-4 w-4" aria-hidden />
        </Link>
      )}
    </section>
  );
}

function CopyButton({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button" aria-label="Copy user ID"
            onClick={() => { void navigator.clipboard?.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); }); }}
            className="inline-flex shrink-0 items-center gap-1 rounded px-1.5 py-1 text-xs text-ink-3 hover:bg-subtle hover:text-ink">
      {done ? <Check className="h-3.5 w-3.5 text-success" aria-hidden /> : <Copy className="h-3.5 w-3.5" aria-hidden />}
      {done ? "Copied" : "Copy"}
    </button>
  );
}
