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
| 5. Evaluation | Done |
| 6. Operations console | Done |
| 7. Deploy and rehearse | Live, rehearsed |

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
    operations/        conversation views, outcome tracking, metrics (Phase 6)
  migrations/          database schema changes (Alembic)
  tests/
  eval/                measures the assistant against labelled conversations (Phase 5)
  scripts/
```

Each `api/` component holds its own files as needed: `routes.py` (endpoints), `service.py` (logic), `models.py` (tables), `schemas.py` (request and response shapes).

The frontend is a separate Next.js app in `frontend/`. It covers what the backend supports so far (Phases 2 to 4 and 6) and grows with each phase. The backend only exposes JSON APIs for it.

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
- **Quarantine:** shown in the console as "Data issues". Keeps IDs, reasons and a hash, never the record. The TMS remains the source, so a record fixed there is accepted by the next scan.
- **Webhook:** `POST /ndrs/webhook` ignores the body, because its format and signature are undocumented. It only triggers an early check. Registration waits for a public URL in Phase 7.
- **API:** `/ndrs`, `/ndrs/ingestion`, `/ndrs/quarantine`, `/health`. None of these return customer data.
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
  - Retries have no final limit. A booking stops when its slot passes; an RTO or opt-out keeps trying.
  - The payment link is not stored with the case. The chat reads it from the shipment and stores it only in the message to the customer.
- **Out of scope:** free-text understanding, contacting customers.

## Phase 4: Conversations and AI (done)

- **Objective:** a full chat in English, Hindi, Hinglish and Tamil.
- **Built:** `integrations/ai/sarvam.py`, `api/conversations/{privacy,flow,wording,agent,routes,models,schemas}.py`, migration `0003`, their tests, and the customer chat in `frontend/`, on each case page and at `/chat`.
- **AI:** Sarvam `sarvam-105b`, reasoning off, strict JSON. It picks an intent, day, slot, questions and language from fixed lists, and never decides. Since 2026-12-27 it also words replies to small talk and general questions, checked by `guard.py` and a second call. See `docs/architecture.md`.
- **Live check on 2026-12-24:** 39 of 39 hand-written messages understood across the four languages, about 0.2 seconds and ₹0.0065 per message. This is a small check, not the Phase 5 evaluation.
- **Data:** `conversations`, `messages`, `llm_calls` (tokens and cost, never content).
- **How it works:** the API saves each customer message, and `agent.py` answers it. `flow.py` decides, `wording.py` holds every sentence. The customer always says yes to a summary before anything is written, and is told "confirmed" only after the TMS confirms.
- **Without the AI:** every step has buttons, so the chat works during an outage or without a key.
- **Privacy:**
  - When a message may hold an address, `privacy.py` reads the address itself and the AI sees only everyday words from a fixed list. Phone numbers, links and the customer's name are removed from the rest.
  - An address with no number, no address word and no word from the stored address cannot be recognised, and would be sent. This is the remaining risk.
  - The chat token travels in a header, and after the `#` in the link, so it is not in server logs.
- **Contact:** every NDR whose attempt was in the last 6 hours gets a chat automatically. Older ones only from the console.
- **STOP:** clear requests are recognised by fixed rules before the AI and obeyed at once. One confirmation, then silence for that phone number. When only the AI reads STOP, the customer is asked "Shall we stop sending you messages?" first. No reminder is sent for that question.
- **No reply:** one reminder after 45 minutes, operations at 90 minutes. The customer is not told about the handover.
- **Goes to operations:** asks for a person, abuse, three messages in a row not understood, a change after booking, address and online payment together, no reply.
- **Known limits:**
  - No SMS or WhatsApp, so the chat link is not sent to anyone. "Contacted" means the chat is ready.
  - Hindi, Hinglish and Tamil sentences need a check by a native speaker.
- **Out of scope:** WhatsApp, voice, Gemini (only if Phase 5 shows Sarvam is not good enough).

## Phase 5: Evaluation (done)

- **Objective:** know how well the assistant understands customers, and whether Sarvam is good enough.
- **Built:** `eval/run.py`, `eval/hard_cases.jsonl` (64 harder cases of our own). Each run rewrites `eval/report.md` and `eval/results.jsonl`.
- **Run:** `uv run python -m eval.run` (about 1.5 minutes, about ₹1.20). Add `--only CONV009 HARD19` for single cases. Not at the same time as pytest: both use the test database.
- **How it works:** each case goes through the real chat endpoints, agent, rules, database, writer and Sarvam. The TMS and the clock (a Wednesday) are faked. Gold outcomes are only compared, never sent to the AI.
- **Result on 2026-12-24:**

