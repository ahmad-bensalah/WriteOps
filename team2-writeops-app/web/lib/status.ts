import type { ArticleStatus } from "./api";

// How each article status looks, in one place (same 8 statuses as the API state machine).
//   tone  -> colors of the badge (dot + soft background)
//   group -> the dashboard tab it belongs to
export type Group = "progress" | "draft" | "review" | "done" | "failed";

export const STATUS: Record<ArticleStatus, { label: string; tone: string; dot: string; group: Group; live?: boolean }> = {
  QUEUED:            { label: "Queued",            tone: "bg-subtle text-ink-2",          dot: "bg-ink-3",  group: "progress", live: true },
  GENERATING:        { label: "Writing",           tone: "bg-brand-soft text-brand",      dot: "bg-brand",  group: "progress", live: true },
  DRAFT_READY:       { label: "Draft ready",       tone: "bg-brand-soft text-brand",      dot: "bg-brand",  group: "draft" },
  CHANGES_REQUESTED: { label: "Changes requested", tone: "bg-warning-soft text-warning",  dot: "bg-warning", group: "draft" },
  IN_REVIEW:         { label: "In review",         tone: "bg-warning-soft text-warning",  dot: "bg-warning", group: "review" },
  APPROVED:          { label: "Approved",          tone: "bg-success-soft text-success",  dot: "bg-success", group: "done" },
  PUBLISHED:         { label: "Published",         tone: "bg-success-soft text-success",  dot: "bg-success", group: "done" },
  FAILED:            { label: "Failed",            tone: "bg-danger-soft text-danger",    dot: "bg-danger",  group: "failed" },
};

/** "just now", "5 min ago", "3 h ago", "2 days ago", then the date. */
export function ago(iso: string, now = Date.now()): string {
  const s = Math.max(0, (now - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 7 * 86400) return `${Math.floor(s / 86400)} day${s < 2 * 86400 ? "" : "s"} ago`;
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}
