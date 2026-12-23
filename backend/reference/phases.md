# Implementation Phases

One phase at a time. Each needs approval before it starts, and its tests must pass before the next.
Paths are relative to `backend/`. The TMS contract is in `../../docs/tms-api-notes.md`.

| Phase | Status |
|---|---|
| 0. Confirm the TMS contract | Done |
| 1. TMS client | Done |
| 2. Ingestion | Done |
| 3. Rules and TMS writes | Done |
| 4. Conversations and AI | Done |
| 5. Evaluation | Not started |
| 6. Operations API | Not started |
| 7. Deploy and rehearse | Not started |

## Folder structure

Organised by component. Folders are created only when their phase starts.

```
backend/
  main.py              FastAPI entry point
  core/                shared config and database setup
  integrations/        external services
    tms/               TMS client (done)
    ai/                Sarvam client (done)
  api/                 one folder per API component
    ndrs/              ingestion, webhook
    cases/             rescue rules and TMS writes (done)
    conversations/     customer chat, address privacy (done)
    operations/        login, takeover, metrics (Phase 6)
  migrations/          database schema changes (Alembic)
  tests/
  scripts/
```

Each `api/` component holds its own files as needed: `routes.py` (endpoints), `service.py` (logic), `models.py` (tables), `schemas.py` (request and response shapes).

The frontend is a separate Next.js app in `frontend/`. It covers what the backend supports so far (Phases 2 to 4) and grows with each phase. The backend only exposes JSON APIs for it.

## Phase 0: Confirm the TMS contract (done)

- **Objective:** replace undocumented behaviour with observed behaviour.
- **Built:** `scripts/create_tenant.py`, `docs/tms-api-notes.md`.
- **Still unverified:** webhook payload, Sunday rejection inside the date window, whether a write that returns 500 can take effect, any "paid" or "delivered" signal.

## Phase 1: TMS client (done)

- **Objective:** one safe path for every TMS call.
- **Built:** `core/config.py`, `integrations/tms/{client,models,rate_limit,feed}.py`, `scripts/fetch_ndrs.py`, and their tests.
- **Endpoints:** NDR feed, shipment, pincode, reattempt, address, payment-mode, RTO, opt-out.
- **Behaviour:** 28 calls/minute, of which polling may use 20. Up to 5 attempts with the same idempotency key. Errors carry `outcome_unknown` when a write may have been applied. A `Retry-After` over 120s fails instead of retrying early.
- **Writes:** used only by `api/cases/writer.py`.
- **Feed reader:** `feed.py` repeats scans and merges by NDR ID until a clean scan finds nothing new. An empty feed needs two clean scans, and a feed with rejected records never counts as settled. It returns partial results on failure and rejects records without a usable `ndr_id` or `awb`. It cannot prove that every open NDR was found.
- **Not in this phase:** full record validation, saved quarantine, storage, continuous polling.

## Phase 2: Ingestion (done)

- **Objective:** store every NDR exactly once.
- **Built:** `main.py`, `core/db.py`, `api/ndrs/{models,schemas,service,poller,routes}.py`, `migrations/`, `docker-compose.yml`, and their tests.
- **TMS endpoints:** `GET /v1/ndr`. `POST /v1/sandbox/ndr` was used by hand to test arrival time.
- **Data:** `ndr_events` (unique tenant + NDR ID), `ingestion_runs`, `ndr_quarantine`.
- **Polling:** a full scan every 5 minutes, and a check of the last pages every minute in between. Each page is saved in its own transaction. An interrupted or failed scan restarts from page 1.
- **Validation:** structure first, then usable values (phone number, attempt time not in the future). An unknown reason code or language is stored with a warning, because the shipment can still be rescued. A blank or wrong address is stored, because that is often why delivery failed.
- **Quarantine:** keeps IDs, reasons and a hash, never the record. The TMS remains the source, so a record fixed there is accepted by the next scan.
- **Webhook:** `POST /ndrs/webhook` ignores the body, because its format and signature are undocumented. It only triggers an early check. Registration waits for a public URL in Phase 7.
- **API:** `/ndrs`, `/ndrs/ingestion`, `/ndrs/quarantine`, `/health`. No customer data is returned until there is a login (Phase 6).
- **Known limits:**
  - Run one server process per API key.
  - An NDR that closes before any scan reads it is never stored.
  - A stored NDR is not updated or marked closed when the TMS changes it. Phase 3 checks the shipment before acting.
