# Architecture — Dellivery NDR Rescue

## Purpose
This document records the intended high-level architecture. It is deliberately lightweight for a solo, time-boxed build. Update it when implementation decisions are confirmed.

## Technology direction
- Backend: Python + FastAPI
- Validation: Pydantic
- HTTP client: httpx
- Persistence: PostgreSQL
- ORM/migrations: SQLAlchemy + Alembic
- Tests: pytest
- Layout: `backend/` holds all server code, organised by component (see `backend/reference/phases.md`); `frontend/` is a separate Next.js app that uses the backend's JSON API through its own `/api` rewrite
- Customer channel for the pilot: web chat
- Backend runtime: one process, one replica, so all TMS calls share one rate limiter
- Deployment: containerized application, then cloud deployment

Do not add Redis, Kafka, Kubernetes, microservices, or a large agent framework unless a demonstrated requirement justifies the complexity.

## Logical components

### NDR ingestion
Polls the TMS NDR feed, accepts webhook events if configured, validates and normalizes records, deduplicates by NDR ID, persists valid events, quarantines invalid ones, and records each scan. The TMS offers only page numbers, so completeness comes from repeated scans and deduplication, not checkpoints.

### TMS client
Centralizes authentication, HTTP requests, pagination, rate limiting, retry/backoff, response parsing, and safe logging. Endpoint paths and schemas must come from vendor documentation.

### Database
PostgreSQL stores ingestion state and workflow state. Use migrations and database constraints. It holds NDR events, ingestion runs, quarantined events, rescue cases, TMS operations, opt-outs and audit events. It also holds conversations, messages and the cost of each AI call.

### Rescue workflow
`api/cases/service.py` checks a customer's choice against the business rules and records it as a case. `api/conversations/` contacts the customer.

### Conversation intelligence
`integrations/ai/sarvam.py` classifies one message at a time into fixed choices. `api/conversations/flow.py` decides what happens, and `wording.py` holds every reply. Messages that may hold an address never leave the server.

### TMS writeback
`api/cases/writer.py` is the only code that writes to shipments. It reads the shipment before each round, so it can safely run again after a timeout or restart.

Persist the logical operation and idempotency key before sending a write. Retries of the same operation reuse the same key.

### Operations console
Staff see every conversation, take one over, answer the customer and record a choice. There is no login: a person types their name, which only labels their chats, so the console must stay on a private network. `conversations.owner` decides who may speak: the assistant or one operator. Every change of control and every outgoing message locks the conversation first, and a control number lets the assistant notice that control changed while it was preparing an answer. The browser only talks to the Next.js app, which passes calls on to the backend, so no cross-origin access is allowed.

Outcomes are read from the TMS after a booked slot has passed. A booking, a delivery and a return are counted separately.

## Ingestion flow
1. Poll the documented NDR feed and retrieve pages using the documented pagination contract.
2. Persist run metadata. An interrupted scan restarts from page 1, because pages shift as NDRs close; deduplication makes this safe.
3. Validate each record structurally.
4. Apply business/data-quality checks.
5. Quarantine unusable records with a reason; do not discard an entire page because one record is invalid.
6. Insert valid records with a database uniqueness constraint on NDR identity.
7. Same NDR ID means the same incident; a different NDR ID for the same AWB may be a new incident.
8. Mark accepted records ready for the next phase only after persistence succeeds.

## Reliability principles
- Expect at-least-once event delivery because polling and webhooks may overlap.
- Database uniqueness makes ingestion idempotent.
- NDR event deduplication is separate from TMS write idempotency.
- Do not mark a scan complete until every record is persisted or quarantined.
- Retry transient failures with bounded backoff.
- Apply the 30 requests/minute/key TMS rate limit.

## Privacy and security
Keep customer PII out of third-party AI prompts and logs. Avoid raw-payload logging. Store only data required for the workflow. Restrict access to customer data and enforce STOP suppression before outbound communication.

## Open decisions
The TMS contract is recorded in `docs/tms-api-notes.md`. Webhook payload and signature, AI provider, hosting, and retention policy must be confirmed.
