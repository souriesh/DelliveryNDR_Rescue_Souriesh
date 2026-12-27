"use client";

import Link from "next/link";
import { CaseStatus } from "@/app/(console)/cases/case-status";
import { DateTime } from "@/components/time";
import { Empty, Table, LINK } from "@/components/ui";
import type { CaseList } from "@/lib/api";
import { day, explain, REASONS, RESOLUTIONS } from "@/lib/labels";
import { useLive } from "@/lib/use-api";

const LIMIT = 100;

const COLUMNS = [
  { name: "NDR ID" },
  { name: "Brand" },
  { name: "Failed because" },
  { name: "Customer's choice" },
  { name: "Status" },
  { name: "Updated" },
];

export function CaseTable() {
  const { data, failed } = useLive<CaseList>(`/cases?limit=${LIMIT}`, "chats");

  if (!data) return <Empty title={failed ? "Cases could not be loaded" : "Loading cases…"} />;
  if (data.total === 0) {
    return <Empty title="No cases yet">Open any NDR and record what the customer wants.</Empty>;
  }
  return (
    <>
      <Table label="Rescue cases" columns={COLUMNS}>
        {data.items.map((item) => (
          <tr key={item.ndr_id}>
            <td className="font-mono">
              <Link href={`/cases/view?ndr=${encodeURIComponent(item.ndr_id)}`} className={LINK}>
                {item.ndr_id}
              </Link>
            </td>
            <td className="whitespace-nowrap">{item.brand}</td>
            <td className="whitespace-nowrap">{REASONS[item.reason_code] ?? item.reason_code}</td>
            <td className="whitespace-nowrap">
              {item.resolution ? RESOLUTIONS[item.resolution] : <span className="text-muted">None</span>}
              {item.delivery_date && (
                <div className="text-muted">
                  {day(item.delivery_date)}, {item.delivery_slot}
                </div>
              )}
            </td>
            <td>
              <CaseStatus status={item.status} />
              {item.handoff_reason && <div className="mt-1 text-muted">{explain(item.handoff_reason)}</div>}
            </td>
            <td>{item.updated_at && <DateTime value={item.updated_at} />}</td>
          </tr>
        ))}
      </Table>
      {data.total > LIMIT && (
        <p className="mt-3 text-sm text-muted">
          Showing the latest {LIMIT} of {data.total.toLocaleString("en-IN")}.
        </p>
      )}
    </>
  );
}
