"use client";

import Link from "next/link";
import { Empty, LINK, Table, Tag } from "@/components/ui";
import { RelativeTime } from "@/components/time";
import type { BrandResult, ConversationList, Metrics } from "@/lib/api";
import { explain, rupees } from "@/lib/labels";
import { useLive } from "@/lib/use-api";

const UNKNOWN = "Not known yet";
const LIMIT = 10; // the spend per rescued shipment that Ritu asked about, in rupees

export function Overview() {
  const { data: m, failed } = useLive<Metrics>("/operations/metrics", "both");
  if (!m) return <Empty title={failed ? "The numbers could not be loaded" : "Loading the numbers…"} />;

  return (
    <div className="mt-6 space-y-10">
      {m.waiting_for_person > 0 && <Queue total={m.waiting_for_person} />}

      <section aria-label="Main numbers" className="grid grid-cols-2 gap-px overflow-hidden rounded border border-line bg-line md:grid-cols-3 xl:grid-cols-6">
        <Tile name="NDRs received" value={count(m.ndrs)} note={plural(m.shipments, "shipment")} />
        <Tile name="Chats opened" value={count(m.conversations)} note={`${plural(m.replied, "customer")} replied`} />
        <Tile name="Response rate" value={percent(m.response_rate)} note="Customers who replied" />
        <Tile name="Deliveries booked" value={count(m.booked)} note="Confirmed by the TMS" />
        <Tile
          name="Rescued"
          value={m.delivered === null ? "–" : count(m.delivered)}
          note={m.delivered === null ? UNKNOWN : "Reported delivered"}
        />
        <Tile name="Returned (RTO)" value={count(m.returned)} note="Confirmed by the TMS" />
      </section>

      {!m.delivery_signal && (
        <p className="rounded bg-warn-soft px-4 py-3 text-sm font-semibold text-warn">
          The TMS has not told us when a parcel is delivered.
        </p>
      )}

      <div className="grid items-start gap-x-12 gap-y-10 xl:grid-cols-2">
        <Journey m={m} />
        <section>
          <h2 className="font-semibold">Booked deliveries</h2>
          <Rows
            rows={[
              ["Booked in total", count(m.booked), "The TMS confirmed the slot"],
              ["Slot still ahead", count(m.upcoming), "Scheduled, not attempted yet"],
              ["Slot passed, no result", count(m.awaiting_result), "Pending: the TMS has reported nothing"],
              ["Delivered", m.delivered === null ? UNKNOWN : count(m.delivered), "Reported delivered by the TMS"],
              ["Failed again", count(m.failed), "A newer failed attempt, or returned after booking"],
            ]}
          />
        </section>

        <section>
          <h2 className="font-semibold">Pilot targets</h2>
          <Rows
            rows={[
              ["Reattempt success", percent(m.success_rate), "Target above 70%. Delivered ÷ (delivered + failed again)"],
              ["RTO rate", percent(m.rto_rate), "Target below 24%, was 31%. Returned ÷ (returned + delivered)"],
              ["Median time to resolve", minutes(m.median_minutes_to_resolve), "Target under 2 hours. Failed attempt to TMS confirmation"],
              ["Contacted within 30 minutes", percent(m.contacted_in_30_min), "Chats opened within 30 minutes of the failed attempt"],
              ["First reply after", minutes(m.average_minutes_to_reply), "Average, from the first message to the customer's reply"],
            ]}
          />
        </section>
        <section>
          <h2 className="font-semibold">Who resolved it</h2>
          <Rows
            rows={[
              ["Assistant alone", count(m.resolved_by_assistant), "Booked or returned, and no operator took part"],
              ["With an operator", count(m.resolved_with_person), "An operator had the chat or recorded the choice"],
              ["Waiting for a person", count(m.waiting_for_person), "In the queue now"],
            ]}
          />
        </section>
      </div>

      <Brands rows={m.brands} />
      <Money m={m} />
    </div>
  );
}

const QUEUE_COLUMNS = [{ name: "Customer" }, { name: "Brand" }, { name: "Why" }, { name: "Quiet for", right: true }];

