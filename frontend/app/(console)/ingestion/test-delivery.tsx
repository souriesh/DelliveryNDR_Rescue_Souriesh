"use client";

import Link from "next/link";
import { useState } from "react";
import { useStatus } from "@/components/status";
import { FIELD, QUIET_BUTTON, LINK } from "@/components/ui";
import { ApiError, send } from "@/lib/api";
import { explain, LANGUAGES, REASONS } from "@/lib/labels";

/** For demos: a fresh failed delivery in the TMS sandbox, so that a chat opens by itself. */
export function TestDelivery() {
  const { status, setAskedAfter } = useStatus();
  const [reason, setReason] = useState("CUSTOMER_NOT_REACHABLE");
  const [language, setLanguage] = useState("en");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [created, setCreated] = useState("");

  async function create() {
    setBusy(true);
    setError("");
    setCreated("");
    try {
      const { ndr_id } = await send<{ ndr_id: string }>("/ndrs/test", { reason_code: reason, language });
      setCreated(ndr_id);
      setAskedAfter(status?.recent_runs[0]?.id ?? 0); // watch the check that fetches it
    } catch (problem) {
      const code = problem instanceof ApiError ? problem.code : undefined;
      setError(code ? explain(code) : "It could not be created. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="mt-8 rounded border border-line bg-background p-5 text-sm">
      <h2 className="font-semibold">Create a test delivery</h2>
      <p className="mt-1 max-w-2xl text-muted">
        For demos. The TMS sandbox creates a new failed delivery for “Test Customer”, and its chat opens by itself.
      </p>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void create();
        }}
        className="mt-3 flex flex-wrap items-end gap-3"
      >
        <label>
          Failed because
          <select value={reason} onChange={(event) => setReason(event.target.value)} className={`mt-1 ${FIELD}`}>
            {Object.entries(REASONS).map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Customer&apos;s language
          <select value={language} onChange={(event) => setLanguage(event.target.value)} className={`mt-1 ${FIELD}`}>
            {Object.entries(LANGUAGES).map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <button type="submit" disabled={busy} className={QUIET_BUTTON}>
          {busy ? "Creating…" : "Create"}
        </button>
      </form>
      <p role="status" className="mt-2">
        {created && (
          <>
            Created <span className="font-mono">{created}</span>.{" "}
            <Link href={`/conversations/view?ndr=${encodeURIComponent(created)}`} className={LINK}>
              Open its chat
            </Link>
            <span className="text-muted">. It can take up to a minute to arrive.</span>
          </>
        )}
      </p>
      {error && (
        <p role="alert" className="mt-2 font-medium text-bad">
          {error}
        </p>
      )}
    </section>
  );
}