- **Out of scope:** customer contact.

## Phase 3: Rules and TMS writes (done)

- **Objective:** prove the riskiest part before adding AI.
- **Built:** `api/cases/{rules,models,schemas,service,writer,routes}.py`, `core/deps.py`, migration `0002`, their tests, and the Cases screens in `frontend/`.
- **TMS endpoints:** shipment, pincode and all five writes.
- **Data:** `rescue_cases`, `tms_operations`, `opt_outs`, `audit_events`. A case is created when a choice or STOP is recorded, not at ingestion.
- **How a write works:** `service.py` checks the rules and saves each operation with its idempotency key. `writer.py` reads the shipment, skips what is already in place, and sends the rest in order. A case is `resolved` only after the TMS confirms the booking or RTO.
- **Rules the TMS does not enforce:**
  - One reattempt or one RTO per NDR, by database constraint. A different choice later goes to operations.
  - Nothing is written unless the shipment status is still `NDR`, so no booking after RTO or over someone else's booking.
  - No slot that has already passed today, checked again just before sending.
  - House number, landmark and RTO reason are required. RTO also needs `confirmed: true`.
  - An address fix or prepaid switch does not schedule a delivery, so a slot is required and booked too.
  - Only the latest NDR of a shipment can be acted on.
- **STOP:** the phone number is suppressed in the same transaction. The TMS opt-out is sent after any saved writes, because it blocks later ones.
- **Failures:** retried with the same key after 30 seconds, doubling to 15 minutes. A rejected write stops the rest and goes to operations. A wrong API key is retried, because it is not the customer's fault.
- **API:** `GET /cases`, `/cases/slots`, `/cases/{ndr_id}`; `POST /cases/{ndr_id}/resolution` and `/cases/{ndr_id}/opt-out`.
- **Assumptions to confirm:**
  - Slot hours. The client gave none, so a slot counts as passed at 12:00, 16:00 and 20:00 IST (`rules.py`).
  - City. Customers do not give one with a new address, so the current city is kept.
- **Known limits:**
  - No login until Phase 6, so the POST endpoints must not be public before then.
  - Retries have no final limit. A booking stops when its slot passes; an RTO or opt-out keeps trying.
  - The payment link is not stored with the case. The chat reads it from the shipment and stores it only in the message to the customer.
- **Out of scope:** free-text understanding, contacting customers.

## Phase 4: Conversations and AI (done)

- **Objective:** a full chat in English, Hindi, Hinglish and Tamil.
- **Built:** `integrations/ai/sarvam.py`, `api/conversations/{privacy,flow,wording,agent,routes,models,schemas}.py`, migration `0003`, their tests, and the customer chat in `frontend/`, on each case page and at `/chat`.
- **AI:** Sarvam `sarvam-105b`, reasoning off, strict JSON. It picks an intent, day, slot and language from fixed lists. It never writes a reply and never decides.
- **Live check on 2026-12-24:** 39 of 39 hand-written messages understood across the four languages, about 0.2 seconds and ₹0.0065 per message. This is a small check, not the Phase 5 evaluation.
- **Data:** `conversations`, `messages`, `llm_calls` (tokens and cost, never content).
- **How it works:** the API saves each customer message, and `agent.py` answers it. `flow.py` decides, `wording.py` holds every sentence. The customer always says yes to a summary before anything is written, and is told "confirmed" only after the TMS confirms.
- **Without the AI:** every step has buttons, so the chat works during an outage or without a key.
- **Privacy:**
  - Any message that may hold an address stays on our server and is read by `privacy.py`. Phone numbers, links and the customer's name are removed from the rest.
  - An address with no number, no address word and no word from the stored address cannot be recognised, and would be sent. This is the remaining risk.
  - The chat token travels in a header, and after the `#` in the link, so it is not in server logs.
