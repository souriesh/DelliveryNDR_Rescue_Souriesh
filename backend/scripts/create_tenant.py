"""Create one TMS sandbox tenant and save its API key to .env.

Run by hand only, from backend/: python3 scripts/create_tenant.py
Refuses to run if .env already has a key, so a tenant is never replaced by accident.
"""

import json
import os
import sys
import urllib.request
from pathlib import Path

BASE_URL = "https://d2fx6o52qv8n2b.cloudfront.net"
ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
RAW_FILE = ROOT / ".env.tenant-response.json"


def write_private(path: Path, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)


def main() -> None:
    existing = ENV_FILE.read_text() if ENV_FILE.exists() else ""
    if "TMS_API_KEY=" in existing:
        sys.exit(".env already contains TMS_API_KEY. Remove it first to create a new tenant.")

    request = urllib.request.Request(
        f"{BASE_URL}/v1/sandbox/tenants",
        data=json.dumps({"name": "Dellivery NDR Rescue"}).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "ndr-rescue"},
        method="POST",
    )
    # No automatic retry: a retry after a timeout could create a second tenant.
    with urllib.request.urlopen(request, timeout=60) as response:
        body = response.read().decode()

    # Saved before parsing, so an unexpected response never loses the key.
    write_private(RAW_FILE, body)
    data = json.loads(body)
    print("Response fields:", {k: type(v).__name__ for k, v in data.items()})
    key = data.get("api_key")
    if not key:
        sys.exit(f"No 'api_key' field. Raw response saved to {RAW_FILE.name}.")

    if existing and not existing.endswith("\n"):
        existing += "\n"
    write_private(
        ENV_FILE,
        f"{existing}TMS_BASE_URL={BASE_URL}\nTMS_API_KEY={key}\nTMS_TENANT_ID={data.get('tenant_id', '')}\n",
    )
    RAW_FILE.unlink()
    print("API key saved to .env")


if __name__ == "__main__":
    main()
