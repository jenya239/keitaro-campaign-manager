"""Open a Keitaro campaign and refresh its streams without redistributing."""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload, sessionmaker
from sqlalchemy.orm.attributes import flag_modified

from app.domain.dirty import is_dirty
from app.domain.fingerprint import remote_fingerprint
from app.domain.names import name_has_prefix
from app.domain.reconcile import LinkStatus, LocalLink, RemoteOffer, reconcile_links
from app.integrations.keitaro.errors import KeitaroError, KeitaroNotFound
from app.integrations.keitaro.models import RemoteCampaign, RemoteStream
from app.integrations.keitaro.protocol import KeitaroGateway
from app.persistence.locks import advisory_lock, session_engine
from app.persistence.orm import CampaignMirror, OfferLink, StreamMirror
from app.persistence.version import bump_version
from app.services.errors import ServiceError, translate_keitaro

_TYPES = frozenset({"forced", "regular", "default"})
_SCHEMAS = frozenset({"redirect", "landings", "action"})


class ReconcileService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        gateway: KeitaroGateway,
        *,
        protected_prefix: str = "",
    ) -> None:
        self._sessions = sessions
        self._gateway = gateway
        self._protected_prefix = protected_prefix

    def open_existing(self, keitaro_campaign_id: int) -> uuid.UUID:
        if keitaro_campaign_id <= 0:
            raise ServiceError("invalid_campaign", "Campaign id must be a positive integer.", 422)
        found = self._find(keitaro_campaign_id)
        if found is not None and found[1] == "ready":
            return found[0]
        remote = self._read_campaign(keitaro_campaign_id)
        self._require_prefix(remote.name)
        if found is None:
            self._insert(remote)
            found = self._find(keitaro_campaign_id)
            if found is None:
                raise ServiceError(
                    "conflict",
                    "The campaign mirror could not be stored.",
                    409,
                )
        else:
            self._update_identity(found[0], remote)
        self.fetch(found[0], remote=remote)
        return found[0]

    def fetch(self, campaign_id: uuid.UUID, *, remote: RemoteCampaign | None = None) -> None:
        engine = session_engine(self._sessions.kw.get("bind"))
        with advisory_lock(engine, "campaign", str(campaign_id), block=False):
            self._fetch_locked(campaign_id, remote=remote)

    def _fetch_locked(self, campaign_id: uuid.UUID, *, remote: RemoteCampaign | None) -> None:
        keitaro_id, dirty = self._guard_local(campaign_id)
        if dirty:
            raise ServiceError(
                "dirty",
                "This campaign has unpublished edits. Fetch was not applied.",
                409,
                details={"campaign_id": str(campaign_id)},
            )
        self._require_prefix(self._local_name(campaign_id))
        if remote is None or remote.id != keitaro_id:
            remote = self._read_campaign(keitaro_id)
        try:
            streams = self._gateway.list_streams(keitaro_id)
        except KeitaroError as exc:
            raise translate_keitaro(exc) from exc
        self._validate(streams)
        names = self._names(streams)
        self._write(campaign_id, remote, streams, names)

    def _require_prefix(self, name: str) -> None:
        if name_has_prefix(name, self._protected_prefix):
            return
        raise ServiceError(
            "prefix_required",
            "Real mode only changes campaigns whose names start with the configured prefix.",
            409,
        )

    def _local_name(self, campaign_id: uuid.UUID) -> str:
        with self._sessions() as session:
            campaign = session.get(CampaignMirror, campaign_id)
            if campaign is None:
                raise ServiceError("not_found", "Campaign was not found.", 404)
            return campaign.name

    def _guard_local(self, campaign_id: uuid.UUID) -> tuple[int, bool]:
        with self._sessions() as session:
            campaign = self._load(session, campaign_id)
            if campaign is None:
                raise ServiceError("not_found", "Campaign was not found.", 404)
            if campaign.keitaro_campaign_id is None:
                raise ServiceError(
                    "not_ready",
                    "The campaign has no Keitaro id yet.",
                    409,
                    details={"campaign_id": str(campaign_id)},
                )
            dirty = any(_stream_dirty(stream) for stream in campaign.streams)
            return campaign.keitaro_campaign_id, dirty

    def _write(
        self,
        campaign_id: uuid.UUID,
        remote: RemoteCampaign,
        streams: list[RemoteStream],
        names: dict[int, str],
    ) -> None:
        with self._sessions() as session:
            campaign = self._load(session, campaign_id)
            if campaign is None:
                raise ServiceError("not_found", "Campaign was not found.", 404)
            if any(_stream_dirty(stream) for stream in campaign.streams):
                raise ServiceError(
                    "dirty",
                    "This campaign has unpublished edits. Fetch was not applied.",
                    409,
                    details={"campaign_id": str(campaign_id)},
                )
            _apply_identity(campaign, remote)
            streams = _unique_streams(streams)
            remote_ids = {item.id for item in streams}
            for stream in list(campaign.streams):
                if stream.keitaro_stream_id not in remote_ids:
                    session.delete(stream)
            session.flush()
            session.expire(campaign, ["streams"])
            for item in streams:
                _upsert_stream(session, campaign, item, names)
            campaign.status = "ready"
            bump_version(session, campaign.id, campaign.version)
            campaign.version += 1
            session.commit()

    def _read_campaign(self, keitaro_campaign_id: int) -> RemoteCampaign:
        try:
            return self._gateway.get_campaign(keitaro_campaign_id)
        except KeitaroError as exc:
            raise translate_keitaro(exc) from exc

    def _names(self, streams: list[RemoteStream]) -> dict[int, str]:
        offer_ids = sorted({link.offer_id for stream in streams for link in stream.offers})
        names: dict[int, str] = {}
        for offer_id in offer_ids:
            try:
                names[offer_id] = self._gateway.get_offer(offer_id).name
            except KeitaroNotFound:
                continue
            except KeitaroError as exc:
                raise translate_keitaro(exc) from exc
        return names

    def _find(self, keitaro_campaign_id: int) -> tuple[uuid.UUID, str] | None:
        with self._sessions() as session:
            row = session.scalar(
                select(CampaignMirror).where(
                    CampaignMirror.keitaro_campaign_id == keitaro_campaign_id
                )
            )
            if row is None:
                return None
            return row.id, row.status

    def _insert(self, remote: RemoteCampaign) -> None:
        _reject_identity(remote)
        campaign = CampaignMirror(
            name=remote.name,
            geo=None,
            seed_offer_id=None,
            keitaro_campaign_id=remote.id,
            domain_id=remote.domain_id,
            domain_binding_confirmed=remote.domain_id is not None,
            group_id=remote.group_id,
            traffic_source_id=remote.traffic_source_id,
            alias=remote.alias or None,
            status="partial",
        )
        with self._sessions() as session:
            session.add(campaign)
            try:
                session.commit()
            except IntegrityError:
                session.rollback()

    def _update_identity(self, campaign_id: uuid.UUID, remote: RemoteCampaign) -> None:
        with self._sessions() as session:
            campaign = session.get(CampaignMirror, campaign_id)
            if campaign is None:
                return
            _apply_identity(campaign, remote)
            session.commit()

    def _validate(self, streams: list[RemoteStream]) -> None:
        for stream in streams:
            if stream.stream_type not in _TYPES or stream.schema_name not in _SCHEMAS:
                raise ServiceError(
                    "keitaro_rejected",
                    f"Stream {stream.id} has a type or schema this app does not store.",
                    502,
                )
            if len(stream.name) > 200:
                raise ServiceError(
                    "keitaro_rejected",
                    f"Stream {stream.id} has a name longer than 200 characters.",
                    502,
                )

    def _load(self, session: Session, campaign_id: uuid.UUID) -> CampaignMirror | None:
        return session.scalar(
            select(CampaignMirror)
            .where(CampaignMirror.id == campaign_id)
            .options(selectinload(CampaignMirror.streams).selectinload(StreamMirror.links))
        )


