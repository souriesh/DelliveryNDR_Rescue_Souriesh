# TMS API Notes

**Status:** Observed against a live sandbox tenant on 2026-12-23, except where marked *unverified*.

Base URL and vendor docs: https://d2fx6o52qv8n2b.cloudfront.net/ (a short text page with no response schemas).

## Basics

- **Auth:** `Authorization: Bearer <key>`. A missing or bad key returns 401 `UNAUTHORIZED`.
- **Create tenant:** `POST /v1/sandbox/tenants {"name"}` returns `tenant_id`, `api_key`, `ndr_events` (count). Use `backend/scripts/create_tenant.py`.
- **Key check:** `GET /v1/ndr?per_page=1`.
- **Errors:** `{"error": {"code", "message"}}`.
- **Rate limit:** 30 requests/minute/key. 429 `RATE_LIMITED` carries `Retry-After` in seconds (saw 3 and 42). The HTTP-date form has not been seen but is handled.
- **500s:** `INTERNAL` / "Upstream timeout", with no `Retry-After`. 8 of 67 calls in the read probe. None seen on about 40 writes, so whether a failed write may have been applied is *unverified*.

## NDR feed: `GET /v1/ndr`

Params: `status=open|closed`, `page`, `per_page` (capped at 50), or `awb`.

Envelope: `data`, `page`, `per_page`, `total`, `next_page` (null at the end).

Record: `ndr_id`, `awb`, `brand`, `reason_code`, `courier_remark`, `attempt_no`, `attempted_at` (UTC ISO), `payment_mode`, `cod_amount`, `customer{name, phone, preferred_language}`, `address{line1, city, pincode}`, `items[{sku, name, qty}]`.

- `status` is present on a record only in `?awb=` lookups.
- `preferred_language` is `en`, `hi`, `ta` or null in seeded data. Sandbox-created NDRs can also have `hinglish`.
- Reason codes seen: `CUSTOMER_NOT_REACHABLE`, `ADDRESS_ISSUE`, `FUTURE_DELIVERY_REQUESTED`, `CUSTOMER_REFUSED`, `COD_NOT_READY`.
- **Order:** seeded records are in `ndr_id` order, not time order. A newly created NDR appeared at the end, on the last page. This order is observed, not documented.
- **No snapshot or cursor:** the docs offer only `page` and `per_page`. On 2026-12-23, `sort`, `order`, `since`, `updated_since`, `cursor` and `after` were silently ignored. Leaving out `status` returns open NDRs only.
- **Pages shift:** scheduling a reattempt or RTO closes the NDR and removes it from `status=open`, so later records move up. A single scan can therefore skip records without an error. `backend/integrations/tms/feed.py` handles this with repeated scans.
- Seeded IDs look like `NDRD93A00001`, created ones like `NDRS987366BB`. Treat IDs as opaque text.
- An unknown status, unknown AWB or page past the end returns 200 with empty `data`, not an error.
- A corrected address does not appear in the feed. Read the shipment for the current address.

## Shipment: `GET /v1/shipments/{awb}`

Fields: `awb`, `brand`, `status`, `payment_mode`, `cod_amount`, `address` (plus `landmark` once set), `next_attempt{date, slot}` or null, `opted_out`, `timeline[{at, event, detail}]`, and `payment_link` once created. Unknown AWB: 404 `NOT_FOUND`.

- Statuses seen: `NDR`, `REATTEMPT_SCHEDULED`, `RTO_CONFIRMED`.
- Timeline events seen: `DELIVERY_FAILED`, `REATTEMPT_SCHEDULED`, `ADDRESS_UPDATED`, `PAYMENT_LINK_SENT`, `RTO_CONFIRMED`, `CUSTOMER_OPTED_OUT`.
- `timeline.detail` can contain the **address and payment link**. Never log it or send it to an AI provider.
- Use the timeline to reconcile a write that timed out.

## Writes: `POST /v1/shipments/{awb}/...`

All return 200 with `awb`, `status`, `next_attempt`, `address`, `payment_mode`, `payment_link`, `opted_out`.

| Path | Body | Effect | Rejections (422) |
|---|---|---|---|
| `reattempt` | `date`, `slot`, `note` | Status `REATTEMPT_SCHEDULED`, NDR closes | `BAD_DATE`, `BAD_SLOT` |
| `address` | `line1`, `landmark`, `city`, `pincode` | Address updated; **NDR stays open, nothing scheduled** | `NOT_SERVICEABLE` |
| `payment-mode` | `mode: prepaid` | `PREPAID_PENDING` and a `payment_link`; **nothing scheduled** | `BAD_MODE` |
| `rto` | `reason` | Status `RTO_CONFIRMED`, NDR closes | none seen |
| `opt-out` | `{}` | `opted_out: true`; NDR stays open | none seen |

### What the TMS does not protect against

We must enforce these ourselves:

- A second reattempt with a **new** key is accepted and replaces the first, leaving two bookings in the timeline.
- A reattempt is accepted after RTO.
- `date` = today with `slot` = morning was accepted at 14:11 IST.
- A missing `landmark` or RTO `reason` is accepted.
- After opt-out, reattempt and RTO return 409 `OPTED_OUT`. Any agreed resolution must be written **before** the opt-out call.

### Idempotency-Key

- A replay returns the original response with header `idempotent-replay: true`, and nothing is applied twice.
- Same key, different body: 200 with the **original** result. The new body is silently ignored.
- Same key, **different shipment**: 200 with the first shipment's result, and nothing is written to the second. Use one unique key per operation and check that the response `awb` matches.
- Five simultaneous requests with the same key made one booking; four came back as replays.
- A 422 does not consume the key.

## Pincode: `GET /v1/pincodes/{pincode}`

Returns `pincode`, `valid`, `serviceable`. It gives no city.

- `400021`: valid and serviceable. `110001`: valid, not serviceable. `40002`: `valid: false`.
- `999999` returns `valid: true, serviceable: false`, so rely on `serviceable`.
- Non-numeric input returns 404. Check the format locally first.

## Sandbox NDR: `POST /v1/sandbox/ndr`

Body: `reason_code`, `language`, `customer_name`. Returns 201 with one NDR record.

## Unverified

- Webhook registration response, event payload and signature. Needs a public URL.
- Sunday rejection inside the date window. On the probe date Sunday was also outside it, so the error was the general `BAD_DATE`. The docs state the rule.
- Any signal that a prepaid link was paid.
- Any status after `REATTEMPT_SCHEDULED`, such as delivered. On 2026-12-24, 10 closed shipments showed only `REATTEMPT_SCHEDULED` and `RTO_CONFIRMED`. `api/operations/outcomes.py` reads booked shipments after their slot and keeps whatever status it finds.
