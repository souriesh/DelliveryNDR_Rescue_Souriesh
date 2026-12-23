"use client";

import { useState } from "react";
import { ApiError, request, type SlotDay } from "@/lib/api";
import { day, explain, RESOLUTIONS } from "@/lib/labels";
import { useApi } from "@/lib/use-api";

const FIELD = "mt-1 w-full rounded-md border border-line bg-surface px-3 py-2";

export function ChoiceForm({ ndrId, onSaved }: { ndrId: string; onSaved: () => void }) {
  const [type, setType] = useState("reschedule");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const { data: days } = useApi<SlotDay[]>("/cases/slots", null);
  const returning = type === "return_to_origin";

  async function save(event: React.SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const { delivery, confirmed, ...fields } = Object.fromEntries(new FormData(event.currentTarget));
    const [date, slot] = String(delivery ?? "").split(" ");
    const body = returning ? { ...fields, confirmed: confirmed === "on" } : { ...fields, date, slot };
    setSaving(true);
    setError("");
    try {
      await request(`/cases/${encodeURIComponent(ndrId)}/resolution`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      onSaved();
    } catch (problem) {
      const code = problem instanceof ApiError ? problem.code : undefined;
      setError(code ? explain(code) : "It is not clear whether this was saved. Check the case before trying again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={save} className="mt-6 max-w-lg space-y-5 text-sm">
      <fieldset>
        <legend className="font-medium">What does the customer want?</legend>
        <div className="mt-2 grid gap-2 sm:grid-cols-2">
          {Object.entries(RESOLUTIONS).map(([value, label]) => (
            <label
              key={value}
              className="flex cursor-pointer items-center gap-2.5 rounded-md border border-line px-3 py-2.5 has-checked:border-accent has-checked:bg-accent-soft"
            >
              <input
                type="radio"
                name="type"
                value={value}
                checked={type === value}
                onChange={() => setType(value)}
                className="accent-accent"
              />
              {label}
            </label>
          ))}
        </div>
      </fieldset>

      {type === "correct_address" && (
        <>
          <label className="block">
            House number and street
            <input name="line1" required maxLength={200} pattern=".*\d.*" title="Include the house number" className={FIELD} />
          </label>
          <label className="block">
            Landmark
            <input name="landmark" required maxLength={200} className={FIELD} />
          </label>
          <label className="block">
            Pincode
            <input name="pincode" required inputMode="numeric" pattern="[1-9][0-9]{5}" title="6 digits" className={FIELD} />
          </label>
        </>
      )}

      {returning ? (
        <>
          <label className="block">
            Reason
            <select name="reason" className={FIELD}>
              <option value="no_longer_wants">No longer wants the order</option>
              <option value="did_not_order">Says they did not order it</option>
            </select>
          </label>
          <label className="flex items-start gap-2.5">
            <input type="checkbox" name="confirmed" required className="mt-0.5 accent-accent" />
            The customer was asked once more and confirmed. This cannot be undone.
          </label>
        </>
      ) : (
        <label className="block">
          Delivery slot
          <select name="delivery" required disabled={!days} className={FIELD}>
            {days?.map(({ date, slots }) => (
              <optgroup key={date} label={day(date)}>
                {slots.map((slot) => (
                  <option key={slot} value={`${date} ${slot}`}>
                    {day(date)}, {slot}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </label>
      )}

      {error && (
        <p role="alert" className="font-medium text-bad">
          {error}
        </p>
      )}
      <button
        type="submit"
        disabled={saving || (!returning && !days)}
        className="rounded-md bg-accent px-4 py-2.5 font-medium text-white hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50"
      >
        {saving ? "Saving…" : "Save and write to TMS"}
      </button>
    </form>
  );
}
