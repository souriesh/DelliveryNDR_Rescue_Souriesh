# NDR Rescue console

Next.js app for the operations team: the pilot numbers, every customer conversation with takeover, rescue cases, stored NDRs, ingestion runs and quarantined records. Saving a choice writes to the TMS. The customer chat is the page at `/chat`, and each case page has a copy of it for testing.

## Run

Start the backend first (see below), then:

```bash
npm install
npm run dev
```

Open http://localhost:3000.

```bash
cd ../backend
docker compose up -d --wait
uv run alembic upgrade head
uv run uvicorn main:app
```

There is no login. To take over a chat, staff type their name once; it is kept in the browser and only tells colleagues who has the chat. Do not put the console on a public address like this: it shows customer data and can book or return shipments.

The browser only calls this app. `next.config.ts` passes `/api/...` on to the backend at `http://127.0.0.1:8000`. Set `BACKEND_URL` to use another address.

## Layout

- `app/(console)/`: staff pages, with the components only they use
- `app/chat/`: the customer chat
- `components/`: shared navigation, live status and table pieces
- `lib/`: backend calls and response types
