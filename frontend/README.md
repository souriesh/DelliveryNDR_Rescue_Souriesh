# NDR Rescue console

Next.js app for the operations team. It shows what the backend supports so far: stored NDRs, rescue cases, ingestion runs and quarantined records. Saving a choice on a case writes to the TMS. Each case page also has the customer chat, which is the same as the customer page at `/chat`.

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

The browser only calls this app. `next.config.ts` passes `/api/health`, `/api/ndrs`, `/api/cases`, `/api/conversations` and `/api/chat` on to the backend at `http://127.0.0.1:8000`. Set `BACKEND_URL` to use another address.

## Layout

- `app/(console)/`: staff pages, with the components only they use
- `app/chat/`: the customer chat
- `components/`: shared header, live status and table pieces
- `lib/`: backend calls and response types
