import { Tag } from "@/components/ui";
import type { ConversationSummary } from "@/lib/api";
import { day, RESOLUTIONS } from "@/lib/labels";

const AGENTS = {
  assistant: { label: "Assistant", tone: "busy" },
  waiting: { label: "Needs a person", tone: "bad" },
  operator: { label: "Operator", tone: "human" },
  off: { label: "Finished", tone: "plain" },
} as const;

export const STATUSES = { open: "Open", completed: "Completed", opted_out: "Opted out" } as const;
export const AGENT_LABELS = AGENTS;

/** Who answers the customer now. */
export function AgentTag({ chat }: { chat: ConversationSummary }) {
  const { label, tone } = AGENTS[chat.agent];
  return <Tag tone={tone}>{chat.agent === "operator" && chat.owner ? chat.owner : label}</Tag>;
}

const RESULTS = {
  open: { label: "None yet", tone: "plain" },
  opted_out: { label: "None, opted out", tone: "plain" },
  writing: { label: "Requested", tone: "busy" },
  resolved: { label: "Confirmed by TMS", tone: "good" },
  operations: { label: "Not settled", tone: "warn" },
} as const;

/** Requested means saved here. Only the TMS can make it confirmed. */
export function ResolutionStatus({ chat }: { chat: ConversationSummary }) {
  const { label, tone } = RESULTS[chat.case_status];
  return (
    <>
      <Tag tone={tone}>{label}</Tag>
      {chat.resolution && (
        <div className="mt-1 text-muted">
          {RESOLUTIONS[chat.resolution] ?? chat.resolution}
          {chat.delivery_date && `, ${day(chat.delivery_date)} ${chat.delivery_slot}`}
        </div>
      )}
    </>
  );
}
