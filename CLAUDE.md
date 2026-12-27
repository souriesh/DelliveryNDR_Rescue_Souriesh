# Dellivery NDR Rescue — Claude Code Instructions

## Project goal
Build a reliable NDR rescue system for Dellivery. When a COD delivery attempt fails, ingest the NDR, contact eligible customers quickly, understand the issue, offer only permitted resolutions, and write confirmed outcomes back to the TMS. Operations staff must be able to inspect conversations and take over.

This is a solo, time-boxed hackathon project. Prefer a small, understandable, testable implementation over elaborate architecture.

## Read before coding
- `docs/discovery.md` — the discovery note (M1). Keep it within 2 pages.
- `docs/discovery-log.md` — detailed findings, decisions, open questions and progress.
- `docs/architecture.md` — architecture direction and boundaries.
- Relevant skills under `.claude/skills/`.

Do not invent TMS endpoints, payload schemas, authentication methods, status values, or response fields. Inspect `https://d2fx6o52qv8n2b.cloudfront.net/` first. Record confirmed contracts in `docs/tms-api-notes.md`.

## Working rules
1. Work incrementally and implement only the requested phase.
2. Inspect the repository before changing it; follow existing conventions.
3. State a short plan, then make the smallest coherent change.
4. Do not create fake or placeholder integrations that appear functional.
5. Do not silently change business rules. Ask when requirements conflict or are unclear.
6. Run relevant tests and checks; report their actual results.
7. Keep code explicit and readable. Avoid unnecessary frameworks and dependencies.
8. Keep secrets in environment variables. Never commit `.env`, credentials, or tokens.
9. Do not fabricate Git history or claim tests passed unless run.

## Current priority
Phases, status and open decisions are in `backend/reference/phases.md`. Phases 1 to 6 are done. Phase 7 (deploy) is live and rehearsed: see `deploy/README.md`. One address serves the pages, the backend under `/api`, and the test hooks. Ask before creating or changing anything in AWS. Run the evaluation with `uv run python -m eval.run` after any change to the AI instructions.

All shipment writes go through `backend/api/cases/`. Do not call the TMS client's write methods from anywhere else.

There is no staff login, by decision of the user on 2026-12-24: neither the brief nor the TMS docs ask for one. Do not add one unless asked. The operator name is a label, not proof of identity. The shared staff password was removed on 2026-12-27, also by decision of the user, so the console is public: use sandbox data only. `core/door.py` only decides which web pages may call the backend from a browser. Only `api/conversations/control.py` changes who controls a chat, and every automatic message must check the owner while holding the conversation lock.

The client's test hooks are in `backend/api/evaluation/` (`POST /api/eval/conversations` and `/{id}/messages`). Never change their paths or fields. They are off unless `EVAL_ENDPOINTS=true`. Their TMS key stays in memory only, and their data lives under `eval-…` tenants.

Pages never poll. `core/live.py` tells open pages after each commit (server-sent events), so save through the app's own sessions. It works for one backend process only.

Settings per brand (tone, actions, languages) are edited in the console and stored in `brand_settings` (`backend/api/brands/`). `backend/core/brands.toml` holds the first settings. Read them with `load_rules`, never from the file directly. The client's test hooks use only the file, so console changes cannot break them. The client has given no brand rules, so real brands there differ in tone only. Do not switch off an action or language for a real brand without the client's rule.

Never count a booking as a rescue. Only a TMS status listed in `TMS_DELIVERED_STATUSES` means delivered.

Ingestion steps (done):
1. Inspect TMS docs and confirm authentication, NDR feed, pagination, schema, and errors.
2. Build a small TMS read client.
3. Parse and structurally validate records.
4. Apply business/data-quality validation.
5. Persist valid records and quarantine invalid ones.
6. Deduplicate by NDR ID.
7. Implement pagination by repeated scans, rate limiting, and retry/backoff. Do not resume from a saved page number: pages shift as NDRs close.
8. Add unit and integration tests.

## Non-negotiable business rules
- Reach eligible NDR customers within 30 minutes of failed attempt.
- Languages: English, Hindi, Hinglish (Roman script), Tamil. A customer can ask for one of them, and it then stays. For any other language, offer these four.
- Reattempts: today through 3 days ahead; no Sundays; slots are morning, afternoon, evening.
- A new address requires house number, landmark, and pincode. Validate every pincode through the TMS before writing.
- When only the pincode changes, keep the saved house, street and city, and ask for a landmark once. The customer may skip it (decided 2026-12-27). If the saved address has no house number, ask for a full address.
- A question such as "is my pincode serviceable?" is answered from the TMS and never opens the address form. The customer can always leave the form and keep the current address.
- COD-to-prepaid uses a payment link generated by the TMS.
- Never promise refunds, discounts, or free delivery.
- One reminder maximum for no response (after 45 minutes), then hand off to operations (at 90 minutes). If the customer writes after that and no person has taken the chat, the assistant answers again (decided 2026-12-27).
- STOP must call the opt-out endpoint and suppress future messages. One confirmation is sent, then nothing more. A clear STOP (`flow.is_stop`) counts at once. If only the AI reads a message as STOP, the customer is asked once first.
- If a customer insists they did not order, clarify once in case a family member placed it; if they still deny ordering, mark for RTO.
- End abusive conversations politely.
- Human takeover must remain possible.
- Never double-book a reattempt.

## TMS reliability rules
- NDR feed page size: 50.
- Webhooks can drop events; polling is also required.
- Rate limit: 30 requests/minute per API key.
- TMS may be slow or return HTTP 500.
- TMS write operations require `Idempotency-Key`.
- Reuse the same key for retries of the same logical operation. A genuinely new operation gets a new key.
- A timeout does not prove a write failed. Reconcile status if the documented API supports it.
- Use bounded retries/backoff for transient failures. Do not blindly retry permanent 4xx errors. Respect `Retry-After`.

## Data protection
- Do not send customer phone numbers or addresses to third-party AI providers. When a message may hold an address, only words from `api/conversations/common_words.py` are sent. Never add a name or a typical part of a street name there.
- The AI may word replies to small talk and general questions only. Each one passes `api/conversations/guard.py` and a second AI check first. Bookings, returns, dates, money, addresses and links are always fixed sentences.
- Voice is the one exception, for the demo only (decided 2026-12-27): a recording goes to Sarvam unfiltered. The page warns before every recording, and there is no microphone while we ask for an address. Before real customers use it, run the speech model on our own servers or switch it off. Replies read aloud never include an address, pincode or link (`api/conversations/speech.py`).
- Do not log raw customer payloads, phone numbers, addresses, tokens, or payment links.
- Apply STOP suppression before any outbound message.

## Dataset distinction
- `ndr_events.jsonl`: 2,000 NDR events seeded in the TMS; these drive the actual ingestion/rescue workflow.
- `sample_conversations.jsonl`: 300 offline evaluation cases with customer turns and gold outcomes. They are not real customers and are not linked to the 2,000 NDRs by AWB.
- Never compare the 2,000 NDR workflow outcomes directly against the 300 conversation gold labels.

## Definition of done
Business rules are implemented, edge cases are tested, data is protected, documentation is updated, and actual test/check results are reported.
