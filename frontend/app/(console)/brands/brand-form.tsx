"use client";

import { useEffect, useRef, useState } from "react";
import { NameForm } from "@/components/name-form";
import { BUTTON, FIELD, QUIET_BUTTON } from "@/components/ui";
import { ApiError, type BrandSettings, send } from "@/lib/api";
import { explain, LANGUAGES, RESOLUTIONS, TONES } from "@/lib/labels";
import { useOperatorName } from "@/lib/operator";

const CHOICE =
  "flex cursor-pointer items-start gap-2.5 rounded border border-line px-3 py-2.5 has-checked:border-accent has-checked:bg-accent-soft has-disabled:cursor-default";

const WITHOUT: Record<string, string> = {
  reschedule: "Always on",
  correct_address: "If off, these customers go to the team",
  pay_online: "If off, the assistant says it is not available",
  return_to_origin: "If off, these customers go to the team",
};

type Props = {
  brand: BrandSettings["brands"][number];
  greetings: Record<string, string>;
  onClose: () => void;
  onSaved: () => void;
};

export function BrandForm({ brand, greetings, onClose, onSaved }: Props) {
  const me = useOperatorName();
  const [version] = useState(brand.version); // what this person saw, also when the page reloads meanwhile
  const [tone, setTone] = useState(brand.tone);
  const [actions, setActions] = useState(brand.actions);
  const [languages, setLanguages] = useState(brand.languages);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []); // the form opens above the table, so bring it into view
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const toggle = (list: string[], value: string) =>
    list.includes(value) ? list.filter((item) => item !== value) : [...list, value];

  async function save() {
    setSaving(true);
    setError("");
    try {
      await send("/brands", { brand: brand.brand, version, rules: { tone, actions, languages } });
      onSaved();
    } catch (problem) {
      const code = problem instanceof ApiError ? problem.code : undefined;
      setError(code ? explain(code) : "This could not be saved. Try again.");
      setSaving(false);
    }
  }

  return (
    <div className="max-w-3xl py-2">
      <form
        aria-label={`Settings of ${brand.brand}`}
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
        className="space-y-5 text-sm"
      >
        <h2 ref={heading} tabIndex={-1} className="scroll-mt-20 text-base font-semibold outline-none">{brand.brand}</h2>

        <fieldset>
          <legend className="font-medium">Tone of the greeting and the reminder</legend>
          <div className="mt-2 grid gap-2 sm:grid-cols-3">
            {Object.entries(TONES).map(([value, label]) => (
              <label key={value} className={CHOICE}>
                <input
                  type="radio"
                  name="tone"
                  checked={tone === value}
                  onChange={() => setTone(value)}
                  className="mt-0.5 accent-accent"
                />
                <span>
                  {label}
                  <span className="block text-muted">{greetings[value]}</span>
                </span>
              </label>
            ))}
          </div>
        </fieldset>

        <fieldset>
          <legend className="font-medium">What the assistant may offer</legend>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            {Object.entries(RESOLUTIONS).map(([value, label]) => (
              <label key={value} className={CHOICE}>
                <input
                  type="checkbox"
                  checked={actions.includes(value)}
                  disabled={value === "reschedule"}
                  onChange={() => setActions(toggle(actions, value))}
                  className="mt-0.5 accent-accent"
                />
                <span>
                  {label}
                  <span className="block text-muted">{WITHOUT[value]}</span>
                </span>
              </label>
            ))}
          </div>
        </fieldset>

        <fieldset>
          <legend className="font-medium">Languages</legend>
          <div className="mt-2 grid gap-2 sm:grid-cols-4">
            {Object.entries(LANGUAGES).map(([value, label]) => (
              <label key={value} className={CHOICE}>
                <input
                  type="checkbox"
                  checked={languages.includes(value)}
                  disabled={languages.length === 1 && languages[0] === value}
                  onChange={() => setLanguages(toggle(languages, value))}
                  className="mt-0.5 accent-accent"
                />
                {label}
              </label>
            ))}
          </div>
          <label className="mt-3 block max-w-xs">
            Start in, when we do not know the customer&apos;s language
            <select
              value={languages[0]}
              onChange={({ target }) =>
                setLanguages([target.value, ...languages.filter((code) => code !== target.value)])
              }
              className={`mt-1 ${FIELD}`}
            >
              {Object.entries(LANGUAGES)
                .filter(([code]) => languages.includes(code))
                .map(([code, label]) => (
                  <option key={code} value={code}>
                    {label}
                  </option>
                ))}
            </select>
          </label>
        </fieldset>

        {error && (
          <p role="alert" className="font-medium text-bad">
            {error}
          </p>
        )}
        {!me && <p className="font-medium">Enter your name below before you save. It is shown next to the change.</p>}
        <div className="flex gap-2">
          <button type="submit" disabled={saving || !me} className={BUTTON}>
            {saving ? "Saving…" : "Save"}
          </button>
          <button type="button" onClick={onClose} className={QUIET_BUTTON}>
            Cancel
          </button>
        </div>
      </form>
      {!me && (
        <div className="mt-3 max-w-xs">
          <NameForm />
        </div>
      )}
    </div>
  );
}
