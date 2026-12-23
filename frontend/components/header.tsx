"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useState } from "react";
import { request } from "@/lib/api";
import { RelativeTime } from "@/components/time";
import { useStatus } from "@/components/status";

const PAGES = [
  { href: "/", label: "NDRs" },
  { href: "/cases", label: "Cases" },
  { href: "/ingestion", label: "Ingestion" },
  { href: "/quarantine", label: "Quarantine" },
];

const PROBLEMS = {
  backend: {
    title: "The backend is not running",
    help: "Start it from the backend folder, then this page reconnects by itself:",
    command: "uv run uvicorn main:app",
  },
  database: {
    title: "The database is not reachable",
    help: "Start it from the backend folder:",
    command: "docker compose up -d --wait",
  },
  unknown: {
    title: "The backend returned an error",
    help: "Check the terminal where it is running. If tables are missing, run:",
    command: "uv run alembic upgrade head",
  },
};

export function Header() {
  const { problem } = useStatus();

  return (
    <header>
      <div className="bg-band text-band-ink">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-8 gap-y-2 px-4 py-3 sm:px-6">
          <span className="text-lg font-semibold tracking-tight">NDR Rescue</span>
          <Suspense fallback={<Nav pathname={null} />}>
            <CurrentNav />
          </Suspense>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 sm:ml-auto">
            <Activity />
            <CheckNow />
          </div>
        </div>
      </div>
      {problem && (
        <div role="alert" className="border-b border-bad/30 bg-bad-soft">
          <div className="mx-auto max-w-7xl px-4 py-3 text-sm sm:px-6">
            <strong className="font-semibold text-bad">{PROBLEMS[problem].title}.</strong>{" "}
            {PROBLEMS[problem].help}{" "}
            <code className="rounded bg-surface px-1.5 py-0.5 font-mono">{PROBLEMS[problem].command}</code>
          </div>
        </div>
      )}
    </header>
  );
}

/** The path of a dynamic page is only known in the browser, hence the Suspense around this. */
function CurrentNav() {
  return <Nav pathname={usePathname()} />;
}

function Nav({ pathname }: { pathname: string | null }) {
  const { status } = useStatus();
  return (
    <nav className="-mx-3 flex">
      {PAGES.map(({ href, label }) => (
        <Link
          key={href}
          href={href}
          aria-current={pathname === href || pathname?.startsWith(`${href}/`) ? "page" : undefined}
          className="rounded-md px-3 py-2 text-sm text-band-muted hover:text-band-ink aria-[current]:bg-white/12 aria-[current]:font-medium aria-[current]:text-band-ink"
        >
          {label}
          {href === "/quarantine" && !!status?.quarantined && (
            <span className="ml-1.5 rounded bg-warn-soft px-1.5 py-0.5 text-xs font-medium text-warn">
              {status.quarantined}
            </span>
          )}
        </Link>
      ))}
    </nav>
  );
}

function Activity() {
  const { status, problem } = useStatus();
  if (problem) return <p className="text-sm text-band-muted">Offline</p>;
  if (!status) return <p className="text-sm text-band-muted">Connecting…</p>;

  const [run] = status.recent_runs;
  if (!run) return <p className="text-sm text-band-muted">No checks yet</p>;
  if (run.status === "running") {
    return (
      <p className="text-sm">
        {run.kind === "full" ? "Full scan running" : "Checking"}
        <span className="text-band-muted"> · {run.fetched.toLocaleString("en-IN")} read</span>
      </p>
    );
  }
  return (
    <p className="text-sm text-band-muted">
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
      await request("/ndrs/webhook", { method: "POST" });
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
