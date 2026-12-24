export function Page({ title, lead, children }: { title: string; lead: string; children: React.ReactNode }) {
  return (
    <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-8 lg:py-8">
      <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
      <p className="mt-1.5 max-w-2xl text-sm text-muted">{lead}</p>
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
    <div className="mt-6 overflow-x-auto rounded-lg border border-line bg-surface">
      <table aria-label={label} aria-busy={dimmed} className={`w-full text-sm ${dimmed ? "opacity-50" : ""}`}>
        <thead>
          <tr className="border-b border-line text-left text-muted">
            {columns.map(({ name, right }) => (
              <th
                key={name}
                scope="col"
                className={`px-4 py-3 font-medium whitespace-nowrap ${right ? "text-right" : ""}`}
              >
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line [&_td]:px-4 [&_td]:py-3 [&_td]:align-top">{children}</tbody>
      </table>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="mt-6 rounded-lg border border-dashed border-line px-6 py-14 text-center">
      <p className="font-medium">{title}</p>
      {children && <p className="mx-auto mt-1 max-w-md text-sm text-muted">{children}</p>}
    </div>
  );
}

export const BUTTON =
  "rounded-md bg-accent px-4 py-2 text-sm font-medium text-white hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50";
export const QUIET_BUTTON =
  "rounded-md border border-line bg-surface px-4 py-2 text-sm font-medium hover:border-accent disabled:cursor-not-allowed disabled:opacity-50";
export const FIELD = "w-full rounded-md border border-line bg-surface px-3 py-2 text-sm";

const TONES = {
  good: "bg-good-soft text-good",
  warn: "bg-warn-soft text-warn",
  bad: "bg-bad-soft text-bad",
  busy: "bg-accent-soft text-accent-strong",
  human: "bg-human-soft text-human",
  plain: "bg-line/60 text-muted",
};

export function Tag({ tone, children }: { tone: keyof typeof TONES; children: React.ReactNode }) {
  return (
    <span className={`inline-block rounded px-2 py-0.5 text-xs font-medium whitespace-nowrap ${TONES[tone]}`}>
      {children}
    </span>
  );
}
