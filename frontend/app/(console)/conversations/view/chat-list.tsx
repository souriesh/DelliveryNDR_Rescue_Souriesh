"use client";

import Link from "next/link";
import { AGENT_LABELS, AgentTag } from "@/app/(console)/conversations/chat-status";
import { useChats } from "@/app/(console)/conversations/use-chats";
import { Avatar } from "@/components/avatar";
import { Filter, SearchBox } from "@/components/filters";
import { Icon } from "@/components/icons";
import { RelativeTime } from "@/components/time";
import { Empty } from "@/components/ui";
import type { ConversationSummary } from "@/lib/api";
import { explain, REASONS } from "@/lib/labels";

const SENDERS = { customer: "", bot: "Assistant: ", operator: "Staff: " };

/** The other chats, beside the open one. */
export function ChatList({ current }: { current: string }) {
  const { data, failed, loading, page, pages, filtered, value, change, chatAddress } = useChats(30);
  return (
    <>
      <div className="space-y-2 border-b border-line p-3">
        <SearchBox bare label="Search by AWB" key={value("awb")} value={value("awb")} onSearch={(awb) => change({ awb })} />
        <div className="grid grid-cols-2 gap-2">
          <Filter
            bare
            label="Answered by"
            value={value("agent")}
            onChange={(agent) => change({ agent })}
            options={Object.entries(AGENT_LABELS).map(([agent, { label }]) => [agent, label])}
          />
          <Filter
            bare
            label="All brands"
            value={value("brand")}
            onChange={(brand) => change({ brand })}
            options={(data?.brands ?? []).map((brand) => [brand, brand])}
          />
        </div>
      </div>

      {failed && data && (
        <p role="alert" className="px-3 py-2 text-sm font-medium text-bad">
          This list could not be refreshed, so it may be out of date.
        </p>
      )}
      <div className={`min-h-0 flex-1 overflow-y-auto ${loading && data ? "opacity-60" : ""}`}>
        {!data && <Empty title={failed ? "Chats could not be loaded" : "Loading chats…"} />}
        {data?.items.length === 0 && <Empty title="No chats here">{filtered && "Change the filters to see more."}</Empty>}
        <ul className="divide-y divide-line">
          {data?.items.map((chat) => (
            <li key={chat.ndr_id}>
              <Row chat={chat} href={chatAddress(chat.ndr_id)} current={chat.ndr_id === current} />
            </li>
          ))}
        </ul>
        {pages > 1 && (
          <nav aria-label="Pages" className="flex items-center justify-between border-t border-line px-3 py-2 text-sm text-muted">
            <Turn label="Previous page" disabled={page <= 1} onClick={() => change({ page: String(page - 1) })} />
            <span className="tabular-nums">
              Page {page} of {pages}
            </span>
            <Turn next label="Next page" disabled={page >= pages} onClick={() => change({ page: String(page + 1) })} />
          </nav>
        )}
      </div>
    </>
  );
}

function Row({ chat, href, current }: { chat: ConversationSummary; href: string; current: boolean }) {
  const waiting = chat.needs_person;
  return (
    <Link
      href={href}
      aria-current={current ? "page" : undefined}
      className="flex gap-3 px-3 py-3 text-sm -outline-offset-2 hover:bg-side aria-[current]:bg-accent-soft"
    >
      <Avatar name={chat.customer_name || "?"} />
      <span className="min-w-0 flex-1">
        <span className="flex items-baseline justify-between gap-2">
          <span className="truncate font-semibold">{chat.customer_name || "No name"}</span>
          <span className="shrink-0 text-xs text-muted">
            <RelativeTime short value={chat.last_message_at} />
          </span>
        </span>
        <span className="block truncate text-muted">
          {SENDERS[chat.last_sender]}
          {chat.last_message}
        </span>
        <span className="mt-1 flex items-center gap-2 text-xs text-muted">
          <AgentTag chat={chat} />
          <span className="truncate">
            {waiting && chat.handoff_reason ? explain(chat.handoff_reason) : (REASONS[chat.reason_code] ?? chat.reason_code)}
          </span>
        </span>
      </span>
    </Link>
  );
}

function Turn({ label, next, disabled, onClick }: { label: string; next?: boolean; disabled: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      aria-label={label}
      disabled={disabled}
      onClick={onClick}
      className="rounded p-1.5 text-foreground enabled:hover:bg-soft disabled:opacity-30"
    >
      <Icon name="back" className={`size-5 ${next ? "rotate-180" : ""}`} />
    </button>
  );
}
