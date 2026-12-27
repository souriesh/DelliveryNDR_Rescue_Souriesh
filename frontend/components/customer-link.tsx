"use client";

import { useState } from "react";
import { Icon } from "@/components/icons";
import { QUIET_BUTTON } from "@/components/ui";
import { ApiError, send } from "@/lib/api";
import { explain } from "@/lib/labels";

/** The link that a customer opens. Nothing sends it yet, so staff copy it. */
export function CustomerLink({ ndrId }: { ndrId: string }) {
  const [message, setMessage] = useState("");
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      const { token } = await send<{ token: string }>("/conversations", { ndr_id: ndrId });
      await navigator.clipboard.writeText(`${location.origin}/chat#${token}`);
      setCopied(true);
      setMessage("Anyone with this link can read and answer the chat.");
    } catch (problem) {
      const code = problem instanceof ApiError ? problem.code : undefined;
      setMessage(code ? explain(code) : "The link could not be copied. Try again.");
    }
    setTimeout(() => {
      setMessage("");
      setCopied(false);
    }, 5000);
  }

  return (
    <div className="relative">
      <button
        type="button"
        onClick={copy}
        className={`flex items-center gap-1.5 whitespace-nowrap ${QUIET_BUTTON}`}
      >
        <Icon name="link" className="size-4" />
        {copied ? (
          "Link copied"
        ) : (
          <span>
            Copy <span className="max-sm:sr-only">customer </span>link
          </span>
        )}
      </button>
      <p
        role="status"
        className={message ? "absolute top-full right-0 z-10 mt-1 w-60 rounded bg-foreground px-3 py-2 text-xs text-background" : ""}
      >
        {message}
      </p>
    </div>
  );
}