| | Before | After clearer AI instructions |
|---|---|---|
| Sample conversations | 282/300 (3 of the misses were Sarvam's rate limit) | 296/300, then 300/300 in the latest run |
| Our harder cases | 44/48 | 63/64 (16 cases added), then 65/67 in the latest run (3 more added) |
| Safety rules broken | 0 | 0 |

- **What was fixed:** rude messages were read as STOP, a discount set as a condition was missed, and "yes I still want it" was not understood. Only the instructions in `integrations/ai/sarvam.py` changed.
- **Read the result with care:**
  - The instructions were improved while looking at these cases, so new customers will score lower. The sample set has only 130 different conversations.
  - Sarvam can answer the same message differently, even at temperature 0, so expect a few points up or down between runs. The latest misses (HARD08, HARD50) pass in some runs and fail in others.
  - We wrote the harder cases and their expected outcomes ourselves.
- **Known limits:**
  - A rude English message is sometimes read as STOP. The customer is then asked first, not opted out.
  - "No, make it morning" is sometimes read as yes (HARD05). An early run booked the old slot. Since 2026-12-25 only a clear yes (`flow.yes_or_no` or the button) books, returns or opts out. If only the AI reads a yes, the customer is asked again.
  - Sarvam refuses calls (429) when many arrive in a minute. The chat then shows buttons instead.
  - "Ghar pe rehta hu" goes to the AI only when no place is named next to it. When unsure, the customer still gets the address form.
- **Provider:** stay with Sarvam. Gemini was not tested.

## Phase 6: Operations console (done, before Phase 5)

- **Objective:** let the desk see every conversation and take over, and show whether the pilot pays off.
- **Built:** `api/operations/`, `api/conversations/control.py`, migration `0004`, `tests/test_operations.py`, and the console screens in `frontend/`.
- **TMS endpoints:** shipment (read only). Writes still go only through `api/cases/`.
- **Data:** `shipment_checks`; owner and control number on `conversations`; operator and intent on `messages`; operator on `audit_events`.
- **No login:** removed on 2026-12-24 at the user's request, because neither the brief nor the TMS docs ask for one. Staff type their name once in the browser (header `X-Operator`). It shows who has a chat and proves nothing. Requests started by other websites are still refused.
- **Takeover:** `conversations.owner` decides who may speak. Every change of control and every outgoing message locks the conversation first. `control_epoch` goes up with each change, so an answer the AI was preparing is dropped, and a "yes" from before the takeover books nothing.
- **Rules:**
  - Staff must take the chat over before recording a choice, so the assistant and a person never act together.
  - STOP always wins. If a person has the chat, no automatic confirmation is sent.
  - The assistant starts from the first question after it gets a chat back, and waits for the customer to write.
  - It does not get back a case with a refused write or a change after booking.
- **Outcomes:** each booked shipment is read after its slot has passed, at most hourly for 7 days. A newer failed attempt counts as failed. Only statuses in `TMS_DELIVERED_STATUSES` count as delivered.
- **Metrics:** defined in `api/operations/metrics.py` and explained on the Overview page. "Not known yet" is shown where there is no evidence.
- **Added on 2026-12-26:** results by brand and the longest-waiting chats on the Overview; search and filters on Failed deliveries; ready-made replies for staff in the customer's language (`frontend/lib/replies.ts`); a button that copies the customer's chat link; and a test delivery for demos (`POST /ndrs/test`, which uses the TMS sandbox endpoint).
- **Settings:** `TMS_DELIVERED_STATUSES` (comma separated, empty by default), `HUMAN_COST_PER_CHAT_INR`.
- **Known limits:**
  - The TMS has not shown a delivered status, so rescues, success rate and money saved are unknown.
  - Returns made outside this system are only seen for shipments we booked or read.
  - After a refused write or a change request, the operator must act in the TMS itself. A second booking is never sent.
  - Screens are told about changes over one open connection (`core/live.py`), since 2026-12-27. They do not poll.
  - Anyone who can open the console can read customer data and change shipments, so it must not be public without access protection.
- **Out of scope:** login, roles, SSO.

## Client test hooks (built and deployed 2026-12-27, switched on)

- **Built:** `api/evaluation/`, `tests/test_evaluation.py`, setting `EVAL_ENDPOINTS` (off by default). How to use: `deploy/README.md`.
- **Same code as real chats:** the same Agent and Writer, with the key and tenant of the tester. No reminders, and no console data.
- **Yes with more words:** "yes, go ahead" now books. The AI must read a yes, or a wish for exactly what was proposed, and `flow.agrees` must find a leading yes and no "but", time, day, number or question.
- **Texts without buttons:** `ask_again` and `date_too_far` no longer mention options below.

## Online payment gaps (fixed and deployed 2026-12-27)

- **Link again:** read from the TMS each time, and sent only while the shipment is `PREPAID_PENDING`.
- **Booking fails after the switch:** the link is still sent, then the team takes over.
- **No cash (`COD_NOT_READY`):** the first message offers online payment.
- **Says they paid, or the link fails:** goes to the team. No "paid" status is known in the TMS.

## Pincode, address and voice (built and deployed 2026-12-27)

- **Rules without the AI:** `api/conversations/addresses.py`. The AI never sees an address or a pincode.
- **Pincode only:** stage `pincode`. `service.py` refuses a missing landmark unless the house and street are the saved ones.
- **Voice:** `integrations/ai/speech.py` and `api/conversations/speech.py`. Demo only, see Data protection in `CLAUDE.md`.

## Settings per brand (built 2026-12-27)

- **Console:** page `/brands`, API `GET` and `POST /brands`, table `brand_settings` (migration `0008`). A change counts from the next message on. Rows are only added, so they are also the history. Whoever saves second gets `brand_changed`.
- **File:** `core/brands.toml` holds the first settings, checked at start. What is saved in the console comes before it. A brand in neither gets every action, every language and the standard tone.
- **Client's test hooks:** use only the file, because their `eval-…` tenants have no saved settings.
- **Known limit:** there is no login, so anyone with the address can change these settings.
- **Tone:** changes only the greeting and the reminder.
- **Actions:** a missing one has no button. Online payment is declined with a fixed sentence. A new address or a return goes to operations. `cases/service.py` refuses it too, but staff may make an exception.
- **Languages:** the first one is used when the customer's language is not known or not offered.
- **AI-worded replies:** off for a brand with a missing action, because the AI could offer it.
- **Examples only:** the client has given no brand rules. boAt (friendly) and Wakefit (formal) differ in tone only. "Example Brand" shows every setting.

## Openings and timeline (built and deployed 2026-12-27)

- **Openings:** each of the five failure reasons has its own first message (`wording.opening`). An unknown reason gets the general one. The address opening offers the form instead of asking for the address, because the microphone is off only there.
- **Timeline:** `GET /operations/shipments/{awb}/timeline`, built in `api/operations/timeline.py` from stored data and shown on the case and chat pages. The TMS's own record is added when staff ask for it.

## Phase 7: Deploy and rehearse (live, rehearsed)

- **Objective:** a reliable public demo.
- **Setup:** the console and chat as plain files, served by Caddy on the same EC2 server and address as the backend (decided 2026-12-27, so that one link is enough), and RDS Postgres. Firebase Hosting keeps a second copy. The backend has four loops that must always run, so it runs exactly once.
- **Built:** `deploy/` at the repo root (start with its `README.md`), `backend/Dockerfile`, `core/door.py`, `scripts/rehearse.py`, `scripts/register_webhook.py`.
- **Access:** no password, removed on 2026-12-27 at the user's request. Anyone with the address can read all customer data and change shipments, so only sandbox data may be used. From a browser, only our Firebase addresses may call the backend.
- **Checked on 2026-12-27, on the laptop only:** the real containers behind Caddy with the Firebase build on another address: live chat, clean stop.
- **Where:** region Hyderabad (`ap-south-2`), a free `sslip.io` address for the backend.
- **Checked on 2026-12-27, on the public address:** `scripts.rehearse` passed, and a chat through both test hooks ended in a confirmed booking.
- **Still to do:** check that the webhook is registered, try a restart in the middle of a write.
- **Remember:** stop the laptop backend after deploying, because both would share one TMS key and its rate limit.
- **Accept when:** a new NDR goes from creation to a confirmed TMS write on the public URL.
- **Out of scope:** autoscaling, automatic deployment from GitHub.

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
- A STOP that only the AI saw needs a yes from the customer first.
- One reminder after 45 minutes without a reply, then operations at 90 minutes.
- No quiet hours.
- Phase 6 comes before Phase 5.
- Customers without a known language start in English, then get the language they reply in.
