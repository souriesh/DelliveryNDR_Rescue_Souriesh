import type { ReactNode } from "react";
import { clockTime, dayKey, dayName } from "@/components/time";

export type Said = { id: number; at: string; ours: boolean; key: string };

/**
 * Messages the way a phone shows them: the day above each new day, and the time in each bubble.
 * `ours` is the side of the person looking at the screen.
 */
export function Bubbles<T extends Said>({
  messages,
  lang,
  name,
  body,
  below,
}: {
  messages: T[];
  lang: string;
  name?: (message: T) => ReactNode;
  body: (message: T) => ReactNode;
  below?: (message: T) => ReactNode;
}) {
  return (
    <ol aria-live="polite">
      {messages.map((message, index) => {
        const before = messages[index - 1];
        const newDay = !before || dayKey(before.at) !== dayKey(message.at);
        const first = newDay || before.key !== message.key;
        const { ours } = message;
        return (
          <li key={message.id} className={first ? "mt-3" : "mt-1"}>
            {newDay && (
              <p className="mb-3 text-center">
                <time dateTime={message.at} className="inline-block rounded-md bg-background px-3 py-1 text-xs text-muted shadow-xs">
                  {dayName(message.at, lang)}
                </time>
              </p>
            )}
            <div className={`flex ${ours ? "justify-end" : ""}`}>
              <div
                className={`max-w-[82%] rounded-lg px-2.5 py-1.5 text-[0.9375rem] leading-[1.4] shadow-xs sm:max-w-[70%] ${
                  ours ? "bg-chat-ours" : "bg-background"
                } ${first ? (ours ? "rounded-tr-none" : "rounded-tl-none") : ""}`}
              >
                {first && name?.(message)}
                <p lang={lang === "hinglish" ? "hi-Latn" : lang} className="break-words whitespace-pre-line">
                  {body(message)}
                  <time dateTime={message.at} lang="en" className="float-right mt-1.5 ml-3 text-[0.6875rem] text-muted">
                    {clockTime(message.at)}
                  </time>
                </p>
              </div>
            </div>
            {below?.(message)}
          </li>
        );
      })}
    </ol>
  );
}
