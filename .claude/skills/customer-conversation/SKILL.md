---
name: customer-conversation
description: Use when implementing customer conversation handling, intent extraction, multilingual behavior, human handoff, or customer messaging rules.
---

# Customer Conversation Skill

## Scope
Use only when the customer conversation phase is explicitly requested. Do not implement during initial NDR ingestion.

## Languages
Support English, Hindi, Hinglish (Roman script), and Tamil. Preserve the customer's language where practical and handle code-mixed messages.

## AI vs deterministic backend
AI may interpret language and extract structured intent. Python business logic validates the intent and enforces operational rules. A model must never directly authorize an invalid TMS operation.

For relative dates, the model may extract a phrase such as `tomorrow` or `day_after_tomorrow`; deterministic code resolves it using `Asia/Kolkata` and a known reference date. Ambiguous expressions such as “kal” should trigger clarification when context cannot disambiguate.

## Allowed resolution paths
- New delivery attempt within date and slot rules.
- Address correction after collecting house number, landmark, and pincode and validating the pincode through TMS. When only the pincode changes, the saved house and street are kept and the landmark is optional.
- COD-to-prepaid using a TMS-generated payment link.
- RTO when the customer confirms they did not order after one clarification.
- Polite close for abusive conversations. Steer off-topic messages back to the delivery.
- Human handoff when a case cannot be safely resolved.

## Hard rules
- Never promise refunds, discounts, or free delivery.
- Never claim a reattempt is booked before TMS confirms it.
- One reminder maximum for no response, then hand off.
- STOP invokes opt-out. It is confirmed once, then all future messages are suppressed.
- Human takeover must be available.
- Never send customer phone numbers or addresses to third-party AI providers.
- Redact/minimize PII in logs.

## Structured output
Use a typed schema with explicit action and required fields. Reject or clarify incomplete outputs. Do not infer missing address components or fabricate dates/slots. Validate all outputs before external side effects.
