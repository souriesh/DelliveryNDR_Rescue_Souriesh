import { Tag } from "@/components/ui";
import type { CaseSummary } from "@/lib/api";

const STATUSES = {
  open: { label: "Open", tone: "warn" },
  writing: { label: "Writing to TMS", tone: "busy" },
  resolved: { label: "Confirmed by TMS", tone: "good" },
  operations: { label: "With operations", tone: "bad" },
  opted_out: { label: "Opted out", tone: "warn" },
} as const;

export function CaseStatus({ status }: { status: CaseSummary["status"] }) {
  return <Tag tone={STATUSES[status].tone}>{STATUSES[status].label}</Tag>;
}
