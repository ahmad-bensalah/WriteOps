// The only place where the web app calls the API.
//
// Login is kept in 2 httpOnly cookies set by the API (JavaScript cannot read them = safer):
//   access_token   15 min, sent with every request
//   refresh_token  7 days, sent only to /api/v1/auth/...
// When a request gets 401 (access token expired), we call /auth/refresh ONCE and try again.

export type Role = "journalist" | "editor" | "admin" | "prompt_reviewer";

export type User = {
  id: string;
  email: string;
  full_name: string;
  role: Role;
};

/** An API error in RFC 9457 format: {title, status, detail}. */
export class ApiError extends Error {
  constructor(
    public status: number,
    public title: string,
    public detail: string,
  ) {
    super(detail || title);
  }
}

async function toError(res: Response): Promise<ApiError> {
  try {
    const body = await res.json();
    const detail = typeof body.detail === "string" ? body.detail : "";
    return new ApiError(res.status, body.title ?? res.statusText, detail);
  } catch {
    return new ApiError(res.status, res.statusText, "");
  }
}

let refreshing: Promise<boolean> | null = null;

/** Ask for a new access token. Several requests failing together share one refresh. */
function refreshLogin(): Promise<boolean> {
  refreshing ??= fetch("/api/v1/auth/refresh", { method: "POST" })
    .then((r) => r.ok)
    .finally(() => (refreshing = null));
  return refreshing;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res = await fetch(`/api/v1${path}`, init);
  if (res.status === 401 && !path.startsWith("/auth/")) {
    if (await refreshLogin()) res = await fetch(`/api/v1${path}`, init);
  }
  if (!res.ok) throw await toError(res);
  return (res.status === 204 ? undefined : await res.json()) as T;
}

// --- auth -------------------------------------------------------------------------------
export async function login(email: string, password: string): Promise<void> {
  // OAuth2 standard: a form with "username" (= the email) and "password"
  const form = new URLSearchParams({ username: email, password });
  await api("/auth/token", { method: "POST", body: form });
}

/** Sign up: the API creates a JOURNALIST account and signs it in (same cookies as login). */
export async function register(fullName: string, email: string, password: string): Promise<void> {
  await api("/auth/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ full_name: fullName, email, password }),
  });
}

export const getMe = () => api<User>("/auth/me");
export const logout = () => api<void>("/auth/logout", { method: "POST" });

// --- articles ------------------------------------------------------------------------------
export type ArticleStatus =
  | "QUEUED" | "GENERATING" | "DRAFT_READY" | "IN_REVIEW" | "CHANGES_REQUESTED"
  | "APPROVED" | "PUBLISHED" | "FAILED";

export type ArticleSummary = {
  article_id: string;
  title: string;
  status: ArticleStatus;
  language: string;
  section: string | null;
  owner_id: string;
  lock_version: number;
  created_at: string;
  updated_at: string;
};

export type ArticlePage = { items: ArticleSummary[]; page: number; size: number; total: number };

/** Newest first. Journalists get their own articles, editors and admins get all (API rule). */
export const listArticles = (size = 100) => api<ArticlePage>(`/articles?size=${size}`);

export type Version = { version_id: string; kind: string; body: string; word_count: number; created_at: string };
export type FactCheck = { claim: string; verdict: "supported" | "unsupported" | "contradicted" | "unverified"; evidence_chunk_ids: string[] };

export type Article = ArticleSummary & {
  target_length_words: number;
  source_text: string;
  current_execution_id: string | null;
  error: string | null;
  review_note: string | null;          // the editor's last comment (approve / request changes)
  latest_version: Version | null;
  fact_checks: FactCheck[];
};

export type PressReleaseInput = {
  title: string;
  body: string;
  language: "en" | "fr" | "ar";
  target_length_words: number;
  section?: string;
};

/** 202 Accepted: the article exists, the AI works in the background (handbook §8.2).
 *  Idempotency-Key: a double click returns the same article instead of two. */
export const submitPressRelease = (input: PressReleaseInput, idemKey: string) =>
  api<{ article_id: string; status: ArticleStatus; stream_url: string }>("/press-releases", {
    method: "POST",
    headers: { "Content-Type": "application/json", "Idempotency-Key": idemKey },
    body: JSON.stringify(input),
  });

export const getArticle = (id: string) => api<Article>(`/articles/${encodeURIComponent(id)}`);
export const retryArticle = (id: string) => api<Article>(`/articles/${encodeURIComponent(id)}/retry`, { method: "POST" });

// --- editor (Step 11.4) ------------------------------------------------------------------------
/** Save the journalist's text as a NEW "edited" version.
 *  If-Match = the lock_version we read. Someone changed the article since -> 412 (we do not overwrite). */
export const saveDraft = (id: string, body: string, lockVersion: number) =>
  api<Article>(`/articles/${encodeURIComponent(id)}/draft`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", "If-Match": `"${lockVersion}"` },
    body: JSON.stringify({ body }),
  });

/** 202: the AI writes the draft again (from the "write" step), following the instructions. */
export const regenerateArticle = (id: string, instructions: string) =>
  api<Article>(`/articles/${encodeURIComponent(id)}/regenerate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ instructions: instructions.trim() || null }),
  });

/** Every version of the article (generated, edited, published), oldest first. */
export const getVersions = (id: string) => api<Version[]>(`/articles/${encodeURIComponent(id)}/versions`);

export type NewsHit = { rank: number; chunk_id: string; url: string | null; title: string | null; text: string; published_at: string | null };

/** "Related news" panel: the same RAG search the agent uses (Step 9). */
export const searchNews = (q: string, language: string) =>
  api<{ results: NewsHit[] }>(`/retrieval/search?q=${encodeURIComponent(q.slice(0, 300))}&language=${language}&days=0&k=5`);

// --- review, publish, feedback (Step 11.5) ---------------------------------------------------
/** Editor or admin only. IN_REVIEW -> APPROVED or CHANGES_REQUESTED (+ an optional comment). */
export const reviewArticle = (id: string, decision: "approve" | "request_changes", comment: string) =>
  api<Article>(`/articles/${encodeURIComponent(id)}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ decision, comment: comment.trim() || null }),
  });

/** Editor or admin only. APPROVED -> PUBLISHED (a "published" copy of the latest text). */
export const publishArticle = (id: string) =>
  api<Article>(`/articles/${encodeURIComponent(id)}/publish`, { method: "POST" });

/** Shared with Team 3 / Team 4 (handbook §16.2). */
export const CORRECTION_TAGS = ["factual_error", "missing_info", "style", "grammar", "structure", "tone", "other"] as const;
export type CorrectionTag = (typeof CORRECTION_TAGS)[number];

/** Structured feedback on the AI draft: 1-5 + tags + comment. The API adds the AI text and the final text. */
export const giveFeedback = (id: string, rating: number, tags: CorrectionTag[], comment: string) =>
  api<{ feedback_id: string; rating: number }>(`/articles/${encodeURIComponent(id)}/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ rating, correction_tags: tags, comment: comment.trim() || null }),
  });

/** Step 12: Team 4's classifier guess (AI draft -> current text). [] if no edit or classifier down. */
export const getSuggestedTags = (id: string) =>
  api<{ tags: { label: string; confidence: number; model_version: string }[] }>(
    `/articles/${encodeURIComponent(id)}/suggested-tags`);
