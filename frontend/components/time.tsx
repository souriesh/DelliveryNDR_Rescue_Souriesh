"use client";

import { useEffect, useState } from "react";

// Render these only with data loaded in the browser: they depend on the current time.

const exact = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  day: "numeric",
  month: "short",
  hour: "numeric",
  minute: "2-digit",
});

export function DateTime({ value }: { value: string }) {
  return (
    <time dateTime={value} title="India time" className="whitespace-nowrap">
      {exact.format(new Date(value))}
    </time>
  );
}

const clock = new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", hour: "numeric", minute: "2-digit" });
const calendar = (language: string) =>
  new Intl.DateTimeFormat(language === "hi" || language === "ta" ? `${language}-IN` : "en-IN", {
    timeZone: "Asia/Kolkata",
    weekday: "long",
    day: "numeric",
    month: "long",
  });

export const clockTime = (value: string) => clock.format(new Date(value));
export const dayKey = (value: string) => calendar("en").format(new Date(value));

/** The heading above the messages of a day, in the language of the chat. */
export const dayName = (value: string, language: string) => calendar(language).format(new Date(value));

export function RelativeTime({ value, short }: { value: string; short?: boolean }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return (
    <time dateTime={value} title={exact.format(new Date(value))} className="whitespace-nowrap">
      {since(now - new Date(value).getTime())}
      {!short && " ago"}
    </time>
  );
}

function since(ms: number): string {
  const seconds = Math.max(0, Math.floor(ms / 1000));
  if (seconds < 60) return `${seconds}s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h`;
  return `${Math.floor(seconds / 86400)}d`;
}
