"use client";

import { useStatus } from "@/components/status";
import { DateTime } from "@/components/time";
import { Empty, Table, Tag } from "@/components/ui";
import type { QuarantinedRecord } from "@/lib/api";
import { useApi } from "@/lib/use-api";

const LIMIT = 100;

const COLUMNS = [
  { name: "NDR ID" },
  { name: "AWB" },
  { name: "Problems" },
  { name: "State" },
  { name: "Times seen", right: true },
  { name: "First seen" },
  { name: "Last seen" },
];

export function QuarantineTable() {
  const { status } = useStatus();
  const run = status?.recent_runs[0];
  const { data, failed } = useApi<QuarantinedRecord[]>(
    `/ndrs/quarantine?limit=${LIMIT}`,
    `${run?.id} ${run?.status} ${status?.quarantined}`, // reload after each run
  );

  if (!data) return <Empty title={failed ? "Quarantine could not be loaded" : "Loading quarantine…"} />;
  if (data.length === 0) {
    return <Empty title="Nothing in quarantine">Every record read so far passed validation.</Empty>;
  }

  return (
    <>
      <Table label="Quarantined records" columns={COLUMNS}>
        {data.map((record, index) => (
          <tr key={index}>
            <td className="font-mono">{record.ndr_id ?? <Missing />}</td>
            <td className="font-mono">{record.awb ?? <Missing />}</td>
            <td>
              <ul className="space-y-1 font-mono">
                {record.reasons.map((reason) => (
                  <li key={reason}>{reason}</li>
                ))}
              </ul>
            </td>
            <td>
              <Tag tone={record.resolved_at ? "good" : "warn"}>{record.resolved_at ? "Resolved" : "Open"}</Tag>
            </td>
            <td className="text-right tabular-nums">{record.times_seen}</td>
            <td>
              <DateTime value={record.first_seen_at} />
            </td>
            <td>
              <DateTime value={record.last_seen_at} />
            </td>
          </tr>
        ))}
      </Table>
      {data.length === LIMIT && <p className="mt-3 text-sm text-muted">Showing the first {LIMIT} records.</p>}
    </>
  );
}

function Missing() {
  return <span className="font-sans text-muted">Not usable</span>;
}
