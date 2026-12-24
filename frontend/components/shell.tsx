"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useState } from "react";
import { type ConversationList, send } from "@/lib/api";
import { useOperatorName } from "@/lib/operator";
import { useLive } from "@/lib/use-api";
import { ProblemNotice } from "@/components/problem";
import { NameForm } from "@/components/name-form";
import { useStatus } from "@/components/status";
import { RelativeTime } from "@/components/time";

const PAGES = [
  { href: "/", label: "Overview" },
  { href: "/conversations", label: "Conversations" },
  { href: "/cases", label: "Cases" },
  { href: "/ndrs", label: "Failed deliveries" },
  { href: "/ingestion", label: "Ingestion" },
  { href: "/quarantine", label: "Quarantine" },
];

/** The frame around every staff screen: navigation on the left, live status on top. */
export function Shell({ children }: { children: React.ReactNode }) {
  const { problem } = useStatus();
  return (
    <div className="flex min-h-dvh flex-col lg:flex-row">
      <aside className="flex shrink-0 flex-col bg-band text-band-ink lg:sticky lg:top-0 lg:h-dvh lg:w-60">
        <div className="flex items-baseline justify-between px-5 pt-4 lg:block lg:pt-6">
          <p className="text-lg font-semibold tracking-tight">NDR Rescue</p>
          <p className="text-sm text-band-muted">Dellivery operations</p>
        </div>
        <Suspense fallback={<Nav pathname={null} />}>
          <CurrentNav />
        </Suspense>
        <Person />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex flex-wrap items-center justify-end gap-x-4 gap-y-2 border-b border-line bg-surface px-4 py-2.5 sm:px-8">
          <Activity />
          <CheckNow />
        </div>
        {problem && <ProblemNotice problem={problem} />}
        {children}
      </div>
    </div>
  );
}

/** The path of a dynamic page is only known in the browser, hence the Suspense around this. */
function CurrentNav() {
  return <Nav pathname={usePathname()} />;
}

function Nav({ pathname }: { pathname: string | null }) {
  const { status } = useStatus();
  const { data } = useLive<ConversationList>("/operations/conversations?limit=1", 10000);
  const badges: Record<string, number | undefined> = {
    "/conversations": data?.waiting,
    "/quarantine": status?.quarantined,
  };
  return (
    <nav aria-label="Main" className="flex gap-1 overflow-x-auto px-3 py-3 lg:flex-col lg:py-5">
      {PAGES.map(({ href, label }) => (
        <Link
          key={href}
          href={href}
          aria-current={pathname === href || (href !== "/" && pathname?.startsWith(`${href}/`)) ? "page" : undefined}
          className="flex items-center justify-between gap-2 rounded-md px-3 py-2 text-sm whitespace-nowrap text-band-muted hover:text-band-ink aria-[current]:bg-white/12 aria-[current]:font-medium aria-[current]:text-band-ink"
        >
          {label}
          {!!badges[href] && (
            <span className="rounded bg-warn-soft px-1.5 py-0.5 text-xs font-medium text-warn">
              {badges[href]}
              <span className="sr-only">{href === "/quarantine" ? " to fix" : " waiting for a person"}</span>
            </span>
          )}
        </Link>
      ))}
    </nav>
  );
}

/** Colleagues see this name on the chats this person takes over. */
function Person() {
  const name = useOperatorName();
  const [editing, setEditing] = useState(false);
  return (
    <div className="border-t border-white/12 px-5 py-3 text-sm lg:mt-auto lg:py-4">
      {name && !editing ? (
        <div className="flex items-center justify-between gap-3">
          <p className="min-w-0 truncate font-medium">{name}</p>
          <button
            type="button"
            onClick={() => setEditing(true)}
            className="shrink-0 rounded-md px-2 py-1.5 text-band-muted hover:text-band-ink"
          >
            Change
          </button>
        </div>
      ) : (
        <>
          <p className="mb-2 text-band-muted">Your name, shown to colleagues</p>
          <NameForm name={name} onSaved={() => setEditing(false)} />
        </>
      )}
    </div>
  );
}

function Activity() {
  const { status, problem } = useStatus();
  if (problem) return <p className="text-sm text-muted">Offline</p>;
  if (!status) return <p className="text-sm text-muted">Connecting…</p>;

  const [run] = status.recent_runs;
  if (!run) return <p className="text-sm text-muted">No checks yet</p>;
  if (run.status === "running") {
    return (
      <p className="text-sm">
        {run.kind === "full" ? "Full scan running" : "Checking"}
        <span className="text-muted"> · {run.fetched.toLocaleString("en-IN")} read</span>
      </p>
    );
  }
  return (
    <p className="text-sm text-muted">
      {run.status === "completed" ? "Last check " : "Last check failed "}
      <RelativeTime value={run.finished_at ?? run.started_at} />
    </p>
  );
}

/** Asks the backend to check the TMS early, then reports what that check found. */
function CheckNow() {
  const { status, problem, refresh } = useStatus();
  const [askedAfter, setAskedAfter] = useState<number | null>(null); // the newest run when clicked
  const [failed, setFailed] = useState(false);

  const runs = status?.recent_runs ?? [];
  const since = askedAfter === null ? [] : runs.filter((run) => run.id > askedAfter);
  const result = since.find((run) => run.status !== "running");
  const scanning = runs[0]?.status === "running";
  const waiting = askedAfter !== null && !result;

  async function check() {
    setFailed(false);
    setAskedAfter(runs[0]?.id ?? 0);
    try {
      await send("/ndrs/check");
      await refresh();
    } catch {
      setAskedAfter(null);
      setFailed(true);
    }
  }

  let message = "";
  if (failed) message = "Could not ask the backend";
  else if (result?.status === "completed") {
    const found = since.reduce((sum, run) => sum + run.accepted, 0);
    message = found ? `${found} new` : "Nothing new";
  } else if (result) message = "Check failed";

  return (
    <div className="flex items-center">
      <span aria-live="polite" className={`text-sm font-medium ${message ? "mr-3" : ""}`}>
        {message}
      </span>
      <button
        type="button"
        onClick={check}
        disabled={!status || !!problem || scanning || waiting}
        className="rounded-md bg-accent px-3.5 py-2 text-sm font-medium text-white hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50"
      >
        {waiting ? "Checking…" : "Check for new NDRs"}
      </button>
    </div>
  );
}
