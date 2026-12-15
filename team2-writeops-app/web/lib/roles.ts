import type { Role } from "./api";

// What each role means, in plain words (same rules as the API: handbook §10).
export const ROLES: Record<Role, { label: string; can: string[] }> = {
  journalist: {
    label: "Journalist",
    can: ["Submit press releases", "Edit your own drafts", "Ask the AI to rewrite", "Give feedback"],
  },
  editor: {
    label: "Editor",
    can: ["Everything a journalist can do", "Read all articles", "Approve or request changes", "Publish"],
  },
  admin: {
    label: "Admin",
    can: ["Everything an editor can do", "Act on any article"],
  },
  prompt_reviewer: {
    label: "Prompt reviewer",
    can: ["Review AI prompts (Team 3 tools)", "No access to the article workspace"],
  },
};

export const canWrite = (role: Role) => role !== "prompt_reviewer";

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? parts.at(-1)![0] : "")).toUpperCase();
}
