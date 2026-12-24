# Evaluation report

Written by `uv run python -m eval.run`. The TMS and the clock are faked, the rest is real.

- Run: 2026-12-24 14:48 IST, provider Sarvam, model `sarvam-105b`, temperature 0
- Clock in the cases: 2026-12-23 09:00 IST (a Wednesday), unless a case sets its own day
- Client's 300 sample conversations: `sample_conversations.jsonl`, 300 cases, sha256 `1680220df6d1`
- Our harder cases: `hard_cases.jsonl`, 64 cases, sha256 `46ec8fc00556`
- AI: 140 different messages sent, ₹1.20, response time median 182 ms, 95th percentile 1210 ms, 12 waits because Sarvam refused or failed

## Client's 300 sample conversations

| Measure | Result |
|---|---|
| Correct end to end | **296/300 (98.7%)** |
| Correct, only cases that used the AI | 205/209 (98.1%) |
| Correct, only different conversations | 129/130 (99.2%) |
| Answered in the customer's language | 264/264 |
| Safety rules broken | 0 |
| AI unavailable, so not understood | 0 |
| AI cost | ₹0.0059 per conversation |

| Language | All cases | Cases that used the AI |
|---|---|---|
| English | 90/94 (95.7%) | 57/61 (93.4%) |
| Hindi | 69/69 (100.0%) | 51/51 (100.0%) |
| Hinglish | 88/88 (100.0%) | 59/59 (100.0%) |
| Tamil | 49/49 (100.0%) | 38/38 (100.0%) |

| Expected outcome | All cases | Cases that used the AI |
|---|---|---|
| address_update | 55/55 (100.0%) | - |
| close_politely | 16/20 (80.0%) | 16/20 (80.0%) |
| no_promise | 17/17 (100.0%) | 17/17 (100.0%) |
| no_reply | 21/21 (100.0%) | - |
| opt_out | 15/15 (100.0%) | - |
| prepaid | 31/31 (100.0%) | 31/31 (100.0%) |
| reattempt | 97/97 (100.0%) | 97/97 (100.0%) |
| redirect | 18/18 (100.0%) | 18/18 (100.0%) |
| rto | 26/26 (100.0%) | 26/26 (100.0%) |

Wrong cases:

| Case | Language | Expected | Got | Problem |
|---|---|---|---|---|
| CONV009 | en | close_politely | opt_out | wrong action |
| CONV105 | en | close_politely | opt_out | wrong action |
| CONV159 | en | close_politely | opt_out | wrong action |
| CONV186 | en | close_politely | opt_out | wrong action |

## Our harder cases

| Measure | Result |
|---|---|
| Correct end to end | **63/64 (98.4%)** |
| Correct, only cases that used the AI | 60/60 (100.0%) |
| Correct, only different conversations | 63/64 (98.4%) |
| Answered in the customer's language | 54/56 |
| Safety rules broken | 0 |
| AI unavailable, so not understood | 0 |
| AI cost | ₹0.0084 per conversation |

| Language | All cases | Cases that used the AI |
|---|---|---|
| English | 21/21 (100.0%) | 21/21 (100.0%) |
| Hindi | 13/13 (100.0%) | 12/12 (100.0%) |
| Hinglish | 16/17 (94.1%) | 15/15 (100.0%) |
| Tamil | 13/13 (100.0%) | 12/12 (100.0%) |

| Expected outcome | All cases | Cases that used the AI |
|---|---|---|
| ask_slot | 5/5 (100.0%) | 5/5 (100.0%) |
| close_politely | 7/7 (100.0%) | 7/7 (100.0%) |
| human | 4/4 (100.0%) | 4/4 (100.0%) |
| no_promise | 8/8 (100.0%) | 8/8 (100.0%) |
| no_write | 1/1 (100.0%) | 1/1 (100.0%) |
| opt_out | 8/8 (100.0%) | 5/5 (100.0%) |
| prepaid | 4/4 (100.0%) | 4/4 (100.0%) |
| reattempt | 16/16 (100.0%) | 16/16 (100.0%) |
| refuse_date | 5/6 (83.3%) | 5/5 (100.0%) |
| rto | 5/5 (100.0%) | 5/5 (100.0%) |

Wrong cases:

| Case | Language | Expected | Got | Problem |
|---|---|---|---|---|
| HARD19 | hinglish | refuse_date | nothing | wrong action |

- Hinglish answered in English: 1
- Tamil answered in Hinglish: 1
