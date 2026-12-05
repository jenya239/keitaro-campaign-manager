"""Read a configured Keitaro, then exercise one new prefixed campaign.

The tracker origin and key come from the environment (or the repo-root .env).
This script never prints the key, never prints response bodies, and never
deletes or edits a campaign it did not just create.

    KEITARO_MODE=real KEITARO_URL=... KEITARO_API_KEY=... \\
    CAMPAIGN_NAME_PREFIX=test_surname_ SMOKE_OFFER_ID=101 python scripts/smoke_real.py

The read-only half lists counts. The editor half needs SMOKE_OFFER_ID and a
second active offer already in the tracker. It creates one campaign, then
fetches, adds, pushes, removes, pushes, brings back, pins, cancels, and
fetches again. Nothing else is modified.
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from app.config import Settings, check_real_prefix  # noqa: E402
from app.db import make_engine, make_session_factory  # noqa: E402
from app.domain.names import apply_name_prefix, name_has_prefix  # noqa: E402
from app.integrations.keitaro.errors import KeitaroError  # noqa: E402
from app.integrations.keitaro.factory import build_gateway  # noqa: E402
from app.integrations.keitaro.protocol import KeitaroGateway  # noqa: E402
from app.persistence.orm import CampaignMirror, StreamMirror, SyncOperation  # noqa: E402
from app.services.create_campaign import CreateCampaignService, CreateCommand  # noqa: E402
from app.services.editor import EditorService  # noqa: E402
from app.services.errors import ServiceError  # noqa: E402
from app.services.publish import PublishService  # noqa: E402
from app.services.reconcile import ReconcileService  # noqa: E402


def load() -> Settings:
    env_file = ROOT / ".env"
    if env_file.is_file():
        return Settings(_env_file=env_file)
    return Settings()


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
    try:
        check_real_prefix(settings)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    gateway = build_gateway(settings)
    try:
        return run(settings, gateway)
    except KeitaroError as exc:
        print(f"Tracker error: {exc.code}. Nothing was deleted.", file=sys.stderr)
        return 1
    except Exception:
        print("Tracker error: the request failed. The API key was not printed.", file=sys.stderr)
        return 1
    finally:
        close = getattr(gateway, "close", None)
        if callable(close):
            close()


def run(settings: Settings, gateway: KeitaroGateway) -> int:
    _read_only(gateway)
    offer_raw = os.environ.get("SMOKE_OFFER_ID", "").strip()
    if not offer_raw.isdigit() or int(offer_raw) <= 0:
        print(
            "Read-only check finished. Set SMOKE_OFFER_ID to run the editor sequence.",
            file=sys.stderr,
        )
        return 2
    seed = int(offer_raw)
    extra = _extra_offer(gateway, seed)
    if extra is None:
        print(
            "The editor sequence needs a second active offer. Nothing was created.",
            file=sys.stderr,
        )
        return 2
    prefix = settings.campaign_name_prefix.strip()
    typed = os.environ.get("SMOKE_NAME", "campaign1").strip() or "campaign1"
    final_name = apply_name_prefix(typed, prefix)
    if not name_has_prefix(final_name, prefix):
        print(
            "The campaign name does not start with the prefix. Nothing was created.",
            file=sys.stderr,
        )
        return 2
    print(f"Creating one campaign {final_name!r}. It will not be deleted.")
    engine = make_engine(settings.database_url)
    sessions = make_session_factory(engine)
    try:
        return _sequence(settings, gateway, sessions, seed, extra, typed, final_name)
    finally:
        engine.dispose()


def _read_only(gateway: KeitaroGateway) -> None:
    offers = gateway.list_offers()
    domains = gateway.list_domains()
    groups = gateway.list_groups()
    sources = gateway.list_traffic_sources()
    print(f"offers={len(offers)}")
    print(f"domains={len(domains)}")
    print(f"groups={len(groups)}")
    print(f"sources={len(sources)}")


def _extra_offer(gateway: KeitaroGateway, seed: int) -> int | None:
    for item in gateway.list_offers():
        if item.id != seed and item.state == "active":
            return item.id
    return None


def _sequence(
    settings: Settings,
    gateway: KeitaroGateway,
    sessions: sessionmaker[Session],
    seed: int,
    extra: int,
    typed: str,
    final_name: str,
) -> int:
    prefix = settings.campaign_name_prefix.strip()
    geo = os.environ.get("SMOKE_GEO", "AU").strip() or "AU"
    create = CreateCampaignService(sessions, gateway, name_prefix=prefix)
    try:
        result = create.start(
            CreateCommand(
                name=typed,
                geo=geo,
                offer_id=seed,
                idempotency_key=f"smoke-{uuid.uuid4()}",
            )
        )
    except ServiceError as exc:
        print(f"Create failed: {exc.code}. Nothing was deleted.", file=sys.stderr)
        return 1
    campaign = _campaign(sessions, result.operation_id)
    if campaign is None or campaign.keitaro_campaign_id is None:
        print("Create did not store a campaign. Nothing was deleted.", file=sys.stderr)
        return 1
    if campaign.name != final_name or not name_has_prefix(campaign.name, prefix):
        print("Refusing to continue because the stored name has no prefix.", file=sys.stderr)
        return 1
    reconcile = ReconcileService(sessions, gateway, protected_prefix=prefix)
    editor = EditorService(sessions, gateway)
    publish = PublishService(sessions, gateway, protected_prefix=prefix)
    try:
        reconcile.fetch(campaign.id)
        landings = _landings(sessions, campaign.id)
        editor.add(landings, extra)
        publish.push(landings)
        link_id = _link(sessions, landings, extra)
        editor.remove(landings, link_id)
        publish.push(landings)
        link_id = _link(sessions, landings, extra)
        editor.restore(landings, link_id)
        link_id = _link(sessions, landings, extra)
        editor.pin_link(landings, link_id)
        publish.cancel(landings)
        reconcile.fetch(campaign.id)
    except ServiceError as exc:
        print(f"Sequence failed: {exc.code}. Nothing was deleted.", file=sys.stderr)
        return 1
    print(f"campaign id={campaign.keitaro_campaign_id} status=ready")
    print("Sequence finished. The new campaign was left in place.")
    return 0 if result.http_status in {200, 201} else 1


def _campaign(sessions: sessionmaker[Session], operation_id: uuid.UUID) -> CampaignMirror | None:
    with sessions() as session:
        operation = session.get(SyncOperation, operation_id)
        if operation is None or operation.campaign_id is None:
            return None
        campaign = session.get(CampaignMirror, operation.campaign_id)
        if campaign is None:
            return None
        session.expunge(campaign)
        return campaign


def _landings(sessions: sessionmaker[Session], campaign_id: uuid.UUID) -> uuid.UUID:
    with sessions() as session:
        campaign = session.get(CampaignMirror, campaign_id)
        if campaign is None:
            raise ServiceError("not_found", "Campaign was not found.", 404)
        for stream in campaign.streams:
            if stream.schema_name == "landings":
                return stream.id
    raise ServiceError("not_found", "The landings stream was not found.", 404)


def _link(sessions: sessionmaker[Session], stream_id: uuid.UUID, offer_id: int) -> uuid.UUID:
    with sessions() as session:
        stream = session.get(StreamMirror, stream_id)
        if stream is None:
            raise ServiceError("not_found", "Stream was not found.", 404)
        for link in stream.links:
            if link.offer_id == offer_id:
                return link.id
    raise ServiceError("not_found", "Offer link was not found.", 404)


if __name__ == "__main__":
    raise SystemExit(main())
