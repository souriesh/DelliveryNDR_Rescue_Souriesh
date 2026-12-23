---
name: evaluation
description: Use when building or running the offline evaluation harness for the 300 labelled customer conversation examples.
---

# Evaluation Skill

## Purpose
Evaluate conversation interpretation and resolution decisions against the 300 labelled sample conversations. These are offline test cases, not real customers.

## Dataset distinction
- `ndr_events.jsonl`: 2,000 NDR events seeded in the TMS; drives the actual ingestion/rescue workflow.
- `sample_conversations.jsonl`: 300 offline conversation examples with customer turns and gold expected outcomes.
- The 300 conversations are not real customers and are not linked to the 2,000 NDRs by AWB.
- Never compare the 2,000 NDR workflow outcomes directly with gold labels from the 300 sample conversations.

## Evaluation behavior
Read the dataset schema first. Feed customer turns in order. Use gold outcomes only for comparison, never as model input. Keep cases isolated and deterministic. Compare only fields defined by the dataset. Report overall accuracy and per-category/per-language breakdowns where supported, plus error breakdowns and failing case identifiers. Do not expose PII in reports.

## Date handling
Historical test cases must not depend on the machine's current date. Use a deterministic reference date from the fixture or explicit test configuration. The model may extract a relative phrase; deterministic Python logic resolves it and enforces business rules.

## Provider comparison
If comparing Sarvam and Gemini, run both on the same cases, prompts, and deterministic rules. Compare accuracy, latency, and cost where measurable. Do not claim one provider is better without actual results.

## Business rules to validate
No Sunday reattempts; reattempt only today through three days ahead; slots are morning, afternoon, evening; no refund/discount/free-delivery promises; STOP triggers opt-out; order denial follows the clarification path; abuse ends politely; one reminder maximum for no response.

## Output
Produce a reproducible report with dataset version, provider/model configuration, run timestamp, metrics, and errors. Never overwrite the gold dataset.
