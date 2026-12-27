"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import type { ConversationList } from "@/lib/api";
import { useLive } from "@/lib/use-api";

const FILTERS = ["awb", "brand", "agent"];

/** One page of chats, latest message first. Filters live in the address, so a filtered list can be shared. */
export function useChats(pageSize: number) {
  const router = useRouter();
  const pathname = usePathname();
  const query = useSearchParams();
  const requested = Number(query.get("page"));
  const page = Number.isInteger(requested) && requested > 0 ? requested : 1;

  const wanted = new URLSearchParams({ limit: String(pageSize), offset: String((page - 1) * pageSize) });
  for (const name of FILTERS) {
    const value = query.get(name);
    if (value) wanted.set(name, value);
  }
  const { data, failed, loading } = useLive<ConversationList>(`/operations/conversations?${wanted}`, "chats");

  function change(changes: Record<string, string>) {
    const next = new URLSearchParams(query);
    if (!("page" in changes)) next.delete("page");
    for (const [name, value] of Object.entries(changes)) {
      if (value) next.set(name, value);
      else next.delete(name);
    }
    router.replace(`${pathname}${next.size ? `?${next}` : ""}`, { scroll: false });
  }

  function chatAddress(ndrId: string): string {
    const next = new URLSearchParams(query);
    next.delete("page"); // the two lists have different page sizes
    next.set("ndr", ndrId);
    return `/conversations/view?${next}`;
  }

  return {
    data,
    failed,
    loading,
    page,
    pages: Math.max(1, Math.ceil((data?.total ?? 0) / pageSize)),
    filtered: FILTERS.some((name) => query.get(name)),
    value: (name: string) => query.get(name) ?? "",
    change,
    clear: () => change({ awb: "", brand: "", agent: "" }),
    chatAddress,
  };
}
