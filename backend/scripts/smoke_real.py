"""Read a configured Keitaro, and optionally create one campaign.

The tracker origin and key come from the environment (or the repo-root .env).
This script never prints the key and never deletes a campaign.

    KEITARO_MODE=real KEITARO_URL=... KEITARO_API_KEY=... python scripts/smoke_real.py

Create is off unless SMOKE_CREATE=1. Then SMOKE_OFFER_ID is required.
SMOKE_GEO defaults to AU and SMOKE_NAME defaults to campaign1.
CAMPAIGN_NAME_PREFIX is applied by the same rule as the API.
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.db import make_engine, make_session_factory  # noqa: E402
from app.domain.names import apply_name_prefix  # noqa: E402
from app.integrations.keitaro.errors import KeitaroError  # noqa: E402
from app.integrations.keitaro.factory import build_gateway  # noqa: E402
from app.persistence.orm import CampaignMirror, SyncOperation  # noqa: E402
from app.services.create_campaign import CreateCampaignService, CreateCommand  # noqa: E402
from app.services.errors import ServiceError  # noqa: E402


def load() -> Settings:
    env_file = ROOT / ".env"
    if env_file.is_file():
        return Settings(_env_file=env_file)
    return Settings()


def _rows(label: str, rows: list[tuple[int, str]]) -> None:
    print(f"{label}={len(rows)}")
    for item_id, name in rows[:5]:
        print(f"  {label} {item_id} {name}")
    if len(rows) > 5:
        print(f"  {label} … {len(rows) - 5} more")


def main() -> int:
    settings = load()
    mode = settings.keitaro_mode.strip().lower()
    if mode != "real" or not settings.real_keitaro_configured:
        print(
            "smoke-real needs KEITARO_MODE=real plus KEITARO_URL and KEITARO_API_KEY.",
            file=sys.stderr,
        )
        print(
            "Real-Keitaro verification stays pending until this command succeeds.",
            file=sys.stderr,
        )
        return 2

    gateway = build_gateway(settings)
    try:
        offers = gateway.list_offers()
        domains = gateway.list_domains()
        groups = gateway.list_groups()
        sources = gateway.list_traffic_sources()
        _rows("offers", [(item.id, item.name) for item in offers])
        _rows("domains", [(item.id, item.name) for item in domains])
        _rows("groups", [(item.id, item.name) for item in groups])
        _rows("sources", [(item.id, item.name) for item in sources])
        if os.environ.get("SMOKE_CREATE") != "1":
            print("Read-only check finished. Nothing was created.")
            print("Set SMOKE_CREATE=1 and SMOKE_OFFER_ID to create one campaign.")
            return 0
        offer_raw = os.environ.get("SMOKE_OFFER_ID", "").strip()
        if not offer_raw.isdigit() or int(offer_raw) <= 0:
            print(
                "SMOKE_CREATE=1 requires SMOKE_OFFER_ID to be a positive integer.",
                file=sys.stderr,
            )
            return 2
        geo = os.environ.get("SMOKE_GEO", "AU").strip() or "AU"
        typed = os.environ.get("SMOKE_NAME", "campaign1").strip() or "campaign1"
        final_name = apply_name_prefix(typed, settings.campaign_name_prefix)
        if not settings.campaign_name_prefix.strip():
            print("CAMPAIGN_NAME_PREFIX is empty. The campaign name will not gain a prefix.")
        print(f"Creating {final_name!r} geo={geo} offer={offer_raw}. It will not be deleted.")
        engine = make_engine(settings.database_url)
        sessions = make_session_factory(engine)
        service = CreateCampaignService(
            sessions,
            gateway,
            name_prefix=settings.campaign_name_prefix,
        )
        try:
            result = service.start(
                CreateCommand(
                    name=typed,
                    geo=geo,
                    offer_id=int(offer_raw),
                    idempotency_key=f"smoke-{uuid.uuid4()}",
                )
            )
        except ServiceError as exc:
            print(f"Create failed: {exc.code}: {exc.message}", file=sys.stderr)
            print("Nothing was deleted.", file=sys.stderr)
            return 1
        with sessions() as session:
            operation = session.get(SyncOperation, result.operation_id)
            campaign = None
            if operation is not None and operation.campaign_id is not None:
                campaign = session.get(CampaignMirror, operation.campaign_id)
        print(f"operation={result.operation_id} http={result.http_status}")
        if campaign is not None:
            print(
                f"campaign id={campaign.keitaro_campaign_id} "
                f"name={campaign.name!r} status={campaign.status}"
            )
        print("Create finished. The campaign was left in place.")
        return 0 if result.http_status in {200, 201} else 1
    except KeitaroError as exc:
        print(f"Tracker error: {exc.code}: {exc}", file=sys.stderr)
        print("Nothing was deleted.", file=sys.stderr)
        return 1
    except Exception:
        print("Tracker error: the request failed. The API key was not printed.", file=sys.stderr)
        return 1
    finally:
        close = getattr(gateway, "close", None)
        if callable(close):
            close()


if __name__ == "__main__":
    raise SystemExit(main())
