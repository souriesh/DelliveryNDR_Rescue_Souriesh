"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ChoiceForm } from "@/app/(console)/cases/[ndrId]/choice-form";
import { CustomerChat } from "@/app/(console)/cases/[ndrId]/customer-chat";
import { OptOut } from "@/app/(console)/cases/[ndrId]/opt-out";
import { CaseStatus } from "@/app/(console)/cases/case-status";
import { DateTime } from "@/components/time";
import { Empty, Tag } from "@/components/ui";
import type { RescueCase } from "@/lib/api";
import { day, explain, OPERATIONS, REASONS, RESOLUTIONS } from "@/lib/labels";
import { useApi } from "@/lib/use-api";

const TONES = { pending: "busy", succeeded: "good", failed: "bad", cancelled: "warn" } as const;
const WORDS = { pending: "Sending", succeeded: "Confirmed", failed: "Failed", cancelled: "Not sent" } as const;

export function CaseView() {
  const { ndrId } = useParams<{ ndrId: string }>();
  const [tick, setTick] = useState(0);
  const { data: item, failed } = useApi<RescueCase>(`/cases/${encodeURIComponent(ndrId)}`, tick);
  const reload = () => setTick((old) => old + 1);

  useEffect(() => {
    const timer = setInterval(() => !document.hidden && setTick((old) => old + 1), 2000);
    return () => clearInterval(timer);
  }, []);

  if (!item) {
    return failed ? (
      <Empty title="This case could not be loaded">Check that a stored NDR has the ID {ndrId}.</Empty>
    ) : (
      <Empty title="Loading case…" />
    );
  }

  return (
    <div className="mt-6 grid items-start gap-x-12 gap-y-10 lg:grid-cols-[3fr_2fr]">
      <div>
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="font-mono text-lg font-semibold">{item.ndr_id}</h2>
          <CaseStatus status={item.status} />
          {item.opted_out && item.status !== "opted_out" && <Tag tone="warn">Opted out of messages</Tag>}
        </div>
        <p className="mt-1 text-sm text-muted">
          {item.brand} · AWB {item.awb} · {REASONS[item.reason_code] ?? item.reason_code}
        </p>
        {item.resolution && (
          <p className="mt-4">
            {RESOLUTIONS[item.resolution]}
            {item.delivery_date && `: ${day(item.delivery_date)}, ${item.delivery_slot}`}
          </p>
        )}
        {item.handoff_reason && (
          <p className="mt-4 rounded-md bg-bad-soft px-4 py-3 text-sm">
            <strong className="font-semibold text-bad">Operations must follow up.</strong>{" "}
            {explain(item.handoff_reason)}
          </p>
        )}
        {item.next_try_at && (
          <p className="mt-4 rounded-md bg-warn-soft px-4 py-3 text-sm">
            <strong className="font-semibold text-warn">The TMS is not answering.</strong> Trying again at{" "}
            <DateTime value={item.next_try_at} />.
          </p>
        )}

        {item.status === "open" && <ChoiceForm ndrId={item.ndr_id} onSaved={reload} />}
        {(item.status === "resolved" || item.status === "writing") && (
          <details className="mt-6">
            <summary className="cursor-pointer text-sm font-medium text-accent-strong">
              The customer wants something else
            </summary>
            <p className="mt-3 text-sm text-muted">
              A different choice is not written to the TMS, because it could book a second delivery. The case
              goes to operations instead.
            </p>
            <ChoiceForm ndrId={item.ndr_id} onSaved={reload} />
          </details>
        )}
      </div>

      <div className="space-y-8 text-sm">
        <CustomerChat ndrId={item.ndr_id} />
        <section>
          <h2 className="font-semibold">TMS writes</h2>
          {item.operations.length === 0 && <p className="mt-2 text-muted">Nothing sent yet.</p>}
          <ol className="mt-2 divide-y divide-line">
            {item.operations.map(({ kind, status }) => (
              <li key={kind} className="flex items-center justify-between py-2">
                {OPERATIONS[kind] ?? kind}
                <Tag tone={TONES[status as keyof typeof TONES]}>{WORDS[status as keyof typeof WORDS]}</Tag>
              </li>
            ))}
          </ol>
        </section>
        {item.history.length > 0 && (
          <section>
            <h2 className="font-semibold">History</h2>
            <ol className="mt-2 divide-y divide-line">
              {item.history.map((event, index) => (
                <li key={index} className="flex justify-between gap-4 py-2">
                  <span>{describe(event)}</span>
                  <span className="text-muted">
                    <DateTime value={event.at} />
                  </span>
                </li>
              ))}
            </ol>
          </section>
        )}
        <OptOut ndrId={item.ndr_id} done={item.operations.some(({ kind }) => kind === "opt_out")} onSaved={reload} />
      </div>
    </div>
  );
}

function describe({ event, detail }: RescueCase["history"][number]): string {
  const operation = OPERATIONS[detail.operation] ?? detail.operation;
  switch (event) {
    case "resolution_chosen":
      return `Choice recorded: ${RESOLUTIONS[detail.type] ?? detail.type}`;
    case "change_requested":
      return `Asked for a change: ${RESOLUTIONS[detail.type] ?? detail.type}`;
    case "opt_out_requested":
      return "Customer said STOP";
    case "tms_confirmed":
      return `TMS confirmed: ${operation}${detail.how === "already_in_tms" ? " (was already in place)" : ""}`;
    case "tms_write_failed":
      return `TMS write failed: ${operation} (${detail.code})`;
    case "handed_to_operations":
      return "Handed to operations";
  }
  return event;
}
