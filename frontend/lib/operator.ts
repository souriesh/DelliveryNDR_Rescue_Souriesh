"use client";

import { useSyncExternalStore } from "react";

const KEY = "operator-name";
const listeners = new Set<() => void>();

/** The name this person typed, kept in this browser. It tells colleagues who has a chat. It is not a login. */
export function operatorName(): string {
  return window.localStorage.getItem(KEY) ?? "";
}

export function saveOperatorName(name: string) {
  window.localStorage.setItem(KEY, name.trim().replace(/\s+/g, " "));
  listeners.forEach((listener) => listener());
}

export function useOperatorName(): string {
  return useSyncExternalStore(
    (changed) => {
      listeners.add(changed);
      window.addEventListener("storage", changed); // changed in another tab
      return () => {
        listeners.delete(changed);
        window.removeEventListener("storage", changed);
      };
    },
    operatorName,
    () => "",
  );
}
