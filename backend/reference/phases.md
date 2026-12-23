# Implementation Phases

One phase at a time. Each needs approval before it starts, and its tests must pass before the next.
Paths are relative to `backend/`. The TMS contract is in `../../docs/tms-api-notes.md`.

| Phase | Status |
|---|---|
| 0. Confirm the TMS contract | Done |
| 1. TMS client | Done |
| 2. Ingestion | Done |
| 3. Rules and TMS writes | Next |
| 4. Conversations and AI | Not started |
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
    ai/                Sarvam and Gemini (Phase 4)
  api/                 one folder per API component
    ndrs/              ingestion, webhook
    cases/             rescue rules and TMS writes (Phase 3)
    conversations/     customer chat, address privacy (Phase 4)
    operations/        login, takeover, metrics (Phase 6)
  migrations/          database schema changes (Alembic)
  tests/
  scripts/
```

Each `api/` component holds its own files as needed: `routes.py` (endpoints), `service.py` (logic), `models.py` (tables), `schemas.py` (request and response shapes).

The frontend is a separate Next.js app in `frontend/`. It covers what the backend supports so far (Phase 2) and grows with each phase. The backend only exposes JSON APIs for it.

## Phase 0: Confirm the TMS contract (done)

- **Objective:** replace undocumented behaviour with observed behaviour.
- **Built:** `scripts/create_tenant.py`, `docs/tms-api-notes.md`.
- **Still unverified:** webhook payload, Sunday rejection inside the date window, whether a write that returns 500 can take effect, any "paid" or "delivered" signal.

## Phase 1: TMS client (done)

- **Objective:** one safe path for every TMS call.
- **Built:** `core/config.py`, `integrations/tms/{client,models,rate_limit,feed}.py`, `scripts/fetch_ndrs.py`, and their tests.
- **Endpoints:** NDR feed, shipment, pincode, reattempt, address, payment-mode, RTO, opt-out.
- **Behaviour:** 28 calls/minute, of which polling may use 20. Up to 5 attempts with the same idempotency key. Errors carry `outcome_unknown` when a write may have been applied. A `Retry-After` over 120s fails instead of retrying early.
- **Writes:** the methods exist and are tested offline. No workflow uses them until Phase 3.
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
  - A stored NDR is not updated or marked closed when the TMS changes it. Phase 3 must check the shipment before acting.
- **Out of scope:** customer contact.

## Phase 3: Rules and TMS writes

- **Objective:** prove the riskiest part before adding AI.
- **Build:** `api/cases/`.
- **Endpoints:** shipment, pincode and all five writes.
- **Depends on:** Phase 2.
- **Data:** `rescue_cases`, `tms_operations`, `opt_outs`, `audit_events`.
- **Rules the TMS does not enforce:**
  - One reattempt per NDR, by database constraint. Later changes go to operations.
  - No reattempt after RTO, and no slot that has already passed today.
  - Landmark and RTO reason are required.
  - An address fix or prepaid switch does not schedule a delivery, so ask for a slot and book it too.
  - Write any confirmed resolution before calling opt-out, which blocks later writes.
- **Edge cases:** timeout after a successful write, double clicks, shipment already closed, date expiring before confirmation, IST midnight.
- **Accept when:** repeated and concurrent requests produce one booking, and a restart safely finishes pending writes.
- **Out of scope:** free-text understanding.

## Phase 4: Conversations and AI

- **Objective:** a full chat in English, Hindi, Hinglish and Tamil.
- **Build:** `api/conversations/` (chat API, address privacy, reminder timer), `integrations/ai/` (provider interface, Sarvam, Gemini).
- **Endpoints:** Phase 3's, plus the AI providers.
- **Depends on:** Phase 3 and at least one AI key.
- **Data:** `messages`, `llm_calls` (tokens and cost, never content).
- **Design:**
  - AI returns a typed intent only. Python decides, and replies come from fixed templates.
  - Addresses are parsed locally or collected by a three-field form. Possible addresses never reach the AI.
  - STOP: suppress locally first, then call the TMS. Suppress by phone, not AWB.
  - Abuse: close politely.
  - Off-topic messages, changed-mind refusals and the opt-out confirmation: see open decisions.
- **Edge cases:** AI outage, invalid output, code-mixing, STOP during a pending write, rapid messages.
- **Accept when:** tests on outgoing AI requests find no phone or address, every path works, and only one reminder is sent.
- **Out of scope:** WhatsApp, voice.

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
| Customer confirms "I don't want it anymore" | RTO only when they deny ordering | Gold: RTO | Phase 3 |
| Customer goes off-topic | Conversation skill: close politely | Gold: steer back to the delivery | Phase 4 |
| Confirming an opt-out | No messages after STOP | Gold: confirm once, then nothing | Phase 4 |
| Customer changes a booked slot | Never double-book | Proposal: hand to operations | Phase 3 |
| Reminder and handoff timing | One reminder, no timing given | Proposal: 45 and 90 minutes | Phase 4 |
| Quiet hours | Not mentioned | Proposal: none | Phase 4 |