/** Who to help first: the chats that have been quiet longest. */
function Queue({ total }: { total: number }) {
  const { data } = useLive<ConversationList>("/operations/conversations?agent=waiting&order=oldest&limit=5", "chats");
  return (
    <section>
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 className="font-semibold">Waiting for a person ({count(total)})</h2>
        <Link href="/conversations?agent=waiting" className={`text-sm ${LINK}`}>
          Open the queue
        </Link>
      </div>
      <Table label="Waiting longest" columns={QUEUE_COLUMNS} dimmed={!data}>
        {data?.items.map((chat) => (
          <tr key={chat.ndr_id}>
            <td className="whitespace-nowrap">
              <Link href={`/conversations/view?ndr=${encodeURIComponent(chat.ndr_id)}`} className={LINK}>
                {chat.customer_name || "No name"}
              </Link>
            </td>
            <td className="whitespace-nowrap">{chat.brand}</td>
            <td className="min-w-52">
              {chat.handoff_reason ? explain(chat.handoff_reason) : "A colleague returned it to the queue."}
            </td>
            <td className="text-right">
              <RelativeTime short value={chat.last_message_at} />
            </td>
          </tr>
        ))}
      </Table>
    </section>
  );
}

const BRAND_COLUMNS = [
  { name: "Brand" },
  { name: "NDRs", right: true },
  { name: "Chats", right: true },
  { name: "Replied", right: true },
  { name: "Booked", right: true },
  { name: "Delivered", right: true },
  { name: "Failed again", right: true },
  { name: "Returned", right: true },
];

function Brands({ rows }: { rows: BrandResult[] }) {
  if (rows.length === 0) return null;
  return (
    <section>
      <h2 className="font-semibold">Results by brand</h2>
      <Table label="Results by brand" columns={BRAND_COLUMNS}>
        {rows.map((row) => (
          <tr key={row.brand}>
            <td className="whitespace-nowrap">
              <Link
                href={`/ndrs?${new URLSearchParams({ brand: row.brand })}`}
                className={LINK}
              >
                {row.brand}
              </Link>
            </td>
            {[row.ndrs, row.conversations, row.replied, row.booked, row.delivered, row.failed, row.returned].map(
              (value, index) => (
                <td key={index} className={`text-right tabular-nums ${value ? "" : "text-muted"}`}>
                  {value === null ? "–" : count(value)}
                </td>
              ),
            )}
          </tr>
        ))}
      </Table>
      {rows[0].delivered === null && (
        <p className="mt-2 text-xs text-muted">– means not known yet: the TMS has not named a delivered status.</p>
      )}
    </section>
  );
}

function Tile({ name, value, note }: { name: string; value: string; note: string }) {
  return (
    <div className="flex flex-col bg-background px-4 py-3.5">
      <h2 className="text-sm text-muted">{name}</h2>
      <p className="mt-1 text-2xl font-semibold tracking-tight">{value}</p>
      <p className="mt-1 text-xs text-muted">{note}</p>
    </div>
  );
}

