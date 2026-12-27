# Dellivery NDR Rescue — Architecture

## 1. System Architecture

```text
  ┌──────────────────┐    ┌──────────────────┐    ┌──────────────────┐    ┌──────────────────┐
  │     Customer     │    │ Operations staff │    │  Judges' tests   │    │  Dellivery TMS   │
  │    chat page     │    │     console      │    │  POST requests   │    │     webhook      │
  └──────────────────┘    └──────────────────┘    └──────────────────┘    └──────────────────┘
            │                       │                       │                       │
            │                       │                       │                       │
            ▼                       ▼                       ▼                       ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────┐
│                                    AWS · HYDERABAD REGION                                    │
│  ┌────────────────────────────────────────────────────────────────────────────────────────┐  │
│  │                   CADDY · HTTPS gateway, one address for everything                    │  │
│  │    / → pages    /api → backend    /api/eval → test hooks    /ndrs/webhook → backend    │  │
│  └────────────────────────────────────────────────────────────────────────────────────────┘  │
│           │                                  │                                               │
│           │                                  ▼                                               │
│           │           ┌───────────────────────────────────────────────────────────────────┐  │
│           ▼           │            FASTAPI BACKEND · Docker on EC2, one process           │  │
│  ┌─────────────────┐  │ ┌─────────────────────────────┐   ┌─────────────────────────────┐ │  │
│  │      PAGES      │  │ │   REST API + live updates   │   │    Evaluation test hooks    │ │  │
│  │  (static files) │  │ │ cases, chats, NDRs, metrics │   │   /api/eval/conversations   │ │  │
│  │                 │  │ └─────────────────────────────┘   └─────────────────────────────┘ │  │
│  │  Customer chat  │  │                ▲                                 ▲                │  │
│  │  Staff console  │  │                ▼                                 ▼                │  │
│  └─────────────────┘  │ ┌───────────────────────────────────────────────────────────────┐ │  │
│                       │ │                       CONVERSATION AGENT                      │ │  │
│                       │ │  English, Hindi, Hinglish, Tamil · reminder · human takeover  │ │  │
│                       │ └───────────────────────────────────────────────────────────────┘ │  │
│                       │                ▲                                 ▲                │  │
│                       │                ▼                                 ▼                │  │
│                       │ ┌─────────────────────────────┐   ┌─────────────────────────────┐ │  │
│                       │ │   Business rules (Python)   │   │        Privacy filter       │ │  │
│                       │ │ dates, slots, address, STOP │   │   hides phone and address   │ │  │
│                       │ └─────────────────────────────┘   └─────────────────────────────┘ │  │
│                       │  Background loops:                                      ▲         │  │
│                       │ ┌────────────┐ ┌────────────┐ ┌───────────────┐         │         │  │
│                       │ │ NDR poller │ │ TMS writer │ │ Outcome check │         │         │  │
│                       │ └────────────┘ └────────────┘ └───────────────┘         │         │  │
│                       │ One TMS client per key: 28 calls a minute, retries      │         │  │
│                       └─────────────────────────────────────────────────────────│─────────┘  │
│                                              ▲                  ▲               │            │
│                                              ▼                  │               │            │
│  ┌────────────────────────────────────────────────────────┐     │               │            │
│  │              POSTGRESQL 17 · private RDS               │     │               │            │
│  │     NDRs, cases, chats, TMS writes and their keys      │     │               │            │
│  └────────────────────────────────────────────────────────┘     │               │            │
└─────────────────────────────────────────────────────────────────│───────────────│────────────┘
                                                                  │               │
                                                                  ▼               ▼
                                          ┌────────────────────────────┐  ┌──────────────────┐
                                          │     DELLIVERY TMS API      │  │    SARVAM AI     │
                                          │ NDRs, pincodes, bookings,  │  │ language model,  │
                                          │   payment links, opt-out   │  │  speech (demo)   │
                                          └────────────────────────────┘  └──────────────────┘
```

- **Pages:** the browser loads them from Caddy, then calls the backend under `/api`. Firebase Hosting keeps a second copy as a backup.
- **Webhook:** it only wakes the poller. The poller also checks regularly, so a lost webhook does not lose an NDR.
- **Test hooks:** they use the same agent and rules as real chats, with the tester's own TMS key and separate data.
- **Privacy:** voice recordings are the one exception to the privacy filter. They go to Sarvam unfiltered, for the demo only.
- **Settings per brand:** staff edit the tone, the actions the assistant may offer, and the languages on the Brand settings page. Every change is kept with the name of the person. STOP, asking for a person and the safety rules are the same for every brand.
- **Timeline:** the console shows one list per shipment, with every failed attempt, message, choice, TMS write and takeover (`api/operations/timeline.py`). It never holds what a message said.
- **Human takeover:** staff can take over a chat in the console at any time. The assistant then stops replying.

## 2. Customer Conversation Flow

```text
┌────────────────────────────────────────────┐
│  Delivery fails · NDR created in the TMS   │
└────────────────────────────────────────────┘
                      ▼
┌────────────────────────────────────────────┐
│ Poller finds it (sooner with the webhook)  │
│     Validate, remove duplicates, save      │
└────────────────────────────────────────────┘
                      ▼
┌────────────────────────────────────────────┐         ┌─────────────────────────┐
│  Can the assistant contact the customer?   │── no ──►│     Operations staff    │
└────────────────────────────────────────────┘         └─────────────────────────┘
                      ▼ yes
┌────────────────────────────────────────────┐
│ Open the chat, based on why it failed      │
└────────────────────────────────────────────┘
                      ▼
┌────────────────────────────────────────────┐          ┌────────────────────────┐
│  Customer replies (or gets one reminder)   │─ silent ►│  Staff, after 90 min   │
└────────────────────────────────────────────┘          └────────────────────────┘
                      ▼
┌────────────────────────────────────────────┐
│  Privacy filter, then Sarvam AI reads it   │
└────────────────────────────────────────────┘
                      ▼
┌────────────────────────────────────────────┐
│Python rules choose the permitted next step │
└────────────────────────────────────────────┘
                      ▼
┌────────────────────────────────────────────┐         ┌─────────────────────────┐
│             Customer confirms?             │── no ──►│ Offer the options again │
└────────────────────────────────────────────┘         └─────────────────────────┘
                      ▼ yes
┌────────────────────────────────────────────┐
│ Save the decision and its Idempotency-Key  │
└────────────────────────────────────────────┘
                      ▼
┌────────────────────────────────────────────┐
│ Check the shipment, then write to the TMS  │◄─────────┐
└────────────────────────────────────────────┘          │
                      ▼                                 │
┌────────────────────────────────────────────┐          │
│           Did the TMS accept it?           │─ retry ──┘  temporary error: same key again
└────────────────────────────────────────────┘
                      │ yes           │                ┌─────────────────────────┐
                      │               └── refused ────►│     Operations staff    │
                      ▼                                └─────────────────────────┘
┌────────────────────────────────────────────┐
│     Tell the customer it is confirmed      │
└────────────────────────────────────────────┘
                      ▼
┌────────────────────────────────────────────┐
│       Track the shipment in the TMS        │
│     Only DELIVERED counts as a rescue      │
└────────────────────────────────────────────┘
```
