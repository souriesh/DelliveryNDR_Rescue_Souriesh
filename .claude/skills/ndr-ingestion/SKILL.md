---
name: ndr-ingestion
description: Use when implementing, reviewing, testing, or debugging NDR ingestion from Dellivery's TMS, including validation, deduplication, pagination, repeated scans, and quarantine.
---

# NDR Ingestion Skill

## Objective
Implement reliable ingestion of NDR records from the TMS. The current phase is ingestion only. Do not implement customer messaging, AI conversations, reattempt booking, or TMS writeback unless explicitly requested.

## Inspect the actual API contract first
Read `https://d2fx6o52qv8n2b.cloudfront.net/`. Confirm authentication, NDR feed path, query parameters, pagination, record schema, response envelope, error codes, and tenant requirements. The feed has no cursor or timestamp filter (checked 2026-12-23). Record exact findings in `docs/tms-api-notes.md`. Never guess endpoints, headers, token formats, or JSON fields.

## Pipeline
1. Fetch a page from the TMS.
2. Parse the response envelope.
3. Structurally validate each record using Pydantic models based on the documented schema.
4. Apply business/data-quality validation separately.
5. Normalize accepted records.
6. Persist accepted records with database-enforced deduplication.
7. Quarantine invalid records with safe, actionable reason codes.
8. Mark a scan complete only when every record in every page has been persisted or quarantined.

One invalid record must not prevent valid records in the same page from being processed.

## Structural vs business validation
Structural validation asks whether the payload has the expected shape and types. Business/data-quality validation asks whether the record can safely enter the workflow.

Consider checks supported by the confirmed schema: required identifiers present and nonblank, usable AWB/NDR ID, plausible phone format if expected, valid attempt number, parseable timestamp, unknown reason code handling, and required fields being usable.

Do not reject an optional field merely because it is absent. Do not invent validation rules that contradict the TMS contract. Keep unknown reason codes visible for review rather than silently mapping them.

## Deduplication
- NDR ID identifies an NDR incident; AWB identifies a shipment.
- Same NDR ID received again from polling/webhook is the same incident. Do not create a second incident/workflow.
- A different NDR ID for the same AWB may be a new failed attempt. Do not discard it solely because the AWB already exists.
- Enforce uniqueness in PostgreSQL, ideally `(tenant_id, ndr_id)` for multi-tenant operation. Document the tenant strategy.
- Handle concurrent inserts with the database constraint. An application-only check-then-insert is insufficient.

NDR deduplication is separate from idempotency for outbound TMS writes.

## Pagination and polling
The known feed page size is 50. Webhooks can drop events, so polling is required even if webhook ingestion is added. Follow the actual documented pagination mechanism. Record each scan and its outcome. Handle empty/repeated pages, interrupted runs, and restarts. Do not silently skip records because a page request failed.

The TMS has no cursor, snapshot, sort or time filter, and pages shift when NDRs close. Never resume from a saved page number: restart from page 1 and rely on deduplication. One scan can miss records without an error, so keep scanning. `backend/integrations/tms/feed.py` implements this and states what it does and does not guarantee.

## Rate limits and retries
- TMS limit: 30 requests per minute per API key.
- Use a conservative rate limiter shared by calls using the same key.
- Use bounded retries with exponential backoff and jitter for transient network failures, HTTP 429, and retryable 5xx responses.
- Respect `Retry-After` when present.
- Do not blindly retry permanent 4xx responses.
- Treat authentication failures as credential/configuration issues.
- Set connect and read timeouts. Never retry indefinitely.

## Quarantine
Quarantine records that cannot safely enter normal processing. Store source/run identifier, extractable NDR ID/AWB, validation reason code, concise explanation, and received timestamp. Store raw payload only if necessary and permitted. Avoid unnecessary PII. Quarantine must be inspectable and recoverable, not a silent discard bin.

## Cases to test
Malformed JSON/envelope; missing or blank fields; invalid types, timestamps, attempt numbers, phone formats; unknown reason codes; duplicate event via webhook and polling; same AWB with new NDR ID; timeout, 429, 500, authentication failure; empty/repeated pages; DB outage; crash mid-page; concurrent duplicate insert; restart after an interrupted scan; pages shifting during a scan.

## Observability and privacy
Log run IDs, page/cursor metadata, counts, durations, and safe error codes. Never log raw payloads, phone numbers, addresses, tokens, or payment links. Distinguish fetched, accepted, duplicate, quarantined, and failed counts.

## Definition of done
API behavior is based on inspected docs; valid records persist; invalid records are quarantined; duplicate NDR IDs cannot create duplicate incidents; new NDR IDs for an existing AWB remain eligible; pagination and interrupted-scan recovery, rate limits, retries, and PII-safe logging are tested.
