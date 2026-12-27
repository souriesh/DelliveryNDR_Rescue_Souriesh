#!/bin/bash
# Build on this Mac, send to the server, start. Safe to repeat for every new version.
# Run after `terraform apply`. See README.md in this folder.
set -euo pipefail
cd "$(dirname "$0")"

KEY="${SSH_KEY:-$HOME/.ssh/ndr-rescue}"
IP="$(terraform output -raw ip)"
HOST="${DOMAIN:-${IP//./-}.sslip.io}" # sslip.io names point to the address inside them
SERVER="ubuntu@$IP"
SSH=(ssh -i "$KEY" -o StrictHostKeyChecking=accept-new)

if [ ! -f .env ]; then
  (
    umask 077
    {
      grep -E '^(TMS_|SARVAM_API_KEY|HUMAN_COST_PER_CHAT_INR)' ../backend/.env
      echo "DATABASE_URL='$(terraform output -raw database_url)'"
      echo "SITE_ADDRESS=$HOST"
      echo "FRONTEND_ORIGINS=https://dellivery-ndr-rescue.web.app,https://dellivery-ndr-rescue.firebaseapp.com"
    } > .env
  )
  echo "Wrote deploy/.env for the server."
fi

# The browser calls the backend under /api on the same address. The Firebase copy uses it too. Public, not a secret.
echo "NEXT_PUBLIC_BACKEND_URL=https://$HOST/api" > ../frontend/.env.production

docker build --platform linux/arm64 -t ndr-backend ../backend &
image=$!
npm --prefix ../frontend run build:static
wait "$image"

echo "Waiting for the server"
"${SSH[@]}" -o ConnectionAttempts=30 "$SERVER" 'cloud-init status --wait > /dev/null; mkdir -p ndr'
docker save ndr-backend | gzip -1 | "${SSH[@]}" "$SERVER" 'gunzip | docker load'
"${SSH[@]}" "$SERVER" 'umask 077; cat > ndr/.env' < .env
COPYFILE_DISABLE=1 tar -C ../frontend/out -czf - . | "${SSH[@]}" "$SERVER" 'cd ndr && rm -rf site.new && mkdir site.new && tar -xzf - -C site.new && rm -rf site && mv site.new site'
scp -q -i "$KEY" compose.yml Caddyfile "$SERVER:ndr/"
"${SSH[@]}" "$SERVER" 'cd ndr && docker compose up -d --wait --remove-orphans && docker compose restart caddy && docker image prune -f > /dev/null'
echo "Site and backend running at https://$HOST. To update the Firebase copy: cd ../frontend && firebase deploy --only hosting"
