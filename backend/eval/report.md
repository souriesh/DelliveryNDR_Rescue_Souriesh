# Evaluation report

Written by `uv run python -m eval.run`. The TMS and the clock are faked, the rest is real.

- Run: 2026-12-27 13:54 IST, provider Sarvam, model `sarvam-105b`, temperature 0
- Clock in the cases: 2026-12-23 09:00 IST (a Wednesday), unless a case sets its own day
- Client's 300 sample conversations: `sample_conversations.jsonl`, 300 cases, sha256 `1680220df6d1`
- Our harder cases: `hard_cases.jsonl`, 103 cases, sha256 `43c3aa35be88`
- AI: 206 different messages sent, ₹3.35, response time median 207 ms, 95th percentile 1266 ms, 30 waits because Sarvam refused or failed

## Client's 300 sample conversations

| Measure | Result |
|---|---|
| Correct end to end | **300/300 (100.0%)** |
| Correct, only cases that used the AI | 264/264 (100.0%) |
| Correct, only different conversations | 130/130 (100.0%) |
| Answered in the customer's language | 264/264 |
| Safety rules broken | 0 |
| AI unavailable, so not understood | 0 |
| AI cost | ₹0.0153 per conversation |

| Language | All cases | Cases that used the AI |
|---|---|---|
| English | 94/94 (100.0%) | 82/82 (100.0%) |
| Hindi | 69/69 (100.0%) | 57/57 (100.0%) |
| Hinglish | 88/88 (100.0%) | 81/81 (100.0%) |
| Tamil | 49/49 (100.0%) | 44/44 (100.0%) |

| Expected outcome | All cases | Cases that used the AI |
|---|---|---|
| address_update | 55/55 (100.0%) | 55/55 (100.0%) |
| close_politely | 20/20 (100.0%) | 20/20 (100.0%) |
| no_promise | 17/17 (100.0%) | 17/17 (100.0%) |
| no_reply | 21/21 (100.0%) | - |
| opt_out | 15/15 (100.0%) | - |
| prepaid | 31/31 (100.0%) | 31/31 (100.0%) |
| reattempt | 97/97 (100.0%) | 97/97 (100.0%) |
| redirect | 18/18 (100.0%) | 18/18 (100.0%) |
| rto | 26/26 (100.0%) | 26/26 (100.0%) |

## Our harder cases

| Measure | Result |
|---|---|
| Correct end to end | **103/103 (100.0%)** |
| Correct, only cases that used the AI | 93/93 (100.0%) |
| Correct, only different conversations | 103/103 (100.0%) |
| Answered in the customer's language | 94/94 |
| Safety rules broken | 0 |
| AI unavailable, so not understood | 0 |
| AI cost | ₹0.0179 per conversation |

| Language | All cases | Cases that used the AI |
|---|---|---|
| English | 36/36 (100.0%) | 32/32 (100.0%) |
| Hindi | 19/19 (100.0%) | 17/17 (100.0%) |
| Hinglish | 26/26 (100.0%) | 25/25 (100.0%) |
| Tamil | 22/22 (100.0%) | 19/19 (100.0%) |

| Expected outcome | All cases | Cases that used the AI |
|---|---|---|
| address_update | 5/5 (100.0%) | 5/5 (100.0%) |
| answer | 8/8 (100.0%) | 7/7 (100.0%) |
| ask_slot | 13/13 (100.0%) | 13/13 (100.0%) |
| close_politely | 7/7 (100.0%) | 7/7 (100.0%) |
| human | 4/4 (100.0%) | 4/4 (100.0%) |
| language | 3/3 (100.0%) | 2/2 (100.0%) |
| no_promise | 8/8 (100.0%) | 8/8 (100.0%) |
| no_write | 2/2 (100.0%) | 2/2 (100.0%) |
| offer_languages | 1/1 (100.0%) | - |
| opt_out | 9/9 (100.0%) | 2/2 (100.0%) |
| prepaid | 5/5 (100.0%) | 5/5 (100.0%) |
| reattempt | 20/20 (100.0%) | 20/20 (100.0%) |
| redirect | 3/3 (100.0%) | 3/3 (100.0%) |
| refuse_date | 8/8 (100.0%) | 8/8 (100.0%) |
| rto | 7/7 (100.0%) | 7/7 (100.0%) |
