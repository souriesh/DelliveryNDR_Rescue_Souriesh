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

export function RelativeTime({ value }: { value: string }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return (
    <time dateTime={value} title={exact.format(new Date(value))} className="whitespace-nowrap">
      {ago(now - new Date(value).getTime())}
    </time>
  );
}

function ago(ms: number): string {
  const seconds = Math.max(0, Math.floor(ms / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}
