"""Ask the TMS to call our webhook when an NDR is created. Run once per backend address, from backend/:

    uv run python -m scripts.register_webhook https://backend-address

The docs do not say what the TMS answers, so the answer is saved to .env.webhook-response.json
(git-ignored) and only its field names are printed. Polling keeps working either way.
"""

import json
import sys

import httpx

from core.config import Settings
from scripts.create_tenant import ROOT, write_private

ANSWER = ROOT / ".env.webhook-response.json"


def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].startswith("https://"):
        sys.exit("Usage: uv run python -m scripts.register_webhook https://backend-address")
    if ANSWER.exists():
        sys.exit(f"Already registered: {ANSWER.name} exists. Remove it only if the address has changed.")
    settings = Settings.load()
    response = httpx.post(
        f"{settings.tms_base_url}/v1/webhooks",
        headers={"Authorization": f"Bearer {settings.tms_api_key.get_secret_value()}"},
        json={"url": sys.argv[1].rstrip("/") + "/ndrs/webhook"},
        timeout=30,
    )
    if not response.is_success:
        # Not repeated automatically: a 500 may still have registered it.
        sys.exit(f"The TMS answered {response.status_code}. Wait a minute, then try again.")
    write_private(ANSWER, response.text)
    try:
        body = response.json()
    except json.JSONDecodeError:
        body = None
    print(
        f"Registered ({response.status_code}). Fields: {sorted(body) if isinstance(body, dict) else 'none'}"
    )


if __name__ == "__main__":
    main()
