# Dellivery NDR Rescue

When a cash-on-delivery parcel cannot be delivered, Dellivery's delivery system (the TMS) records a Non-Delivery Report (NDR). Today a team calls these customers by hand and reaches about 35% of them, so many parcels go back that could have been delivered.

NDR Rescue opens a chat for each new NDR, finds out what went wrong, agrees on a solution with the customer, and writes it back to the TMS. Staff can follow every chat and take over at any time.

**Live demo (sandbox data only):** https://40-192-0-205.sslip.io

## What it does

- **Collects NDRs** by scanning the TMS feed again and again. A webhook only makes it look sooner, so a lost webhook loses nothing.
- **Chats in English, Hindi, Hinglish and Tamil.** The first message fits the reason the delivery failed.
- **Offers only what is allowed:** a new delivery slot, a corrected address with a pincode check, online payment, or a return.
- **Writes to the TMS safely.** Each NDR can get one booking or one return, also after a retry or a restart.
- **Follows up once.** One reminder after 45 minutes, then the staff at 90 minutes. STOP ends all messages.
- **Gives staff a console:** live chats with filters, takeover, a timeline for each shipment, results and costs, and settings for each brand.

## Results

| Measure | Result |
|---|---|
| Client's 300 sample conversations | 300 correct |
| Our own harder cases | 101 of 103 correct |
| Safety rules broken | 0 |
| AI cost | About ₹0.015 per sample conversation |

These numbers are from [the last saved run](backend/eval/report.md) on 27 December 2026. The AI instructions were improved with these same conversations, so expect lower scores with real customers. The AI can also answer slightly differently from run to run.

The share of rescued parcels and the cost per rescue show "not known yet". The TMS sandbox has not shown a status for a delivered parcel, and we never count a booking as a rescue.

## How it is built

| Part | Technology |
|---|---|
| Backend | Python, FastAPI, SQLAlchemy, PostgreSQL 17 |
| Pages | Next.js, React, Tailwind CSS |
| AI | Sarvam `sarvam-105b`. It reads what a message means; fixed rules decide what happens |
| Hosting | Docker and Caddy on AWS EC2, with RDS. Firebase Hosting has a second copy of the pages |

[ARCHITECTURE.md](ARCHITECTURE.md) explains the design and the reasons behind it.

## Run it on your computer

You need Docker, [uv](https://docs.astral.sh/uv/) and Node.js.

**1. Settings.** From `backend/`, create a TMS sandbox tenant. This saves its key in `backend/.env`:

```bash
cd backend
python3 scripts/create_tenant.py
```

Then add these lines to `backend/.env`. Choose your own password and use it in both places:

```bash
POSTGRES_PASSWORD=choose-a-password
DATABASE_URL=postgresql+asyncpg://ndr:choose-a-password@127.0.0.1:5433/ndr_rescue
SARVAM_API_KEY=your-key    # optional: without it the chat works through its buttons only
```

**2. Backend.** Still in `backend/`:

```bash
docker compose up -d --wait
uv run alembic upgrade head
uv run uvicorn main:app
```

**3. Pages.** In a second terminal, from the top folder:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000. NDRs appear within a few minutes. To try a chat, open a case and choose **Open the chat**.

Run only one backend for each TMS key, because the limit of calls is counted in memory.

## Check it

From `backend/`, with the database running:

```bash
uv run pytest                 # needs no keys for the AI: the TMS and the AI are fakes
uv run python -m eval.run     # the sample conversations with the real AI, costs a few rupees
```

Do not run both at the same time: they share the test database.

## Folders

| Folder | What is in it |
|---|---|
| `backend/api/` | One folder for each part: NDRs, cases, conversations, operations, brands, test hooks |
| `backend/integrations/` | The TMS client and the Sarvam client |
| `backend/eval/` | The evaluation and its last report |
| `frontend/` | The staff console and the customer chat |
| `deploy/` | AWS setup and the [deployment guide](deploy/README.md) |
| `docs/` | [Discovery note](docs/discovery.md), [diagrams](docs/architecture.md), [TMS notes](docs/tms-api-notes.md) |
| `1797841775583-dellivery_pack_v1.1/` | The client's brief and data |

## Known limits

- **No login.** Anyone with the address can use the console, so it must hold sandbox data only.
- **The chat link is not sent to customers.** The pilot has no SMS or WhatsApp. Staff copy the link or open the chat themselves.
- **Voice is for the demo only.** A recording cannot be cleaned before the speech service hears it, so the page warns before every recording.
- **The Hindi, Hinglish and Tamil sentences** still need a check by native speakers.

Built with the help of Claude Code.
