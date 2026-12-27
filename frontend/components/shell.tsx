"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useState } from "react";
import { type ConversationList, send } from "@/lib/api";
import { useOperatorName } from "@/lib/operator";
import { useLive } from "@/lib/use-api";
import { Avatar } from "@/components/avatar";
import { Icon, type IconName } from "@/components/icons";
import { ProblemNotice } from "@/components/problem";
import { NameForm } from "@/components/name-form";
import { useStatus } from "@/components/status";
import { RelativeTime } from "@/components/time";
import { BUTTON } from "@/components/ui";

type Entry = { href: string; label: string; short: string; icon: IconName };

const GROUPS: { name: string; pages: Entry[] }[] = [
  {
    name: "Rescue",
    pages: [
      { href: "/", label: "Overview", short: "Overview", icon: "home" },
      { href: "/conversations", label: "Conversations", short: "Chats", icon: "chat" },
      { href: "/cases", label: "Cases", short: "Cases", icon: "case" },
    ],
  },
  {
    name: "Data",
    pages: [
      { href: "/ndrs", label: "Failed deliveries", short: "Failed", icon: "parcel" },
      { href: "/ingestion", label: "Ingestion", short: "Ingestion", icon: "sync" },
      { href: "/data-issues", label: "Data issues", short: "Issues", icon: "alert" },
    ],
  },
  {
    name: "Settings",
    pages: [{ href: "/brands", label: "Brand settings", short: "Brands", icon: "sliders" }],
  },
];

/** The frame around every staff screen. The path is only known in the browser, hence the Suspense. */
export function Shell({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<Frame pathname={null}>{children}</Frame>}>
      <CurrentFrame>{children}</CurrentFrame>
    </Suspense>
  );
}

function CurrentFrame({ children }: { children: React.ReactNode }) {
  return <Frame pathname={usePathname()}>{children}</Frame>;
}

/** An open chat fills the screen, and on a phone it also hides both bars. */
function Frame({ pathname, children }: { pathname: string | null; children: React.ReactNode }) {
  const { problem } = useStatus();
  const inChat = !!pathname?.startsWith("/conversations/view");
  return (
    <div className={`flex min-h-dvh flex-col ${inChat ? "h-dvh" : ""}`}>
      <header
        className={`sticky top-0 z-20 h-14 shrink-0 items-center gap-4 border-b border-line bg-background px-4 ${
          inChat ? "hidden md:flex" : "flex"
        }`}
      >
        <Link href="/" className="mr-auto flex items-center gap-2.5 rounded">
          <span className="flex size-7 items-center justify-center rounded bg-accent text-white">
            <Icon name="parcel" className="size-4.5" />
          </span>
          <span className="font-semibold whitespace-nowrap">NDR Rescue</span>
        </Link>
        <div className="hidden sm:block">
          <Activity />
        </div>
        <CheckNow />
        <Person />
      </header>

      <div className="flex min-h-0 flex-1">
        <aside className="sticky top-14 hidden h-[calc(100dvh-3.5rem)] w-56 shrink-0 overflow-y-auto border-r border-line bg-side px-3 py-4 md:block">
          <Nav pathname={pathname} />
        </aside>
        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          {problem && <ProblemNotice problem={problem} />}
          {children}
        </div>
      </div>

      {!inChat && <TabBar pathname={pathname} />}
    </div>
  );
}

function isCurrent(pathname: string | null, href: string): boolean {
  return pathname === href || (href !== "/" && !!pathname?.startsWith(`${href}/`));
}

function useBadges(): Record<string, { count: number; words: string } | undefined> {
  const { status } = useStatus();
  const { data } = useLive<ConversationList>("/operations/conversations?limit=1", "chats");
  return {
    "/conversations": { count: data?.waiting ?? 0, words: "waiting for a person" },
    "/data-issues": { count: status?.quarantined ?? 0, words: "to fix" },
  };
}

function Nav({ pathname }: { pathname: string | null }) {
  const badges = useBadges();
  return (
    <nav aria-label="Main" className="space-y-5">
      {GROUPS.map(({ name, pages }) => (
        <div key={name}>
          <h2 className="px-2 pb-1.5 text-xs font-semibold text-muted">{name}</h2>
          {pages.map(({ href, label, icon }) => {
            const badge = badges[href];
            return (
              <Link
                key={href}
                href={href}
                aria-current={isCurrent(pathname, href) ? "page" : undefined}
                className="flex items-center gap-3 rounded px-2 py-2 text-sm hover:bg-soft aria-[current]:bg-accent-soft aria-[current]:font-medium aria-[current]:text-accent-strong"
              >
                <Icon name={icon} className="size-5" />
                {label}
                {!!badge?.count && (
                  <span className="ml-auto rounded-full bg-line px-1.5 text-xs leading-5 font-semibold text-foreground tabular-nums">
                    {badge.count > 99 ? "99+" : badge.count}
                    <span className="sr-only"> {badge.words}</span>
                  </span>
                )}
              </Link>
            );
          })}
        </div>
      ))}
    </nav>
  );
}

/** The menu on a phone, at the bottom. */
function TabBar({ pathname }: { pathname: string | null }) {
  const badges = useBadges();
  return (
    <nav
      aria-label="Main"
      className="sticky bottom-0 z-10 grid shrink-0 grid-cols-7 border-t border-line bg-background pb-[env(safe-area-inset-bottom)] md:hidden"
    >
      {GROUPS.flatMap(({ pages }) => pages).map(({ href, short, icon }) => {
        const badge = badges[href];
        return (
          <Link
            key={href}
            href={href}
            aria-current={isCurrent(pathname, href) ? "page" : undefined}
            className="flex flex-col items-center gap-0.5 py-2 text-[0.6875rem] text-muted aria-[current]:font-semibold aria-[current]:text-accent-strong"
          >
            <span className="relative">
              <Icon name={icon} />
              {!!badge?.count && (
                <span className="absolute -top-0.5 -right-1 size-2.5 rounded-full border-2 border-background bg-[#c9372c]">
                  <span className="sr-only">
                    {badge.count} {badge.words}
                  </span>
                </span>
              )}
            </span>
            {short}
          </Link>
        );
      })}
    </nav>
  );
}

/** Colleagues see this name on the chats this person takes over. */
function Person() {
  const name = useOperatorName();
  const [open, setOpen] = useState(false);
  return (
    <div className="relative">
      <button
        type="button"
        aria-expanded={open}
        aria-label={name ? `You are ${name}. Change your name` : "Set your name"}
        title={name || "Set your name"}
        onClick={() => setOpen(!open)}
        className="block rounded-full"
      >
        <Avatar name={name || "?"} size="sm" />
      </button>
      {open && (
        <div className="absolute top-full right-0 z-20 mt-2 w-72 rounded border border-line bg-background p-4 text-sm shadow-lg">
          <p className="mb-2 font-semibold">Your name, shown to colleagues</p>
          <NameForm name={name} onSaved={() => setOpen(false)} />
        </div>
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
  const { status, problem, refresh, askedAfter, setAskedAfter } = useStatus();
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
        className={`whitespace-nowrap ${BUTTON}`}
      >
        {waiting ? (
          "Checking…"
        ) : (
          <>
            Check<span className="max-sm:sr-only"> for new NDRs</span>
          </>
        )}
      </button>
    </div>
  );
}
