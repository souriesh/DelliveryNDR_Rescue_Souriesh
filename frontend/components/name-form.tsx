"use client";

import { FIELD, QUIET_BUTTON } from "@/components/ui";
import { saveOperatorName } from "@/lib/operator";

export function NameForm({ name = "", onSaved }: { name?: string; onSaved?: () => void }) {
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        saveOperatorName(String(new FormData(event.currentTarget).get("name")));
        onSaved?.();
      }}
      className="flex gap-2"
    >
      <input
        name="name"
        required
        pattern=".*\S.*"
        maxLength={100}
        defaultValue={name}
        aria-label="Your name"
        placeholder="Your name"
        className={`min-w-0 text-foreground ${FIELD}`}
      />
      <button type="submit" className={`text-foreground ${QUIET_BUTTON}`}>
        Save
      </button>
    </form>
  );
}
