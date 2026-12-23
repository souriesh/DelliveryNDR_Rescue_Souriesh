"use client";

import { useStatus } from "@/components/status";
import { DateTime } from "@/components/time";
import { Empty, Table, Tag } from "@/components/ui";
import type { Run } from "@/lib/api";

const COLUMNS = [
  { name: "Started" },
  { name: "Type" },
  { name: "Result" },
  { name: "Took", right: true },
  { name: "Pages", right: true },
  { name: "Read", right: true },
  { name: "New", right: true },
  { name: "Already stored", right: true },
  { name: "Quarantined", right: true },
];

const RESULTS: Record<string, { label: string; tone: "good" | "warn" | "bad" | "busy" }> = {
  running: { label: "Running", tone: "busy" },
  completed: { label: "Completed", tone: "good" },
  interrupted: { label: "Interrupted", tone: "warn" },
  failed: { label: "Failed", tone: "bad" },
};

export function Runs() {
  const { status, problem } = useStatus();
  if (!status) return <Empty title={problem ? "Runs could not be loaded" : "Loading runs…"} />;

  return (
    <>
      <dl className="mt-6 flex flex-wrap gap-x-12 gap-y-4">
        <Figure label="NDRs stored" value={status.ndrs} />
        <Figure label="In quarantine" value={status.quarantined} />
      </dl>
      {status.recent_runs.length === 0 ? (
        <Empty title="No runs yet">The first scan starts when the backend starts.</Empty>
      ) : (
        <Table label="Latest 10 runs" columns={COLUMNS} dimmed={!!problem}>
          {status.recent_runs.map((run) => (
            <RunRow key={run.id} run={run} />
          ))}
        </Table>
      )}
      <p className="mt-3 text-sm text-muted">Latest 10 runs. This table updates by itself.</p>
    </>
  );
}

function Figure({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex flex-col-reverse">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="text-4xl font-semibold tracking-tight tabular-nums">{value.toLocaleString("en-IN")}</dd>
    </div>
  );
}

function RunRow({ run }: { run: Run }) {
  const result = RESULTS[run.status] ?? { label: run.status, tone: "warn" as const };
  return (
    <tr className="[&_td]:tabular-nums">
      <td>
        <DateTime value={run.started_at} />
      </td>
      <td className="whitespace-nowrap">{run.kind === "full" ? "Full scan" : "Quick check"}</td>
      <td>
        <Tag tone={result.tone}>{result.label}</Tag>
        {run.error && <div className="mt-1 min-w-48 text-bad">{run.error}</div>}
      </td>
      <td className="text-right whitespace-nowrap">{duration(run)}</td>
      {[run.pages, run.fetched].map((value, index) => (
        <td key={index} className="text-right">
          {value.toLocaleString("en-IN")}
        </td>
      ))}
      <td className={`text-right ${run.accepted ? "font-semibold" : "text-muted"}`}>
        {run.accepted.toLocaleString("en-IN")}
      </td>
      <td className="text-right">{run.duplicate.toLocaleString("en-IN")}</td>
      <td className={`text-right ${run.quarantined ? "font-semibold text-warn" : "text-muted"}`}>
        {run.quarantined.toLocaleString("en-IN")}
      </td>
    </tr>
  );
}

function duration(run: Run): string {
  // An interrupted run is only closed at the next start, so its end time means nothing.
  if (!run.finished_at || run.status === "interrupted") return "–";
  const seconds = Math.round((Date.parse(run.finished_at) - Date.parse(run.started_at)) / 1000);
  if (seconds < 1) return "<1s";
  return seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}
