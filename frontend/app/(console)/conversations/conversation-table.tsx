"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { AGENT_LABELS, AgentTag, ResolutionStatus, STATUSES } from "@/app/(console)/conversations/chat-status";
import { DateTime, RelativeTime } from "@/components/time";
import { Empty, FIELD, QUIET_BUTTON, Table, Tag } from "@/components/ui";
import type { ConversationList } from "@/lib/api";
import { explain, REASONS } from "@/lib/labels";
import { useLive } from "@/lib/use-api";

const PAGE_SIZE = 25;

const COLUMNS = [
  { name: "Customer" },
  { name: "AWB" },
  { name: "Failed because" },
  { name: "Answering" },
  { name: "Conversation" },
  { name: "Resolution" },
  { name: "Last message" },
];

export function ConversationTable() {
  const router = useRouter();
  const query = useSearchParams();
  const requested = Number(query.get("page"));
  const page = Number.isInteger(requested) && requested > 0 ? requested : 1;

  const wanted = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String((page - 1) * PAGE_SIZE) });
  for (const name of ["awb", "brand", "status", "agent"]) {
    const value = query.get(name);
    if (value) wanted.set(name, value);
  }
  const { data, failed, loading } = useLive<ConversationList>(`/operations/conversations?${wanted}`, 4000);

  /** Filters live in the address, so a filtered list can be shared and survives a reload. */
  function change(name: string, value: string) {
    const next = new URLSearchParams(query);
    if (value) next.set(name, value);
    else next.delete(name);
    if (name !== "page") next.delete("page");
    router.replace(`/conversations${next.size ? `?${next}` : ""}`, { scroll: false });
  }

  if (!data) return <Empty title={failed ? "Conversations could not be loaded" : "Loading conversations…"} />;

  const filtered = ["awb", "brand", "status", "agent"].some((name) => query.get(name));
  const pages = Math.max(1, Math.ceil(data.total / PAGE_SIZE));
  return (
    <>
      <div className="mt-6 grid gap-3 text-sm sm:grid-cols-2 xl:grid-cols-[2fr_1fr_1fr_1fr_auto] xl:items-end">
        <SearchBox key={query.get("awb") ?? ""} value={query.get("awb") ?? ""} onSearch={(value) => change("awb", value)} />
        <Filter
          label="Brand"
          value={query.get("brand")}
          onChange={(value) => change("brand", value)}
          options={data.brands.map((brand) => [brand, brand])}
        />
        <Filter
          label="Answering"
          value={query.get("agent")}
          onChange={(value) => change("agent", value)}
          options={Object.entries(AGENT_LABELS).map(([value, { label }]) => [value, label])}
        />
        <Filter
          label="Conversation"
          value={query.get("status")}
          onChange={(value) => change("status", value)}
          options={Object.entries(STATUSES)}
        />
        <button
          type="button"
          disabled={!filtered}
          onClick={() => router.replace("/conversations", { scroll: false })}
          className={QUIET_BUTTON}
        >
          Clear
        </button>
      </div>

      {failed && (
        <p role="alert" className="mt-4 text-sm font-medium text-bad">
          This list could not be refreshed, so it may be out of date.
        </p>
      )}
      {data.items.length === 0 ? (
        <Empty title={filtered ? "No conversation matches these filters" : "No conversations on this page"}>
          {filtered
            ? "Clear a filter to see more."
            : "A chat opens by itself for every delivery that failed in the last 6 hours. You can also open one from any NDR."}
        </Empty>
      ) : (
        <Table label="Conversations" columns={COLUMNS} dimmed={loading}>
          {data.items.map((chat) => (
            <tr key={chat.ndr_id} className={chat.needs_person ? "bg-bad-soft/40" : undefined}>
              <td>
                <Link
                  href={`/conversations/${chat.ndr_id}`}
                  className="font-medium whitespace-nowrap text-accent-strong underline underline-offset-2"
                >
                  {chat.customer_name || "No name"}
                </Link>
                <div className="whitespace-nowrap text-muted">{chat.brand}</div>
              </td>
              <td className="font-mono">{chat.awb}</td>
              <td className="whitespace-nowrap">{REASONS[chat.reason_code] ?? chat.reason_code}</td>
              <td>
                <AgentTag chat={chat} />
                {chat.needs_person && chat.handoff_reason && (
                  <div className="mt-1 min-w-44 text-muted">{explain(chat.handoff_reason)}</div>
                )}
              </td>
              <td>
                <Tag tone={chat.status === "open" ? "busy" : chat.status === "completed" ? "good" : "plain"}>
                  {STATUSES[chat.status]}
                </Tag>
              </td>
              <td className="whitespace-nowrap">
                <ResolutionStatus chat={chat} />
              </td>
              <td>
                <p className="line-clamp-1 max-w-64 min-w-40 break-all">{chat.last_message}</p>
                <div className="text-muted">
                  {chat.last_sender === "customer" ? "Customer, " : ""}
                  <RelativeTime value={chat.last_message_at} /> · <DateTime value={chat.last_message_at} />
                </div>
              </td>
            </tr>
          ))}
        </Table>
      )}

      <nav aria-label="Pages" className="mt-4 flex items-center justify-between gap-3 text-sm">
        <p className="text-muted tabular-nums">
          {data.total.toLocaleString("en-IN")} {data.total === 1 ? "conversation" : "conversations"}, page {page} of {pages}
        </p>
        <div className="flex gap-2">
          <button type="button" className={QUIET_BUTTON} disabled={page <= 1} onClick={() => change("page", String(Math.min(page - 1, pages)))}>
            Previous
          </button>
          <button type="button" className={QUIET_BUTTON} disabled={page >= pages} onClick={() => change("page", String(page + 1))}>
            Next
          </button>
        </div>
      </nav>
    </>
  );
}

/** Searches a moment after the typing stops. */
function SearchBox({ value, onSearch }: { value: string; onSearch: (value: string) => void }) {
  const [text, setText] = useState(value);
  useEffect(() => {
    if (text.trim() === value) return;
    const timer = setTimeout(() => onSearch(text.trim()), 400);
    return () => clearTimeout(timer);
  });
  return (
    <label>
      AWB
      <input
        type="search"
        value={text}
        maxLength={64}
        autoFocus={!!value}
        onChange={(event) => setText(event.target.value)}
        placeholder="All or part of the number"
        className={`mt-1 ${FIELD}`}
      />
    </label>
  );
}

function Filter({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string | null;
  options: [string, string][];
  onChange: (value: string) => void;
}) {
  return (
    <label>
      {label}
      <select value={value ?? ""} onChange={(event) => onChange(event.target.value)} className={`mt-1 ${FIELD}`}>
        <option value="">All</option>
        {options.map(([option, text]) => (
          <option key={option} value={option}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
}
