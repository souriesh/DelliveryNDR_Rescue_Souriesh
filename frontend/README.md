# NDR Rescue console

Next.js app for the operations team. It shows what the backend supports so far: stored NDRs, ingestion runs and quarantined records.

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

The browser only calls this app. `next.config.ts` passes `/api/health` and `/api/ndrs` on to the backend at `http://127.0.0.1:8000`. Set `BACKEND_URL` to use another address.

## Layout

- `app/`: pages, with the components only they use
- `components/`: shared header, live status and table pieces
- `lib/`: backend calls and response types
