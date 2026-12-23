---
name: database
description: Use when designing, implementing, migrating, or reviewing PostgreSQL persistence and data integrity for Dellivery NDR Rescue.
---

# Database Skill

## Principles
- PostgreSQL is the source of truth for ingestion and workflow state.
- SQLAlchemy and Alembic are the current implementation direction.
- Use migrations for schema changes.
- Enforce critical invariants with database constraints.
- Keep the schema minimal for the current phase.

## Initial ingestion data
The initial schema may need NDR event records, ingestion run records, quarantine records, and tenant identity if applicable. Confirm exact NDR fields from TMS documentation before finalizing columns. Avoid unnecessary raw PII storage.

## Integrity rules
- Enforce unique NDR identity in the database. Use `(tenant_id, ndr_id)` for multi-tenant operation; document a single-tenant alternative.
- Do not make AWB globally unique for NDR events: one shipment can have multiple NDR incidents over time.
- Keep ingestion status and quarantine reason explicit.
- Use transactions so accepted records and scan status cannot become inconsistent.
- Design recovery so a crash does not permanently skip records.

## Later-phase data
Do not implement prematurely: conversations, rescue cases, opt-outs, TMS operations/idempotency keys, and audit events. For TMS operations, persist operation and key before external write; retries reuse the key.

## Testing
Test unique constraints, concurrent duplicate insertion, transaction rollback, interrupted-scan safety, migration upgrade, and downgrade where practical. Review migration effects on existing data.
