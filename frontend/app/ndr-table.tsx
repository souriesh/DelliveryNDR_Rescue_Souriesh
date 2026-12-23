"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useStatus } from "@/components/status";
import { DateTime, RelativeTime } from "@/components/time";
import { Empty, Table, Tag } from "@/components/ui";
import type { NdrList } from "@/lib/api";
import { useApi } from "@/lib/use-api";

const PAGE_SIZE = 50;

const REASONS: Record<string, string> = {
  CUSTOMER_NOT_REACHABLE: "Customer not reachable",
  ADDRESS_ISSUE: "Address issue",
  FUTURE_DELIVERY_REQUESTED: "Asked for later delivery",
  CUSTOMER_REFUSED: "Customer refused",
  COD_NOT_READY: "Cash not ready",
};

const LANGUAGES: Record<string, string> = { en: "English", hi: "Hindi", hinglish: "Hinglish", ta: "Tamil" };

const COLUMNS = [
  { name: "Attempted" },
  { name: "NDR ID" },
  { name: "AWB" },
  { name: "Brand" },
  { name: "Reason" },
  { name: "Attempt", right: true },
  { name: "Language" },
  { name: "Stored" },
];

export function NdrTable() {
  const requested = Number(useSearchParams().get("page"));
  const page = Number.isInteger(requested) && requested > 0 ? requested : 1;
  const { status } = useStatus();
  const { data, failed, loading } = useApi<NdrList>(
    `/ndrs?limit=${PAGE_SIZE}&offset=${(page - 1) * PAGE_SIZE}`,
    status?.ndrs, // reload when the stored total changes
  );

  if (!data) return <Empty title={failed ? "NDRs could not be loaded" : "Loading NDRs…"} />;
  if (data.total === 0) {
    return <Empty title="No NDRs stored yet">They appear here as the first scan reads them.</Empty>;
  }

  const pages = Math.ceil(data.total / PAGE_SIZE);
  const first = (page - 1) * PAGE_SIZE + 1;
  const last = first + data.items.length - 1;
  let range = `Page ${page} is past the end`;
  if (loading) range = "Loading…";
  else if (data.items.length) range = `${format(first)} to ${format(last)} of ${format(data.total)}`;

  return (
    <>
      <Table label="Stored NDRs" columns={COLUMNS} dimmed={loading}>
        {data.items.map((ndr) => (
          <tr key={ndr.ndr_id}>
            <td>
              <DateTime value={ndr.attempted_at} />
              <div className="text-muted">
                <RelativeTime value={ndr.attempted_at} />
              </div>
            </td>
            <td className="font-mono">{ndr.ndr_id}</td>
            <td className="font-mono">{ndr.awb}</td>
            <td className="whitespace-nowrap">{ndr.brand}</td>
            <td className="whitespace-nowrap">
              {REASONS[ndr.reason_code] ?? ndr.reason_code}
              {ndr.warnings.map((warning) => (
                <div key={warning} className="mt-1">
                  <Tag tone="warn">{warning.replaceAll("_", " ")}</Tag>
                </div>
              ))}
            </td>
            <td className="text-right tabular-nums">{ndr.attempt_no}</td>
            <td>
              {ndr.preferred_language ? (
                (LANGUAGES[ndr.preferred_language] ?? ndr.preferred_language)
              ) : (
                <span className="text-muted">Not given</span>
              )}
            </td>
            <td>
              <DateTime value={ndr.received_at} />
            </td>
          </tr>
        ))}
      </Table>
      <nav aria-label="Pages" className="mt-4 flex flex-wrap items-center justify-between gap-3 text-sm">
        <p className="text-muted tabular-nums">
          {range}
        </p>
        <div className="flex gap-2">
          <PageLink to={1} label="First" disabled={page === 1} />
          <PageLink to={Math.min(page - 1, pages)} label="Previous" disabled={page === 1} />
          <PageLink to={page + 1} label="Next" disabled={page >= pages} />
          <PageLink to={pages} label="Last" disabled={page === pages} />
        </div>
      </nav>
    </>
  );
}

function format(value: number): string {
  return value.toLocaleString("en-IN");
}

function PageLink({ to, label, disabled }: { to: number; label: string; disabled: boolean }) {
  const style = "rounded-md border border-line px-3 py-2";
  if (disabled) return <span className={`${style} text-muted opacity-50`}>{label}</span>;
  return (
    <Link href={to === 1 ? "/" : `/?page=${to}`} className={`${style} bg-surface hover:border-accent`}>
      {label}
    </Link>
  );
}
