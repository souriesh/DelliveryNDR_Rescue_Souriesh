"use client";

import { useState } from "react";
import { DateTime } from "@/components/time";
import { QUIET_BUTTON } from "@/components/ui";
import { ApiError, send, type Shipment, type TimelineEntry } from "@/lib/api";
import { describe, explain } from "@/lib/labels";
import { useLive } from "@/lib/use-api";

const ACTORS: Record<string, string> = {
  courier: "Courier",
  customer: "Customer",
  bot: "Assistant",
  operator: "Operator",
  console: "Operator",
  system: "System",
  tms: "TMS",
};

/** Everything that happened to one shipment, over all its failed attempts, oldest first. */
export function Timeline({ awb, ndrId }: { awb: string; ndrId: string }) {
  const { data, failed } = useLive<TimelineEntry[]>(
    `/operations/shipments/${encodeURIComponent(awb)}/timeline`,
    "both",
  );
  const [live, setLive] = useState<Shipment | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // Only when asked, because all TMS calls share one rate limit.
  async function readTms() {
    setBusy(true);
    setError("");
    try {
      setLive(await send<Shipment>(`/operations/conversations/${encodeURIComponent(ndrId)}/shipment`));
    } catch (problem) {
      const code = problem instanceof ApiError ? problem.code : undefined;
      setError(explain(code ?? "tms_unavailable"));
    } finally {
      setBusy(false);
    }
  }

  if (!data) return <p className="text-muted">{failed ? "The timeline could not be loaded." : "Loading…"}</p>;

  const lines = [
    ...data.map((entry) => ({ at: entry.at, text: describe(entry), who: who(entry), ndr: entry.ndr_id })),
    ...(live?.events ?? []).map(({ at, event }) => ({
      at,
      text: `TMS record: ${event.toLowerCase().replaceAll("_", " ")}`,
      who: ACTORS.tms,
      ndr: null,
    })),
  ].sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  const several = new Set(data.map((entry) => entry.ndr_id).filter(Boolean)).size > 1;

  return (
    <>
      <ol className="divide-y divide-line">
        {lines.map((line, index) => (
          <li key={index} className="py-2 first:pt-0">
            {line.text}
            <p className="text-muted">
              {line.who} · <DateTime value={line.at} />
              {several && line.ndr && ` · ${line.ndr}`}
            </p>
          </li>
        ))}
      </ol>
      {error && (
        <p role="alert" className="mt-2 font-medium text-bad">
          {error}
        </p>
      )}
      <button type="button" disabled={busy} onClick={readTms} className={`mt-3 ${QUIET_BUTTON}`}>
        {busy ? "Reading…" : live ? "Read the TMS record again" : "Add the TMS record"}
      </button>
    </>
  );
}

function who({ actor, operator }: TimelineEntry): string {
  return operator ?? ACTORS[actor] ?? actor;
}
