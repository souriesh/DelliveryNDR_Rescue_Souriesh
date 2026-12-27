"use client";

import Link from "next/link";
import { AGENT_LABELS, AgentTag, ResolutionStatus } from "@/app/(console)/conversations/chat-status";
import { useChats } from "@/app/(console)/conversations/use-chats";
import { Filter, SearchBox } from "@/components/filters";
import { RelativeTime } from "@/components/time";
import { Empty, FILTER_BAR, LINK, QUIET_BUTTON, Table } from "@/components/ui";
import { explain, REASONS } from "@/lib/labels";

const COLUMNS = [
  { name: "Customer" },
  { name: "AWB" },
  { name: "Failed because" },
  { name: "Answering" },
  { name: "Resolution" },
  { name: "Last message" },
];
const SENDERS = { customer: "Customer", bot: "Assistant", operator: "Staff" };

export function ConversationTable() {
  const { data, failed, loading, page, pages, filtered, value, change, clear, chatAddress } = useChats(25);
  if (!data) return <Empty title={failed ? "Conversations could not be loaded" : "Loading conversations…"} />;

  return (
    <>
      <div className={FILTER_BAR}>
        <SearchBox label="AWB" key={value("awb")} value={value("awb")} onSearch={(awb) => change({ awb })} />
        <Filter
          label="Brand"
          value={value("brand")}
          onChange={(brand) => change({ brand })}
          options={data.brands.map((brand) => [brand, brand])}
        />
        <Filter
          label="Answering"
          value={value("agent")}
          onChange={(agent) => change({ agent })}
          options={Object.entries(AGENT_LABELS).map(([agent, { label }]) => [agent, label])}
        />
        <button type="button" disabled={!filtered} onClick={clear} className={`${QUIET_BUTTON} max-xl:col-span-2 ${filtered ? "" : "max-xl:hidden"}`}>
          Clear
        </button>
      </div>

      {failed && (
        <p role="alert" className="mt-4 text-sm font-medium text-bad">
          This list could not be refreshed, so it may be out of date.
        </p>
      )}
      {data.items.length === 0 ? (
        <Empty title={filtered ? "No conversation matches these filters" : "No conversations yet"}>
          {filtered
            ? "Clear a filter to see more."
            : "A chat opens by itself for every delivery that failed in the last 6 hours. You can also open one from any failed delivery."}
        </Empty>
      ) : (
        <Table label="Conversations" columns={COLUMNS} dimmed={loading}>
          {data.items.map((chat) => (
            <tr key={chat.ndr_id}>
              <td className="whitespace-nowrap">
                <Link href={chatAddress(chat.ndr_id)} className={LINK}>
                  {chat.customer_name || "No name"}
                </Link>
                <div className="text-muted">{chat.brand}</div>
              </td>
              <td className="font-mono">{chat.awb}</td>
              <td className="whitespace-nowrap">{REASONS[chat.reason_code] ?? chat.reason_code}</td>
              <td>
                <AgentTag chat={chat} />
                {chat.needs_person && chat.handoff_reason && (
                  <div className="mt-1 min-w-44 text-muted">{explain(chat.handoff_reason)}</div>
                )}
              </td>
              <td className="whitespace-nowrap">
                <ResolutionStatus chat={chat} />
              </td>
              <td>
                <p className="line-clamp-1 max-w-72 min-w-44 break-all">{chat.last_message}</p>
                <div className="text-muted">
                  {SENDERS[chat.last_sender]}, <RelativeTime value={chat.last_message_at} />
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
          <button type="button" className={QUIET_BUTTON} disabled={page <= 1} onClick={() => change({ page: String(Math.min(page - 1, pages)) })}>
            Previous
          </button>
          <button type="button" className={QUIET_BUTTON} disabled={page >= pages} onClick={() => change({ page: String(page + 1) })}>
            Next
          </button>
        </div>
      </nav>
    </>
  );
}
