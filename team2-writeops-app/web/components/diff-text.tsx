// Shows a word diff between two texts (used by the editor's "Changes" view and the history page).
// green underlined = added, red struck through = removed. The diff itself is in lib/diff.ts.

import { wordDiff } from "@/lib/diff";

export function DiffText({ before, after, label }: { before: string; after: string; label: string }) {
  const parts = wordDiff(before, after);
  const n = (kind: "added" | "removed") =>
    parts.filter((p) => p.kind === kind).reduce((s, p) => s + (p.text.trim() ? p.text.trim().split(/\s+/).length : 0), 0);
  const added = n("added");
  const removed = n("removed");

  return (
    <div>
      <p className="flex flex-wrap items-center gap-3 text-[11px] font-medium uppercase tracking-wider text-ink-3">
        <span>{label}</span>
        <span className="normal-case tracking-normal text-success">+{added} words</span>
        <span className="normal-case tracking-normal text-danger">−{removed} words</span>
      </p>
      {added + removed === 0 ? (
        <p className="mt-5 text-sm text-ink-2">No changes between these two texts.</p>
      ) : (
        <div className="mt-5 whitespace-pre-wrap font-serif text-[17px] leading-[1.75] text-ink">
          {parts.map((p, i) =>
            p.kind === "same" ? <span key={i}>{p.text}</span>
            : p.kind === "added" ? <ins key={i} className="rounded-sm bg-success-soft text-success decoration-success/40">{p.text}</ins>
            : <del key={i} className="rounded-sm bg-danger-soft text-danger/80">{p.text}</del>)}
        </div>
      )}
    </div>
  );
}
