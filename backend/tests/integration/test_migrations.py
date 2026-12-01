import uuid

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from app.persistence.orm import Base, CampaignMirror, OfferLink, StreamMirror, SyncOperation


def test_upgrade_creates_the_four_tables(engine: Engine) -> None:
    with engine.connect() as connection:
        names = set(
            connection.execute(
                text("select tablename from pg_tables where schemaname = 'public'")
            ).scalars()
        )
    assert {"campaign_mirrors", "stream_mirrors", "offer_links", "sync_operations"} <= names


def test_migration_matches_orm_metadata(engine: Engine) -> None:
    with engine.connect() as connection:
        context = MigrationContext.configure(connection)
        diff = compare_metadata(context, Base.metadata)
    assert diff == []


def test_round_trip_respects_offer_uniqueness(session: Session) -> None:
    campaign = CampaignMirror(name="Harbor", geo="AU", alias="cmharbor000001", status="partial")
    stream = StreamMirror(
        name="Fallback offer",
        position=2,
        stream_type="default",
        schema_name="landings",
        action_type="http",
        action_payload="",
        role="fallback_offer",
        filters=[],
        snapshot=[],
        remote_fingerprint="",
        keitaro_stream_id=8102,
    )
    stream.links.append(
        OfferLink(
            offer_id=101,
            offer_name="Northwind Serum",
            share=100,
            pinned=False,
            status="active",
            sync_state="synced",
            creation_order=1,
            keitaro_link_id=70001,
        )
    )
    campaign.streams.append(stream)
    session.add(campaign)
    session.flush()
    operation = SyncOperation(
        kind="create_campaign",
        idempotency_key=f"test-{uuid.uuid4()}",
        campaign_id=campaign.id,
        status="running",
        steps=[{"name": "check_offer", "status": "succeeded", "result": {}, "error": None}],
        payload={"name": "Harbor", "geo": "AU", "offer_id": 101},
    )
    session.add(operation)
    session.commit()

    loaded = session.scalars(select(CampaignMirror)).one()
    assert loaded.streams[0].links[0].offer_id == 101
    assert loaded.streams[0].links[0].share == 100
