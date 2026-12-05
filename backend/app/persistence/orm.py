import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class CampaignMirror(Base):
    __tablename__ = "campaign_mirrors"
    __table_args__ = (
        CheckConstraint(
            "status in ('partial', 'ready', 'needs_attention')",
            name="ck_campaign_mirrors_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    geo: Mapped[str | None] = mapped_column(String(2), nullable=True)
    seed_offer_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    keitaro_campaign_id: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True)
    domain_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    domain_binding_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    group_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    traffic_source_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    alias: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    status: Mapped[str] = mapped_column(String(32), default="partial")
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    streams: Mapped[list["StreamMirror"]] = relationship(
        back_populates="campaign",
        cascade="all, delete-orphan",
        order_by="StreamMirror.position",
    )


class StreamMirror(Base):
    __tablename__ = "stream_mirrors"
    __table_args__ = (
        UniqueConstraint("campaign_id", "keitaro_stream_id", name="uq_stream_remote_id"),
        CheckConstraint(
            "stream_type in ('forced', 'regular', 'default')",
            name="ck_stream_mirrors_type",
        ),
        CheckConstraint(
            "schema_name in ('redirect', 'landings', 'action')",
            name="ck_stream_mirrors_schema",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("campaign_mirrors.id", ondelete="CASCADE"), index=True
    )
    keitaro_stream_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    name: Mapped[str] = mapped_column(String(200))
    position: Mapped[int] = mapped_column(Integer)
    stream_type: Mapped[str] = mapped_column(String(16))
    schema_name: Mapped[str] = mapped_column(String(16))
    action_type: Mapped[str] = mapped_column(String(64), default="")
    action_payload: Mapped[str] = mapped_column(Text, default="")
    role: Mapped[str] = mapped_column(String(32))
    filters: Mapped[list[dict[str, object]]] = mapped_column(JSONB, default=list)
    snapshot: Mapped[list[dict[str, object]]] = mapped_column(JSONB, default=list)
    remote_fingerprint: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    campaign: Mapped[CampaignMirror] = relationship(back_populates="streams")
    links: Mapped[list["OfferLink"]] = relationship(
        back_populates="stream",
        cascade="all, delete-orphan",
        order_by="OfferLink.creation_order",
    )


class OfferLink(Base):
    __tablename__ = "offer_links"
    __table_args__ = (
        UniqueConstraint("stream_id", "offer_id", name="uq_offer_links_offer"),
        UniqueConstraint("stream_id", "creation_order", name="uq_offer_links_order"),
        CheckConstraint("share >= 0", name="ck_offer_links_share_nonneg"),
        CheckConstraint(
            "status in ('active', 'removed', 'disabled')",
            name="ck_offer_links_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    stream_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("stream_mirrors.id", ondelete="CASCADE"), index=True
    )
    offer_id: Mapped[int] = mapped_column(Integer)
    offer_name: Mapped[str] = mapped_column(String(500), default="")
    share: Mapped[int] = mapped_column(Integer)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16))
    sync_state: Mapped[str] = mapped_column(String(32))
    creation_order: Mapped[int] = mapped_column(Integer)
    keitaro_link_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    stream: Mapped[StreamMirror] = relationship(back_populates="links")


class SyncOperation(Base):
    __tablename__ = "sync_operations"
    __table_args__ = (
        CheckConstraint(
            "status in ('running', 'succeeded', 'failed', 'needs_attention')",
            name="ck_sync_operations_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(32))
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True)
    payload_hash: Mapped[str] = mapped_column(String(64), default="")
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("campaign_mirrors.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), default="running")
    steps: Mapped[list[dict[str, object]]] = mapped_column(JSONB, default=list)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