def _apply_identity(campaign: CampaignMirror, remote: RemoteCampaign) -> None:
    _reject_identity(remote)
    campaign.name = remote.name
    campaign.group_id = remote.group_id
    campaign.traffic_source_id = remote.traffic_source_id
    if remote.alias:
        campaign.alias = remote.alias
    if remote.domain_id is not None:
        campaign.domain_id = remote.domain_id
        campaign.domain_binding_confirmed = True


def _reject_identity(remote: RemoteCampaign) -> None:
    if len(remote.name) > 200:
        raise ServiceError(
            "keitaro_rejected",
            "The campaign name is longer than 200 characters.",
            502,
        )
    if remote.alias and len(remote.alias) > 64:
        raise ServiceError(
            "keitaro_rejected",
            "The campaign alias is longer than 64 characters.",
            502,
        )


def _upsert_stream(
    session: Session,
    campaign: CampaignMirror,
    remote: RemoteStream,
    names: dict[int, str],
) -> None:
    stream = next(
        (item for item in campaign.streams if item.keitaro_stream_id == remote.id),
        None,
    )
    filters = _filters(remote)
    if stream is None:
        stream = StreamMirror(
            campaign_id=campaign.id,
            keitaro_stream_id=remote.id,
            name=remote.name,
            position=0 if remote.position is None else remote.position,
            stream_type=remote.stream_type,
            schema_name=remote.schema_name,
            action_type=remote.action_type,
            action_payload=remote.action_payload,
            role=_role(remote.stream_type, remote.schema_name),
            filters=filters,
            snapshot=[],
            remote_fingerprint="",
        )
        session.add(stream)
        session.flush()
    else:
        stream.name = remote.name
        stream.position = 0 if remote.position is None else remote.position
        stream.stream_type = remote.stream_type
        stream.schema_name = remote.schema_name
        stream.action_type = remote.action_type
        stream.action_payload = remote.action_payload
        stream.filters = filters
        flag_modified(stream, "filters")
    local = [_local_link(link) for link in stream.links]
    remote_offers = [
        RemoteOffer(link_id=link.id, offer_id=link.offer_id, share=link.share, state=link.state)
        for link in remote.offers
    ]
    reconciled = reconcile_links(local, remote_offers, names)
    _write_links(session, stream, reconciled)
    stream.snapshot = _snapshot(reconciled)
    flag_modified(stream, "snapshot")
    stream.remote_fingerprint = remote_fingerprint(
        [(link.id, link.offer_id, link.share, link.state) for link in remote.offers]
    )


