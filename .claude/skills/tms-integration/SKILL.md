---
name: tms-integration
description: Use when implementing or reviewing Dellivery TMS communication, including authentication, pagination, rate limits, retries, pincode validation, and idempotent writes.
---

# TMS Integration Skill

## Source of truth
The TMS documentation at `https://d2fx6o52qv8n2b.cloudfront.net/` is authoritative. Inspect it before implementation. Do not invent endpoint paths, authentication, request/response fields, or status semantics.

Maintain `docs/tms-api-notes.md` with exact endpoint/method, auth, headers, parameters, request and response examples (redacted), pagination, rate limits, errors, idempotency behavior, documentation reference, and unresolved questions.

## Client design
Use a small typed HTTP client (httpx is the current direction). Centralize base URL/authentication, timeouts, rate limiting, retry policy, response validation, and safe logging. Do not spread raw HTTP calls through business logic.

## Known constraints
- 30 requests per minute per API key.
- TMS may be slow and may return HTTP 500.
- NDR feed page size is 50.
- Webhooks may drop events; polling is required.
- TMS write operations require `Idempotency-Key`.
- A pincode validation endpoint exists.

## Retry policy
Retry only transient failures with bounded attempts and exponential backoff plus jitter. Respect `Retry-After` in full: if the wait is longer than we allow, fail instead of retrying early. Do not blindly retry permanent 4xx errors. Treat 401/403 as auth/authorization failures. A write timeout does not prove the TMS did not apply the operation.

## Idempotent writes — later phase
The client's write methods exist but no workflow uses them yet. The steps below apply when Phase 3 connects them.

1. Persist the intended logical operation and its idempotency key before sending.
2. Send the request with that key.
3. Reuse the exact same key when retrying the same logical operation.
4. Generate a new key only for a genuinely new operation.
5. After timeout, reconcile using a documented TMS status mechanism if available. Otherwise retain an unknown/pending state and follow the vendor's idempotency contract.

Never generate a fresh key for every retry.

## Privacy
Never log tokens, phone numbers, addresses, payment links, or full customer request/response bodies.

## Tests
Mock HTTP success, malformed response, timeout, 429, 500, 401/403, and permanent 4xx. Test rate limiting and idempotency. Do not call production endpoints from unit tests.
