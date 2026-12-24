"use client";

import Link from "next/link";
import { useState } from "react";
import { ChoiceForm } from "@/app/(console)/cases/[ndrId]/choice-form";
import { OptOut } from "@/app/(console)/cases/[ndrId]/opt-out";
import { ResolutionStatus } from "@/app/(console)/conversations/chat-status";
import { DateTime } from "@/components/time";
import { QUIET_BUTTON, Tag } from "@/components/ui";
import { ApiError, type Conversation, send, type Shipment } from "@/lib/api";
import { day, describe, explain, INTENTS, OPERATIONS, REASONS, RESOLUTIONS, rupees } from "@/lib/labels";

const ACTIONS = {
  pending: { label: "Requested, not confirmed", tone: "busy" },
  succeeded: { label: "Confirmed by TMS", tone: "good" },
  failed: { label: "Refused", tone: "bad" },
  cancelled: { label: "Not sent", tone: "warn" },
} as const;

const PARTS: Record<string, string> = {
  type: "Wants",
  reason: "Reason",
  line1: "House and street",
  landmark: "Landmark",
  pincode: "Pincode",
  city: "City",
  date: "Day",
  slot: "Slot",
};

export function Details({ chat, mine, onChange }: { chat: Conversation; mine: boolean; onChange: () => void }) {
  const collected = Object.entries(chat.chosen ?? chat.collected).filter(([key, value]) => PARTS[key] && value);
  const canSettle = mine && !chat.chosen && chat.status !== "opted_out";

  return (
    <aside aria-label="Details" className="space-y-7 overflow-y-auto border-t border-line px-4 py-5 text-sm sm:px-6 xl:border-t-0">
      <Section title="Resolution">
        <ResolutionStatus chat={chat} />
        {chat.retrying_at && (
          <p className="mt-2 text-warn">
            The TMS is not answering. Trying again at <DateTime value={chat.retrying_at} />.
          </p>
        )}
        {canSettle && (
          <details className="mt-3">
            <summary className="cursor-pointer font-medium text-accent-strong">Record what the customer wants</summary>
            <ChoiceForm ndrId={chat.ndr_id} onSaved={onChange} />
          </details>
        )}
        {mine && chat.chosen && (
          <p className="mt-2 text-muted">
            A choice is already recorded. A second one is never sent, because it could double-book the courier. Make any
            change in the TMS itself.
          </p>
        )}
      </Section>

      <Section title="TMS actions">
        {chat.actions.length === 0 && <p className="text-muted">Nothing requested yet.</p>}
        <ol className="divide-y divide-line">
          {chat.actions.map(({ kind, status, error, requested_at, finished_at }) => {
            const { label, tone } = ACTIONS[status as keyof typeof ACTIONS];
            return (
              <li key={kind} className="py-2.5 first:pt-0">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-medium">{OPERATIONS[kind] ?? kind}</span>
                  <Tag tone={tone}>{label}</Tag>
                </div>
                <p className="mt-1 text-muted">
                  Requested <DateTime value={requested_at} />
                  {status === "succeeded" && finished_at && (
                    <>
                      , confirmed <DateTime value={finished_at} />
                    </>
                  )}
                </p>
                {error && <p className="mt-1 text-bad">{explain(error)}</p>}
              </li>
            );
          })}
        </ol>
      </Section>

      <Section title="Understood from the chat">
        <Facts
          rows={[
            ["Latest intent", chat.intent ? (INTENTS[chat.intent] ?? chat.intent) : "Nothing yet"],
            ...collected.map(([key, value]): [string, string] => [PARTS[key], show(key, value)]),
          ]}
        />
      </Section>

      <ShipmentNow key={chat.ndr_id} chat={chat} />

      <Section title="Order and NDR">
        <Facts
          rows={[
            ["NDR", chat.ndr_id],
            ["Status", chat.newer_ndr_exists ? "Replaced by a newer failed attempt" : "Latest attempt"],
            ["Failed because", REASONS[chat.reason_code] ?? chat.reason_code],
            ...(chat.courier_remark ? ([["Courier wrote", chat.courier_remark]] as [string, string][]) : []),
            ["Attempt", `${chat.attempt_no}`],
            ["To collect", `${rupees(chat.cod_amount, 0)} (${chat.payment_mode})`],
            ["Items", chat.items.map(({ name, qty }) => `${qty} × ${name}`).join(", ") || "Not given"],
            ["Phone", chat.phone],
            ["Address on NDR", chat.address],
          ]}
        />
        <Link href={`/cases/${chat.ndr_id}`} className="mt-3 inline-block text-accent-strong underline underline-offset-2">
          Open the case
        </Link>
      </Section>

      <Section title="History">
        {chat.history.length === 0 && <p className="text-muted">Nothing yet.</p>}
        <ol className="divide-y divide-line">
          {chat.history.map((entry, index) => (
            <li key={index} className="py-2 first:pt-0">
              {describe(entry)}
              <p className="text-muted">
                {entry.operator ?? (entry.actor === "customer" ? "Customer" : entry.actor === "system" ? "System" : "Console")}{" "}
                · <DateTime value={entry.at} />
              </p>
            </li>
          ))}
        </ol>
      </Section>
      {chat.status !== "opted_out" && (
        <OptOut ndrId={chat.ndr_id} done={chat.actions.some(({ kind }) => kind === "opt_out")} onSaved={onChange} />
      )}
    </aside>
  );
}

/** Reads the TMS only when asked, because all calls share one rate limit. */
function ShipmentNow({ chat }: { chat: Conversation }) {
  const [live, setLive] = useState<Shipment | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function check() {
    setBusy(true);
    setError("");
    try {
      setLive(await send<Shipment>(`/operations/conversations/${encodeURIComponent(chat.ndr_id)}/shipment`));
    } catch (problem) {
      const code = problem instanceof ApiError ? problem.code : undefined;
      setError(explain(code ?? "tms_unavailable"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title="Shipment in the TMS">
      {live ? (
        <>
          <Facts
            rows={[
              ["Status", live.status],
              ["Next attempt", live.delivery_date ? `${day(live.delivery_date)}, ${live.delivery_slot}` : "None"],
              ["Address", live.address],
              ["Payment", live.payment_mode],
              ...(live.payment_link ? ([["Payment link", live.payment_link]] as [string, string][]) : []),
            ]}
          />
          <p className="mt-2 text-muted">
            Read <DateTime value={live.checked_at} />
          </p>
        </>
      ) : chat.shipment ? (
        <p className="text-muted">
          {chat.shipment.status}, last read <DateTime value={chat.shipment.checked_at} />
        </p>
      ) : (
        <p className="text-muted">Not read yet.</p>
      )}
      {error && (
        <p role="alert" className="mt-2 font-medium text-bad">
          {error}
        </p>
      )}
      <button type="button" disabled={busy} onClick={check} className={`mt-3 ${QUIET_BUTTON}`}>
        {busy ? "Reading…" : "Read it now"}
      </button>
    </Section>
  );
}

function show(key: string, value: string): string {
  if (key === "type") return RESOLUTIONS[value] ?? value;
  if (key === "reason") return INTENTS[value] ?? value;
  return key === "date" ? day(value) : value;
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h2 className="mb-2 font-semibold">{title}</h2>
      {children}
    </section>
  );
}

function Facts({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-x-3 gap-y-1.5">
      {rows.map(([name, value]) => (
        <div key={name} className="contents">
          <dt className="text-muted">{name}</dt>
          <dd className="break-words">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