- **Contact:** every NDR whose attempt was in the last 6 hours gets a chat automatically. Older ones only from the console.
- **STOP:** recognised by fixed rules before the AI. One confirmation, then silence for that phone number.
- **No reply:** one reminder after 45 minutes, operations at 90 minutes. The customer is not told about the handover.
- **Goes to operations:** asks for a person, abuse, three messages in a row not understood, a change after booking, address and online payment together, no reply.
- **Known limits:**
  - No SMS or WhatsApp, so the chat link is not sent to anyone. "Contacted" means the chat is ready.
  - Operations cannot read or answer chats until Phase 6.
  - `POST /conversations` hands out chat tokens without a login until Phase 6.
  - Hindi, Hinglish and Tamil sentences need a check by a native speaker.
- **Out of scope:** WhatsApp, voice, Gemini (only if Phase 5 shows Sarvam is not good enough).

## Phase 5: Evaluation

- **Objective:** choose the AI provider on evidence.
- **Build:** `eval/run.py`, `eval/hard_cases.jsonl`, report.
- **Endpoints:** AI providers only. The TMS is faked.
- **Depends on:** Phase 4 and both AI keys.
- **Data:** result files by case ID.
- **Notes:** only 209 of the 300 cases reach the AI. The rest are address, opt-out and no-reply cases. The set is templated, so add harder cases of our own.
- **Edge cases:** fix the clock to a Wednesday, because "day after tomorrow" on a Friday is a Sunday.
- **Accept when:** results are split by language and action, the 209 AI cases are scored separately, and there are no STOP or promise violations.
- **Out of scope:** model training.

## Phase 6: Operations API

- **Objective:** let the desk see every conversation and take over.
- **Build:** `api/operations/`: login, case list, conversation, takeover, handoff queue, metrics. The screens belong to `frontend/`.
- **Endpoints:** no new TMS endpoints.
- **Depends on:** Phases 3 and 4.
- **Data:** case owner, operators, audit entries.
- **Notes:** report "resolution written to TMS" separately from "delivered". Show AI cost separately from messaging, hosting and staff cost.
- **Edge cases:** bot replying during takeover, two operators on one case, messaging an opted-out customer.
- **Accept when:** takeover silences the bot immediately, and metrics match the database.
- **Out of scope:** roles, SSO.

## Phase 7: Deploy and rehearse

- **Objective:** a reliable public demo.
- **Build:** `Dockerfile`, deployment config, runbook, end-to-end script.
- **Endpoints:** `POST /v1/webhooks`, plus the full workflow.
- **Depends on:** all phases, the frontend, and an always-on host with Postgres.
- **Data:** production migration.
- **Edge cases:** restart mid-write, dropped webhook, TMS outage.
- **Accept when:** a new NDR goes from creation to a confirmed TMS write on the public URL.
- **Out of scope:** autoscaling.

## Open decisions

`CLAUDE.md` holds the approved business rules. The items below conflict with it or go beyond it, and are **not approved**.

| Question | Current rule | Gold data or proposal | Needed by |
|---|---|---|---|
| Slot hours | Not mentioned | Assumed to end at 12:00, 16:00 and 20:00 IST | Before go-live |

Approved on 2026-12-23:

- A customer who confirms "I don't want it anymore" is marked for RTO after one confirmation.
- A change to a booked slot goes to operations.

Approved on 2026-12-24:

- Off-topic messages are steered back to the delivery.
- STOP is confirmed once, then nothing more is sent.
- One reminder after 45 minutes without a reply, then operations at 90 minutes.
- No quiet hours.
- Customers without a known language start in English, then get the language they reply in.
