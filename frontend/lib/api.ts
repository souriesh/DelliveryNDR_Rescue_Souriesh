// Response shapes from backend/api/*/schemas.py.

import { operatorName } from "@/lib/operator";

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

export type NdrList = { total: number; brands: string[]; reasons: string[]; items: Ndr[] };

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
  history: AuditEntry[];
};

export type Chat = {
  language: string;
  status: "bot" | "team" | "ended";
  thinking: boolean;
  messages: { id: number; sender: Sender; body: string; at: string }[];
  choices: { value: string; label: string }[];
  slots: { date: string; slot: Slot; label: string }[];
  address_form: { labels: Record<AddressPart, string>; values: Partial<Record<AddressPart, string>> } | null;
  voice: boolean; // false while we ask for an address
  labels: Record<"send" | "write" | "speak" | "stop" | "listen" | "cancel" | "start" | "voice_note", string>;
};

export type Sender = "bot" | "customer" | "operator";

export type AgentStatus = "assistant" | "waiting" | "operator" | "off";
export type ChatStatus = "open" | "completed" | "opted_out";

export type ConversationSummary = {
  ndr_id: string;
  awb: string;
  brand: string;
  customer_name: string;
  reason_code: string;
  status: ChatStatus;
  agent: AgentStatus;
  needs_person: boolean;
  owner: string | null;
  case_status: CaseSummary["status"];
  resolution: string | null;
  delivery_date: string | null;
  delivery_slot: Slot | null;
  handoff_reason: string | null;
  last_message: string;
  last_sender: Sender;
  last_message_at: string;
};

export type ConversationList = {
  total: number;
  waiting: number;
  brands: string[];
  items: ConversationSummary[];
};

export type AuditEntry = {
  at: string;
  actor: string;
  operator?: string | null;
  event: string;
  detail: Record<string, string>;
};

export type TimelineEntry = AuditEntry & { ndr_id: string | null };

export type Conversation = ConversationSummary & {
  phone: string;
  language: string;
  address: string;
  payment_mode: string;
  cod_amount: number;
  items: { sku: string; name: string; qty: number }[];
  courier_remark: string | null;
  attempt_no: number;
  attempted_at: string;
  newer_ndr_exists: boolean;
  stage: string;
  intent: string | null;
  collected: Record<string, string>;
  chosen: Record<string, string> | null;
  retrying_at: string | null;
  messages: {
    id: number;
    sender: Sender;
    operator: string | null;
    body: string;
    intent: string | null;
    at: string;
  }[];
  actions: {
    kind: string;
    status: string;
    error: string | null;
    requested_at: string;
    finished_at: string | null;
  }[];
  history: AuditEntry[];
  shipment: { status: string; since: string; checked_at: string } | null;
  owned_since: string | null;
  not_to_assistant: string | null;
};

export type Shipment = {
  status: string;
  delivery_date: string | null;
  delivery_slot: Slot | null;
  address: string;
  payment_mode: string;
  payment_link: string | null;
  opted_out: boolean;
  events: { at: string; event: string }[];
  checked_at: string;
};

export type BrandRules = { tone: string; actions: string[]; languages: string[] };

export type BrandSettings = {
  brands: (BrandRules & { brand: string; version: number; changed_by: string | null; changed_at: string | null })[];
  changes: (BrandRules & { brand: string; operator: string; at: string })[];
  greetings: Record<string, string>;
};

export type BrandResult = {
  brand: string;
  ndrs: number;
  conversations: number;
  replied: number;
  booked: number;
  delivered: number | null;
  failed: number;
  returned: number;
};

export type Metrics = {
  brands: BrandResult[];
  ndrs: number;
  shipments: number;
  conversations: number;
  replied: number;
  response_rate: number | null;
  contacted_in_30_min: number | null;
  resolved_by_assistant: number;
  resolved_with_person: number;
  waiting_for_person: number;
  booked: number;
  upcoming: number;
  awaiting_result: number;
  delivered: number | null;
  failed: number;
  returned: number;
  success_rate: number | null;
  rto_rate: number | null;
  median_minutes_to_resolve: number | null;
  average_minutes_to_reply: number | null;
  delivery_signal: boolean;
  checked: number;
  unknown_statuses: string[];
  ai_cost: number;
  ai_calls: number;
  human_chats: number;
  human_cost: number | null;
  booked_value: number;
  rescued_value: number | null;
  rto_cost_low: number;
  rto_cost_high: number;
  cost_per_booking: number | null;
  cost_per_rescue: number | null;
};

export type AddressPart = "line1" | "landmark" | "pincode";

export type ChatMessage =
  | { type: "text"; text: string }
  | { type: "choice"; value: string }
  | { type: "slot"; date: string; slot: Slot }
  | ({ type: "address" } & Record<AddressPart, string>);

// On Firebase there is no server to pass calls on, so the browser calls the backend itself.
const BACKEND = process.env.NEXT_PUBLIC_BACKEND_URL || "/api";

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
  const body = await (await open(path, init)).text();
  return (body ? JSON.parse(body) : null) as T;
}

/** The response, or an ApiError that says what went wrong. */
export async function open(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    const headers = new Headers(init?.headers);
    if (init?.method && !path.startsWith("/chat")) headers.set("X-Operator", encodeURIComponent(operatorName()));
    response = await fetch(`${BACKEND}${path}`, { cache: "no-store", ...init, headers });
  } catch (error) {
    if (init?.signal?.aborted) throw error;
    throw new ApiError("backend");
  }
  if (!response.ok) {
    const code = await refusal(response);
    throw code ? new ApiError("unknown", code) : new ApiError(await diagnose());
  }
  return response;
}

export function send<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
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
    const response = await fetch(`${BACKEND}/health`, { cache: "no-store" });
    const health = await response.json();
    return health.database === "ok" ? "unknown" : "database";
  } catch {
    return "backend"; // the rewrite could not reach it, so the reply was not JSON
  }
}
