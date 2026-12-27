"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Filter, SearchBox } from "@/components/filters";
import { useStatus } from "@/components/status";
import { DateTime, RelativeTime } from "@/components/time";
import { Empty, FILTER_BAR, QUIET_BUTTON, Table, Tag, LINK } from "@/components/ui";
import type { NdrList } from "@/lib/api";
import { LANGUAGES, REASONS } from "@/lib/labels";
import { useApi } from "@/lib/use-api";

const PAGE_SIZE = 50;

const FILTERS = ["search", "brand", "reason"];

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
  const router = useRouter();
  const query = useSearchParams();
  const requested = Number(query.get("page"));
  const page = Number.isInteger(requested) && requested > 0 ? requested : 1;
  const { status } = useStatus();
  const wanted = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String((page - 1) * PAGE_SIZE) });
  for (const name of FILTERS) {
    const value = query.get(name);
    if (value) wanted.set(name, value);
  }
  const { data, failed, loading } = useApi<NdrList>(
    `/ndrs?${wanted}`,
    status?.ndrs, // reload when the stored total changes
  );

  if (!data) return <Empty title={failed ? "NDRs could not be loaded" : "Loading NDRs…"} />;
  const filtered = FILTERS.some((name) => query.get(name));
  if (data.total === 0 && !filtered) {
    return <Empty title="No NDRs stored yet">They appear here as the first scan reads them.</Empty>;
  }

  /** Filters live in the address, so a filtered list can be shared and survives a reload. */
  function address(changes: Record<string, string>): string {
    const next = new URLSearchParams(query);
    if (!("page" in changes)) next.delete("page");
    for (const [name, value] of Object.entries(changes)) {
      if (value) next.set(name, value);
      else next.delete(name);
    }
    return `/ndrs${next.size ? `?${next}` : ""}`;
  }
  const change = (name: string, value: string) => router.replace(address({ [name]: value }), { scroll: false });

  const pages = Math.max(1, Math.ceil(data.total / PAGE_SIZE));
  const first = (page - 1) * PAGE_SIZE + 1;
  const last = first + data.items.length - 1;
  let range = `Page ${page} is past the end`;
  if (loading) range = "Loading…";
  else if (data.items.length) range = `${format(first)} to ${format(last)} of ${format(data.total)}`;

  return (
    <>
      <div className={FILTER_BAR}>
        <SearchBox
          label="AWB or NDR ID"
          key={query.get("search") ?? ""}
          value={query.get("search") ?? ""}
          onSearch={(value) => change("search", value)}
        />
        <Filter
          label="Brand"
          value={query.get("brand")}
          onChange={(value) => change("brand", value)}
          options={data.brands.map((brand) => [brand, brand])}
        />
        <Filter
          label="Reason"
          value={query.get("reason")}
          onChange={(value) => change("reason", value)}
          options={data.reasons.map((reason) => [reason, REASONS[reason] ?? reason])}
        />
        <button
          type="button"
          disabled={!filtered}
          onClick={() => router.replace("/ndrs", { scroll: false })}
          className={`${QUIET_BUTTON} max-xl:col-span-2 ${filtered ? "" : "max-xl:hidden"}`}
        >
          Clear
        </button>
      </div>
      {data.total === 0 ? (
        <Empty title="No failed delivery matches these filters">Clear a filter to see more.</Empty>
      ) : (
        <Table label="Stored NDRs" columns={COLUMNS} dimmed={loading}>
          {data.items.map((ndr) => (
            <tr key={ndr.ndr_id}>
              <td>
                <DateTime value={ndr.attempted_at} />
                <div className="text-muted">
                  <RelativeTime value={ndr.attempted_at} />
                </div>
              </td>
              <td className="font-mono">
                <Link href={`/cases/view?ndr=${encodeURIComponent(ndr.ndr_id)}`} className={LINK}>
                  {ndr.ndr_id}
                </Link>
              </td>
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
      )}
      <nav aria-label="Pages" className="mt-4 flex flex-wrap items-center justify-between gap-3 text-sm">
        <p className="text-muted tabular-nums">
          {range}
        </p>
        <div className="flex gap-2">
          <PageLink href={address({ page: "" })} label="First" disabled={page === 1} />
          <PageLink href={address({ page: String(Math.min(page - 1, pages)) })} label="Previous" disabled={page === 1} />
          <PageLink href={address({ page: String(page + 1) })} label="Next" disabled={page >= pages} />
          <PageLink href={address({ page: String(pages) })} label="Last" disabled={page >= pages} />
        </div>
      </nav>
    </>
  );
}

function format(value: number): string {
  return value.toLocaleString("en-IN");
}

function PageLink({ href, label, disabled }: { href: string; label: string; disabled: boolean }) {
  if (disabled) return <span className={`${QUIET_BUTTON} opacity-50`}>{label}</span>;
  return (
    <Link href={href} className={`${QUIET_BUTTON} hover:bg-soft`}>
      {label}
    </Link>
  );
}
