// Typed client for the FastAPI backend (same origin, proxied by next.config.ts).
// The CSRF token comes from /api/auth/me or the sign-in response and is kept in memory
// only: it is sent in a header on every state-changing request.

export type Check = {
  name: string;
  verdict: "ok" | "issue" | "unknown";
  detail: string;
  evidence: string | null;
  hard: boolean;
};
export type Job = {
  id: string;
  title: string;
  company_name: string;
  location: string;
  country: string | null;
  remote: boolean;
  url: string | null;
  posted_at: string | null;
  first_seen: string;
  expired_at: string | null;
};
export type JobDetail = Job & { description: string; sources: string[] };
export type Recommendation = {
  job: Job;
  score: number;
  confidence: "high" | "medium" | "low";
  breakdown: Record<string, number | null>;
  matched_skills: string[];
  learning_skills: string[];
  missing_skills: string[];
  checks: Check[];
  explanation: string[];
  feedback: "like" | "dislike" | "hide" | null;
};
export type User = {
  id: string;
  email: string;
  display_name: string;
  created_at: string;
  email_verified_at: string | null;
};
export type Profile = {
  summary: string;
  skills: string[];
  learning_skills: string[];
  preferred_domains: string[];
  avoided_domains: string[];
  earliest_start: string | null;
  latest_start: string | null;
  duration_min: number;
  duration_max: number;
  languages: string[];
  target_countries: string[];
  authorized_countries: string[];
  blocked_companies: string[];
  final_year: boolean;
  degree_level: "bachelor" | "master" | "phd" | null;
  updated_at?: string | null;
};
export type Resume = {
  id: string;
  filename: string;
  uploaded_at: string;
  skills: string[];
  languages: string[];
  sections: string[];
  warnings: string[];
  characters: number;
};
export const STATUSES = [
  "saved",
  "applied",
  "screening",
  "interview",
  "offer",
  "accepted",
  "rejected",
  "withdrawn",
] as const;
export type Status = (typeof STATUSES)[number];
export type Application = {
  id: string;
  job_id: string | null;
  company: string;
  title: string;
  url: string | null;
  status: Status;
  notes: string;
  created_at: string;
  updated_at: string;
  events: { status: Status; note: string; at: string }[];
};
export type Analytics = {
  total: number;
  by_status: Record<string, number>;
  sent: number;
  response_rate: number | null;
  positive_rate: number | null;
  median_days_to_response: number | null;
  applications_per_week: Record<string, number>;
  feedback: { like: number; dislike: number; hide: number };
};
export type Company = {
  id: string;
  name: string;
  website: string | null;
  country: string | null;
  is_startup: boolean;
  batch: string | null;
  industries: string[];
  description: string;
  team_size: number | null;
  source: string;
  open_internships: number;
};
export type SourceHealth = {
  kind: string;
  slug: string;
  enabled: boolean;
  last_run_at: string | null;
  last_ok_at: string | null;
  last_status: string;
  last_error: string;
  consecutive_failures: number;
  last_count: number;
  last_duration_s: number;
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

let csrfToken = "";
export function setCsrf(token: string) {
  csrfToken = token;
}

function messageOf(body: unknown, status: number): string {
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d) && d.length) {
      // pydantic validation errors: "field: message"
      return d
        .map((e: { loc?: unknown[]; msg?: string }) => {
          const field = (e.loc ?? []).filter((x) => x !== "body").join(".");
          return field ? `${field}: ${e.msg}` : (e.msg ?? "invalid");
        })
        .join("; ");
    }
  }
  return `Request failed (${status})`;
}

export async function api<T>(
  path: string,
  init: { method?: string; json?: unknown; form?: FormData } = {},
): Promise<T> {
  const method = init.method ?? "GET";
  const headers: Record<string, string> = {};
  if (method !== "GET") headers["X-CSRF-Token"] = csrfToken;
  let body: BodyInit | undefined;
  if (init.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(init.json);
  } else if (init.form) {
    body = init.form;
  }
  const res = await fetch(`/api${path}`, { method, headers, body, credentials: "same-origin" });
  if (res.status === 204) return undefined as T;
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, messageOf(data, res.status));
  return data as T;
}
