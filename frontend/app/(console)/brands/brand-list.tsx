"use client";

import { useState } from "react";
import { BrandForm } from "@/app/(console)/brands/brand-form";
import { DateTime } from "@/components/time";
import { Empty, QUIET_BUTTON, Table } from "@/components/ui";
import type { BrandRules, BrandSettings } from "@/lib/api";
import { LANGUAGES, RESOLUTIONS, TONES } from "@/lib/labels";
import { useLive } from "@/lib/use-api";

const COLUMNS = [
  { name: "Brand" },
  { name: "Tone" },
  { name: "Allowed actions" },
  { name: "Languages" },
  { name: "Last changed" },
  { name: "" },
];

export function BrandList() {
  const { data, failed, reload } = useLive<BrandSettings>("/brands", "both");
  const [open, setOpen] = useState("");
  const [saved, setSaved] = useState("");

  if (!data) return <Empty title={failed ? "Brand settings could not be loaded" : "Loading brand settings…"} />;
  if (data.brands.length === 0) {
    return <Empty title="No brands yet">A brand appears here with its first failed delivery.</Empty>;
  }

  const editing = data.brands.find(({ brand }) => brand === open);
  return (
    <>
      <p aria-live="polite" className="mt-4 min-h-5 text-sm font-medium text-good">
        {saved && `${saved} saved.`}
      </p>
      {editing && (
        <div className="mt-2 rounded border border-line px-4 py-3">
          <BrandForm
            key={editing.brand}
            brand={editing}
            greetings={data.greetings}
            onClose={() => setOpen("")}
            onSaved={() => {
              setOpen("");
              setSaved(editing.brand);
              reload();
            }}
          />
        </div>
      )}
      <Table label="Brand settings" columns={COLUMNS}>
        {data.brands.map((brand) => (
          <tr key={brand.brand}>
            <td className="font-medium">{brand.brand}</td>
            <td>{TONES[brand.tone] ?? brand.tone}</td>
            <td>{actions(brand)}</td>
            <td>{languages(brand)}</td>
            <td className="text-muted">
              {brand.changed_at ? (
                <>
                  {brand.changed_by}, <DateTime value={brand.changed_at} />
                </>
              ) : (
                "Never"
              )}
            </td>
            <td className="text-right">
              <button
                type="button"
                aria-label={`Edit ${brand.brand}`}
                onClick={() => {
                  setSaved("");
                  setOpen(brand.brand);
                }}
                className={QUIET_BUTTON}
              >
                Edit
              </button>
            </td>
          </tr>
        ))}
      </Table>

      {data.changes.length > 0 && (
        <section className="mt-8 max-w-3xl text-sm">
          <h2 className="font-semibold">Latest changes</h2>
          <ol className="mt-2 divide-y divide-line">
            {data.changes.map((change, index) => (
              <li key={index} className="py-2">
                <span className="font-medium">{change.brand}</span>: {TONES[change.tone] ?? change.tone} tone ·{" "}
                {actions(change)} · {languages(change)}
                <p className="text-muted">
                  {change.operator} · <DateTime value={change.at} />
                </p>
              </li>
            ))}
          </ol>
        </section>
      )}
    </>
  );
}

function actions(rules: BrandRules): string {
  if (rules.actions.length === Object.keys(RESOLUTIONS).length) return "All actions";
  return rules.actions.map((action) => RESOLUTIONS[action] ?? action).join(", ");
}

function languages(rules: BrandRules): string {
  const [first] = rules.languages;
  const names =
    rules.languages.length === Object.keys(LANGUAGES).length
      ? "All languages"
      : rules.languages.map((code) => LANGUAGES[code] ?? code).join(", ");
  return `${names} (starts in ${LANGUAGES[first] ?? first})`;
}