def _write_links(session: Session, stream: StreamMirror, links: list[LocalLink]) -> None:
    rows = {
        row.offer_id: row
        for row in session.scalars(select(OfferLink).where(OfferLink.stream_id == stream.id))
    }
    for item in links:
        row = rows.get(item.offer_id)
        if row is None:
            session.add(
                OfferLink(
                    stream_id=stream.id,
                    offer_id=item.offer_id,
                    offer_name=item.name,
                    share=item.share,
                    pinned=item.pinned,
                    status=item.status,
                    sync_state=item.sync_state,
                    creation_order=item.creation_order,
                    keitaro_link_id=item.keitaro_link_id,
                )
            )
            continue
        row.offer_name = item.name
        row.share = item.share
        row.pinned = item.pinned
        row.status = item.status
        row.sync_state = item.sync_state
        row.creation_order = item.creation_order
        row.keitaro_link_id = item.keitaro_link_id


def _local_link(link: OfferLink) -> LocalLink:
    return LocalLink(
        offer_id=link.offer_id,
        name=link.offer_name,
        share=link.share,
        pinned=link.pinned,
        status=_as_status(link.status),
        sync_state=link.sync_state,
        creation_order=link.creation_order,
        keitaro_link_id=link.keitaro_link_id,
    )


def _as_status(value: str) -> LinkStatus:
    if value == "active":
        return "active"
    if value == "removed":
        return "removed"
    return "disabled"


def _snapshot(links: list[LocalLink]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for item in links:
        row: dict[str, object] = {
            "offer_id": item.offer_id,
            "name": item.name,
            "share": item.share,
            "pinned": item.pinned,
            "status": item.status,
            "sync_state": item.sync_state,
            "creation_order": item.creation_order,
            "keitaro_link_id": item.keitaro_link_id,
        }
        rows.append(row)
    return rows


def _filters(remote: RemoteStream) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for item in remote.filters or ():
        row: dict[str, object] = {
            "name": item.name,
            "mode": item.mode,
            "payload": list(item.payload),
        }
        rows.append(row)
    return rows


def _unique_streams(streams: list[RemoteStream]) -> list[RemoteStream]:
    chosen: list[RemoteStream] = []
    seen: set[int] = set()
    for stream in streams:
        if stream.id in seen:
            continue
        seen.add(stream.id)
        chosen.append(stream)
    return chosen


def _role(stream_type: str, schema_name: str) -> str:
    if stream_type == "forced" and schema_name == "redirect":
        return "filtered_redirect"
    if stream_type == "default" and schema_name == "landings":
        return "fallback_offer"
    return "imported"


def _stream_dirty(stream: StreamMirror) -> bool:
    live = [(link.offer_id, link.share, link.status) for link in stream.links]
    snapshot: list[tuple[int, int, str]] = []
    for item in stream.snapshot:
        offer_id = item.get("offer_id")
        share = item.get("share")
        status = item.get("status")
        if isinstance(offer_id, int) and isinstance(share, int) and isinstance(status, str):
            snapshot.append((offer_id, share, status))
    return is_dirty(live, snapshot)
