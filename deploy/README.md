# Deploying

One address serves everything. Caddy (HTTPS) on one EC2 server serves the console and the customer chat as plain files, and passes calls on to the backend. RDS Postgres is private and only the server can reach it. The backend image is built on the Mac and sent over SSH, so the server never needs the code.

```
staff, customer ──> EC2: Caddy ─┬─> pages (plain files in ndr/site)
client's tests  ──>             └─> backend ─> RDS
TMS webhook     ──>
```

| Address | Goes to |
|---|---|
| `/api/eval/...` | The client's test hooks, path unchanged |
| `/api/...` | The backend, without the `/api` |
| `/ndrs/webhook`, `/health` | The backend |
| Anything else | The pages |

Firebase Hosting keeps a second copy of the pages, which calls the same backend. `backend/core/door.py` lets only our Firebase addresses call it from another site.

**There is no login.** Anyone who has the address can read all customer data and change shipments. Use it with sandbox data only.

| File | Use |
|---|---|
| `main.tf` | The AWS server, database, address and firewall rules |
| `deploy.sh` | Build, send and start the pages and the backend. Run it again for every new version |
| `compose.yml`, `Caddyfile` | What runs on the server |

## First time

1. Choose the AWS account and check it works: `export AWS_PROFILE=...`, then `aws sts get-caller-identity`
2. Make a key for the server: `ssh-keygen -t ed25519 -f ~/.ssh/ndr-rescue -N ""`
3. Create the AWS resources. This starts costing money. From `deploy/`:
   ```bash
   export TF_VAR_ssh_public_key="$(cat ~/.ssh/ndr-rescue.pub)" TF_VAR_admin_ip="$(curl -s https://checkip.amazonaws.com)"
   terraform init
   terraform apply
   ```
4. **Stop the backend on the laptop.** Both would share one TMS key and its limit of 30 calls a minute, and both would contact customers.
5. `./deploy.sh`. It prints the address of the site, and writes the backend address to `frontend/.env.production`.
6. Only for the Firebase copy, from `frontend/`: `firebase deploy --only hosting`
7. From `backend/`, check everything with one test NDR, then ask the TMS to call us:
   ```bash
   uv run python -m scripts.rehearse https://BACKEND/api
   uv run python -m scripts.register_webhook https://BACKEND
   ```

The cloud database starts empty and fills itself from the TMS within a few minutes. Laptop chats are not copied.

## When something is wrong

Sign in with `ssh -i ~/.ssh/ndr-rescue ubuntu@IP`, then `cd ndr`.

| Problem | What to do |
|---|---|
| Is it running? | `docker compose ps` |
| What happened? | `docker compose logs --tail 100 backend` (no customer details are logged) |
| Restart | `docker compose restart backend`. Safe at any time: unfinished TMS writes continue with the same key |
| SSH does not answer | Your IP changed. Set `TF_VAR_admin_ip` again and run `terraform apply` |
| TMS is down | Nothing. Writes wait and are retried, and missed NDRs are found by polling |
| Go back a version | Check out the older commit and run `./deploy.sh`. Database changes are not undone |
| The console says the backend is not running, but it is | The site was opened from an address that is not in `FRONTEND_ORIGINS` in `deploy/.env` |

## Turning it off

`terraform destroy` deletes the server **and the database with all its data**. Costs stop after that. The Firebase site stays: `firebase hosting:disable`.

## Test hooks for the client's automated tests

Off by default. To switch them on, add `EVAL_ENDPOINTS=true` to `deploy/.env` and deploy again. Remove it after the tests: anyone who knows the address and has a sandbox TMS key could use them, and each chat costs AI calls.

```
POST /api/eval/conversations                 {"awb", "tms_api_key"}  ->  {"conversation_id", "messages": [{"text"}]}
POST /api/eval/conversations/{id}/messages   {"text"}                ->  {"messages": [{"text"}]}
```

- The second one answers after the TMS writes are done, or after 170 seconds at most. The work then goes on by itself.
- After STOP, or once a person has the chat, `messages` is empty.
- Starting the same AWB again with the same key continues its chat, so it cannot book twice.
- Errors: 401 `bad_tms_api_key`, 404 `unknown_awb` or `unknown_conversation`, 409 `ndr_closed` or `start_again` (after a restart the key is gone, so start the AWB again), 422 `ndr_not_usable`, 503 `tms_unavailable`.
