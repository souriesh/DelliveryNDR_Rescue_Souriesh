// Response shapes from backend/api/ndrs/schemas.py backend/api/cases/schemas.py
// and backend/api/conversations/schemas.py.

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

export type Slot = "morning" | "afternoon" | "evening";

export type SlotDay = { date: string; slots: Slot[] };

export type CaseSummary = {
  ndr_id: string;
  awb: string;
  brand: string;
  reason_code: string;
  status: "open" | "writing" | "resolved" | "operations" | "opted_out";
  resolution: string | null;
  delivery_date: string | null;
  delivery_slot: Slot | null;
  handoff_reason: string | null;
  updated_at: string | null;
};

export type CaseList = { total: number; items: CaseSummary[] };

export type RescueCase = CaseSummary & {
  opted_out: boolean;
  last_error: string | null;
  next_try_at: string | null;
  operations: { kind: string; status: string; error: string | null; finished_at: string | null }[];
  history: { at: string; actor: string; event: string; detail: Record<string, string> }[];
};

export type Chat = {
  language: string;
  status: "bot" | "team" | "ended";
  thinking: boolean;
  messages: { id: number; sender: "bot" | "customer"; body: string; at: string }[];
  choices: { value: string; label: string }[];
  slots: { date: string; slot: Slot; label: string }[];
  address_form: { labels: Record<AddressPart, string>; values: Partial<Record<AddressPart, string>> } | null;
  labels: { send: string; write: string };
};

export type AddressPart = "line1" | "landmark" | "pincode";

export type ChatMessage =
  | { type: "text"; text: string }
  | { type: "choice"; value: string }
  | { type: "slot"; date: string; slot: Slot }
  | ({ type: "address" } & Record<AddressPart, string>);

export type Problem = "backend" | "database" | "unknown";

export class ApiError extends Error {
  /** `code` is set when the backend refused the request, such as "slot_passed". */
  constructor(
    readonly problem: Problem,
    readonly code?: string,
  ) {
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
  if (!response.ok) {
    const code = await refusal(response);
    throw code ? new ApiError("unknown", code) : new ApiError(await diagnose());
  }
  const body = await response.text();
  return (body ? JSON.parse(body) : null) as T;
}

/** The reason the backend gave, or undefined if the reply did not come from one of its rules. */
async function refusal(response: Response): Promise<string | undefined> {
  const body = await response.json().catch(() => null);
  if (response.status === 422) return "invalid_request";
  return typeof body?.detail === "string" ? body.detail : undefined;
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
