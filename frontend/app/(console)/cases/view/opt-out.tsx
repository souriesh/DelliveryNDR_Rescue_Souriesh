"use client";

import { QUIET_BUTTON } from "@/components/ui";
import { useState } from "react";
import { request } from "@/lib/api";

/** STOP. Asks once, because it cannot be undone. */
export function OptOut({ ndrId, done, onSaved }: { ndrId: string; done: boolean; onSaved: () => void }) {
  const [asking, setAsking] = useState(false);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);

  async function stop() {
    setSaving(true);
    setFailed(false);
    try {
      await request(`/cases/${encodeURIComponent(ndrId)}/opt-out`, { method: "POST" });
      setAsking(false);
      onSaved();
    } catch {
      setFailed(true);
    } finally {
      setSaving(false);
    }
  }

  if (done) return null;
    return (
    <section>
      <h2 className="font-semibold">Customer said STOP</h2>
      <p className="mt-1 text-muted">
        Blocks all messages to this phone number. The TMS also refuses new bookings and returns for this
        shipment afterwards.
      </p>
      <div className="mt-3 flex gap-2">
        {asking ? (
          <>
            <button type="button" onClick={stop} disabled={saving} className={`${QUIET_BUTTON} font-medium text-bad`}>
              {saving ? "Saving…" : "Yes, opt out for good"}
            </button>
            <button type="button" onClick={() => setAsking(false)} disabled={saving} className={QUIET_BUTTON}>
              Cancel
            </button>
          </>
        ) : (
          <button type="button" onClick={() => setAsking(true)} className={QUIET_BUTTON}>
            Opt out
          </button>
        )}
      </div>
      {failed && (
        <p role="alert" className="mt-2 font-medium text-bad">
          The opt-out could not be saved. Try again.
        </p>
      )}
    </section>
  );
}
