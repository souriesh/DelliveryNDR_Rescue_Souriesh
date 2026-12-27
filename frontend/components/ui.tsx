import Link from "next/link";

export function Page({
  title,
  lead,
  parent,
  children,
}: {
  title: string;
  lead: string;
  parent?: { href: string; label: string };
  children: React.ReactNode;
}) {
  return (
    <main className="w-full max-w-[88rem] flex-1 px-4 py-6 sm:px-8">
      {parent && (
        <nav aria-label="Breadcrumb" className="mb-2 text-sm text-muted">
          <Link href={parent.href} className="hover:underline">
            {parent.label}
          </Link>{" "}
          / {title}
        </nav>
      )}
      <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
      <p className="mt-1 max-w-3xl text-sm text-muted">{lead}</p>
      {children}
    </main>
  );
}

export function Table({
  label,
  columns,
  dimmed,
  children,
}: {
  label: string;
  columns: { name: string; right?: boolean }[];
  dimmed?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className="mt-4 overflow-x-auto rounded border border-line">
      <table aria-label={label} aria-busy={dimmed} className={`w-full text-sm ${dimmed ? "opacity-50" : ""}`}>
        <thead>
          <tr className="border-b border-line bg-side text-left text-xs text-muted">
            {columns.map(({ name, right }) => (
              <th
                key={name}
                scope="col"
                className={`px-3 py-2 font-semibold whitespace-nowrap ${right ? "text-right" : ""}`}
              >
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line [&_td]:px-3 [&_td]:py-2.5 [&_td]:align-top [&>tr]:hover:bg-side">
          {children}
        </tbody>
      </table>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="mt-6 px-6 py-14 text-center">
      <p className="font-semibold">{title}</p>
      {children && <p className="mx-auto mt-1 max-w-md text-sm text-muted">{children}</p>}
    </div>
  );
}

const PRESS = "rounded border px-3 py-1.5 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50";
export const BUTTON = `${PRESS} border-transparent bg-accent text-white enabled:hover:bg-accent-strong`;
export const QUIET_BUTTON = `${PRESS} border-line bg-background enabled:hover:bg-soft`;
export const FIELD =
  "w-full rounded border border-field bg-background px-2.5 py-1.5 text-base placeholder:text-muted sm:text-sm";
/** Above a table: the search, two filters and Clear. On a phone the search has its own row. */
export const FILTER_BAR =
  "mt-5 grid grid-cols-2 gap-3 text-sm max-xl:[&>:first-child]:col-span-2 xl:grid-cols-[2fr_1fr_1fr_auto] xl:items-end";
export const LINK = "font-medium text-accent-strong underline-offset-2 hover:underline";

const TONES = {
  good: "bg-good-soft text-good",
  warn: "bg-warn-soft text-warn",
  bad: "bg-bad-soft text-bad",
  busy: "bg-accent-soft text-accent-strong",
  human: "bg-human-soft text-human",
  plain: "bg-soft text-muted",
};

export function Tag({ tone, children }: { tone: keyof typeof TONES; children: React.ReactNode }) {
  return (
    <span className={`inline-block rounded-[3px] px-1.5 py-0.5 text-xs font-semibold whitespace-nowrap ${TONES[tone]}`}>
      {children}
    </span>
  );
}