/** Each step as a share of the chats, so the biggest loss is easy to see. */
function Journey({ m }: { m: Metrics }) {
  const steps: [string, number | null][] = [
    ["Chat opened", m.conversations],
    ["Customer replied", m.replied],
    ["Delivery booked", m.booked],
    ["Delivered", m.delivered],
  ];
  const most = Math.max(1, ...steps.map(([, value]) => value ?? 0));
  return (
    <section>
      <h2 className="font-semibold">From chat to delivery</h2>
      <table aria-label="From chat to delivery" className="mt-3 w-full text-sm">
        <tbody>
          {steps.map(([name, value]) => (
            <tr key={name}>
              <th scope="row" className="w-36 py-2 pr-3 text-left font-normal">
                {name}
              </th>
              <td className="py-2">
                {value === null ? (
                  <span className="text-muted">{UNKNOWN}</span>
                ) : (
                  <span className="flex items-center gap-2">
                    <span
                      aria-hidden="true"
                      className="h-5 rounded-r bg-accent"
                      style={{ width: `${(value / most) * 80}%`, minWidth: value ? 3 : 0 }}
                    />
                    <span className="tabular-nums">{count(value)}</span>
                  </span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-xs text-muted">Bookings recorded by staff without a chat are included.</p>
    </section>
  );
}

function Money({ m }: { m: Metrics }) {
  const { rto_cost_low: low, rto_cost_high: high, delivered } = m;
  const complete = m.human_cost !== null; // without it, the cost is only the AI and must not pass as the whole
  const what = complete ? "Cost" : "AI cost";
  return (
    <section>
      <h2 className="text-lg font-semibold">Is more than ₹{LIMIT} per rescued shipment justified?</h2>
      <p className="mt-1.5 max-w-3xl text-sm text-muted">
        A return costs the brand {rupees(low, 0)} to {rupees(high, 0)} in freight (client brief). So ₹{LIMIT} pays for
        itself if at least 1 in {Math.floor(low / LIMIT)} rescued parcels would otherwise have come back. How many would
        have been delivered anyway can only be measured against a group of NDRs handled the old way.
      </p>
      <div className="mt-5 grid items-start gap-x-12 gap-y-8 xl:grid-cols-2">
        <div>
          <h3 className="text-sm font-medium">Measured so far</h3>
          <Rows
            rows={[
              [`${what} per rescue`, money(m.cost_per_rescue), `${what} so far ÷ shipments delivered`],
              [`${what} per booked delivery`, money(m.cost_per_booking), `${what} so far ÷ deliveries booked. Not all will succeed`],
              ["AI cost", money(m.ai_cost), `${plural(m.ai_calls, "call")}, at the provider's list price`],
              [
                "Operator cost",
                money(m.human_cost),
                m.human_cost === null
                  ? `${plural(m.human_chats, "chat")} taken over. Set HUMAN_COST_PER_CHAT_INR to include them`
                  : `${plural(m.human_chats, "chat")} taken over, at a set cost per chat`,
              ],
              [
                "Return cost avoided",
                delivered === null ? UNKNOWN : `${rupees(delivered * low, 0)} to ${rupees(delivered * high, 0)}`,
                "Estimate: delivered × freight, if all would have come back",
              ],
              ["Order value rescued", m.rescued_value === null ? UNKNOWN : rupees(m.rescued_value, 0), "Cash on delivery value of delivered parcels"],
              ["Order value still open", rupees(m.booked_value, 0), "Booked parcels without a result"],
            ]}
          />
          <p className="mt-2 text-xs text-muted">
            Not included: hosting and messaging{m.human_cost === null && ", and operator time"}. WhatsApp messages would add
            to this.
          </p>
        </div>
        <div>
          <h3 className="text-sm font-medium">{what} of one rescue, by success rate</h3>
          {m.cost_per_booking === null ? (
            <p className="mt-3 text-sm text-muted">This needs at least one booked delivery.</p>
          ) : (
            <table className="mt-3 w-full text-sm">
              <thead>
                <tr className="border-b border-line text-left text-muted">
                  <th className="py-2 font-normal">If this share is delivered</th>
                  <th className="py-2 text-right font-normal">{what} per rescue</th>
                  {complete && <th className="py-2 text-right font-normal">Under ₹{LIMIT}?</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {[0.3, 0.5, 0.7, 0.9].map((rate) => {
                  const cost = m.cost_per_booking! / rate;
                  return (
                    <tr key={rate}>
                      <td className="py-2">
                        {percent(rate)}
                        {rate === 0.7 && " (pilot target)"}
                      </td>
                      <td className="py-2 text-right tabular-nums">{rupees(cost)}</td>
                      {complete && (
                        <td className="py-2 text-right">
                          <Tag tone={cost <= LIMIT ? "good" : "warn"}>{cost <= LIMIT ? "Yes" : "No"}</Tag>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
          <p className="mt-2 text-xs text-muted">A projection from the measured cost per booking, not a result.
            {!complete && ` Operator time is missing, so this cannot be compared with ₹${LIMIT} yet.`}
          </p>
        </div>
      </div>
    </section>
  );
}

function Rows({ rows }: { rows: [string, string, string][] }) {
  return (
    <dl className="mt-3 divide-y divide-line text-sm">
      {rows.map(([name, value, note]) => (
        <div key={name} className="grid grid-cols-[1fr_auto] gap-x-6 py-2.5">
          <dt>
            {name}
            <span className="block text-xs text-muted">{note}</span>
          </dt>
          <dd className={`text-right tabular-nums ${value === UNKNOWN ? "text-muted" : "font-medium"}`}>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

const count = (value: number) => value.toLocaleString("en-IN");
const plural = (value: number, word: string) => `${count(value)} ${word}${value === 1 ? "" : "s"}`;
const money = (value: number | null) => (value === null ? UNKNOWN : rupees(value));
const percent = (value: number | null) => (value === null ? UNKNOWN : `${Math.round(value * 100)}%`);

function minutes(value: number | null): string {
  if (value === null) return UNKNOWN;
  if (value < 1) return "Under 1 minute";
  if (value < 120) return plural(Math.round(value), "minute");
  return value < 2880 ? `${(value / 60).toFixed(1)} hours` : `${Math.round(value / 1440)} days`;
}
