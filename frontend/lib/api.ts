// Response shapes from backend/api/ndrs/schemas.py.

export type Ndr = {
  ndr_id: string;
  awb: string;
  brand: string;
  reason_code: string;
  attempt_no: number;
  attempted_at: string;
  preferred_language: string | null;
  warnings: string[];
  received_at: string;
};

export type NdrList = { total: number; items: Ndr[] };

export type Run = {
  id: number;
  kind: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  pages: number;
  fetched: number;
  accepted: number;
  duplicate: number;
  quarantined: number;
  error: string | null;
};

export type IngestionStatus = { ndrs: number; quarantined: number; recent_runs: Run[] };

export type QuarantinedRecord = {
  ndr_id: string | null;
  awb: string | null;
  reasons: string[];
  times_seen: number;
  first_seen_at: string;
  last_seen_at: string;
  resolved_at: string | null;
};

export type Problem = "backend" | "database" | "unknown";

export class ApiError extends Error {
  constructor(readonly problem: Problem) {
    super(problem);
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, { cache: "no-store", ...init });
  } catch (error) {
    if (init?.signal?.aborted) throw error;
    throw new ApiError("backend");
  }
  if (!response.ok) throw new ApiError(await diagnose());
  const body = await response.text();
  return (body ? JSON.parse(body) : null) as T;
}

/** After a failed call, ask /health whether the backend or its database is down. */
async function diagnose(): Promise<Problem> {
  try {
    const response = await fetch("/api/health", { cache: "no-store" });
    const health = await response.json();
    return health.database === "ok" ? "unknown" : "database";
  } catch {
    return "backend"; // the rewrite could not reach it, so the reply was not JSON
  }
}
