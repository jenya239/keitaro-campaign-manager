"""Stage offer edits locally. Keitaro is not written here."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload, sessionmaker
from sqlalchemy.orm.attributes import flag_modified

from app.domain.editor import (
    EditError,
    EditorLink,
    add_offer,
    bring_back,
    pin,
    remove_offer,
    unpin,
)
from app.domain.reconcile import LinkStatus
from app.domain.search import SearchOffer, search_offers
from app.integrations.keitaro.errors import KeitaroError, KeitaroNotFound
from app.integrations.keitaro.protocol import KeitaroGateway
from app.persistence.locks import advisory_lock, session_engine
from app.persistence.orm import OfferLink, StreamMirror
from app.persistence.version import bump_version
from app.services.errors import ServiceError, translate_keitaro


@dataclass
class _Batch:
    links: list[EditorLink]
    snapshot: list[EditorLink]
    offer_ids: dict[uuid.UUID, int]


Apply = Callable[[_Batch], tuple[list[EditorLink], list[EditorLink]]]


class EditorService:
    def __init__(self, sessions: sessionmaker[Session], gateway: KeitaroGateway) -> None:
        self._sessions = sessions
        self._gateway = gateway

    def add(self, stream_id: uuid.UUID, offer_id: int) -> uuid.UUID:
        if offer_id <= 0:
            raise ServiceError("invalid_offer", "Offer id must be a positive integer.", 422)
        campaign_id, current = self._existing(stream_id, offer_id)
        if current is not None and current.status != "removed":
            raise ServiceError(
                "duplicate_offer",
                "That offer is already on the stream.",
                409,
                details={"campaign_id": str(campaign_id)},
            )
        name = current.name if current is not None and current.name else self._offer_name(offer_id)

        def apply(batch: _Batch) -> tuple[list[EditorLink], list[EditorLink]]:
            updated = add_offer(batch.links, batch.snapshot, offer_id=offer_id, name=name)
            return updated, batch.snapshot

        return self._mutate(stream_id, apply)

    def remove(self, stream_id: uuid.UUID, link_id: uuid.UUID) -> uuid.UUID:
        return self._mutate(stream_id, _membership(link_id, remove_offer))

    def restore(self, stream_id: uuid.UUID, link_id: uuid.UUID) -> uuid.UUID:
        return self._mutate(stream_id, _membership(link_id, bring_back))

    def pin_link(self, stream_id: uuid.UUID, link_id: uuid.UUID) -> uuid.UUID:
        return self._mutate(stream_id, _pin(link_id, pin))

    def unpin_link(self, stream_id: uuid.UUID, link_id: uuid.UUID) -> uuid.UUID:
        return self._mutate(stream_id, _pin(link_id, unpin))

    def search(self, query: str, stream_id: uuid.UUID | None) -> list[dict[str, object]]:
        text = query.strip()
        if len(text) > 64:
            raise ServiceError("invalid_query", "Search text is too long.", 422)
        if not text:
            return []
        exclude: set[int] = set()
        if stream_id is not None:
            with self._sessions() as session:
                stream = self._load(session, stream_id)
                if stream is None:
                    raise ServiceError("not_found", "Stream was not found.", 404)
                exclude = {link.offer_id for link in stream.links}
        try:
            remote = self._gateway.list_offers()
        except KeitaroError as exc:
            raise translate_keitaro(exc) from exc
        found = search_offers(
            [SearchOffer(item.id, item.name) for item in remote],
            text,
            exclude=exclude,
        )
        return [{"id": item.id, "name": item.name} for item in found]

    def _existing(self, stream_id: uuid.UUID, offer_id: int) -> tuple[uuid.UUID, EditorLink | None]:
        with self._sessions() as session:
            stream = self._load(session, stream_id)
            if stream is None:
                raise ServiceError("not_found", "Stream was not found.", 404)
            _ensure_editable(stream)
            current = next((link for link in stream.links if link.offer_id == offer_id), None)
            if current is None:
                return stream.campaign_id, None
            return stream.campaign_id, _from_row(current)

    def _offer_name(self, offer_id: int) -> str:
        try:
            offer = self._gateway.get_offer(offer_id)
        except KeitaroNotFound as exc:
            raise ServiceError("not_found", f"Offer {offer_id} was not found.", 404) from exc
        except KeitaroError as exc:
            raise translate_keitaro(exc) from exc
        if len(offer.name) > 500:
            raise ServiceError(
                "keitaro_rejected",
                "The offer name is longer than 500 characters.",
                502,
            )
        return offer.name

    def _mutate(self, stream_id: uuid.UUID, apply: Apply) -> uuid.UUID:
        campaign_id = self._campaign_id(stream_id)
        engine = session_engine(self._sessions.kw.get("bind"))
        with advisory_lock(engine, "campaign", str(campaign_id), block=False):
            return self._mutate_locked(stream_id, apply)

    def _campaign_id(self, stream_id: uuid.UUID) -> uuid.UUID:
        with self._sessions() as session:
            stream = session.get(StreamMirror, stream_id)
            if stream is None:
                raise ServiceError("not_found", "Stream was not found.", 404)
            return stream.campaign_id

    def _mutate_locked(self, stream_id: uuid.UUID, apply: Apply) -> uuid.UUID:
        with self._sessions() as session:
            stream = self._load(session, stream_id)
            if stream is None:
                raise ServiceError("not_found", "Stream was not found.", 404)
            _ensure_editable(stream)
            try:
                updated, snapshot = apply(_batch(stream))
            except EditError as exc:
                raise _edit_error(exc, stream.campaign_id) from exc
            try:
                _save(session, stream, updated, snapshot)
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                raise ServiceError(
                    "duplicate_offer",
                    "That offer is already on the stream.",
                    409,
                    details={"campaign_id": str(stream.campaign_id)},
                ) from exc
            return stream.campaign_id

    def _load(self, session: Session, stream_id: uuid.UUID) -> StreamMirror | None:
        return load_stream(session, stream_id)


def load_stream(session: Session, stream_id: uuid.UUID) -> StreamMirror | None:
    return session.scalar(
        select(StreamMirror)
        .where(StreamMirror.id == stream_id)
        .options(selectinload(StreamMirror.links), selectinload(StreamMirror.campaign))
    )


def _membership(
    link_id: uuid.UUID,
    operation: Callable[[list[EditorLink], list[EditorLink], int], list[EditorLink]],
) -> Apply:
    def apply(batch: _Batch) -> tuple[list[EditorLink], list[EditorLink]]:
        return operation(batch.links, batch.snapshot, _offer_id(batch, link_id)), batch.snapshot

    return apply


def _pin(
    link_id: uuid.UUID,
    operation: Callable[
        [list[EditorLink], list[EditorLink], int],
        tuple[list[EditorLink], list[EditorLink]],
    ],
) -> Apply:
    def apply(batch: _Batch) -> tuple[list[EditorLink], list[EditorLink]]:
        return operation(batch.links, batch.snapshot, _offer_id(batch, link_id))

    return apply


def _offer_id(batch: _Batch, link_id: uuid.UUID) -> int:
    offer_id = batch.offer_ids.get(link_id)
    if offer_id is None:
        raise EditError("not_found", "Offer link was not found.")
    return offer_id


def _ensure_editable(stream: StreamMirror) -> None:
    if stream.campaign.status not in {"ready", "partial"} or stream.keitaro_stream_id is None:
        raise ServiceError(
            "not_ready",
            "The campaign is not editable.",
            409,
            details={"campaign_id": str(stream.campaign_id)},
        )
    if stream.schema_name != "landings":
        raise ServiceError(
            "not_editable",
            "Redirect streams are not offer-edited.",
            409,
            details={"campaign_id": str(stream.campaign_id)},
        )


def _edit_error(exc: EditError, campaign_id: uuid.UUID) -> ServiceError:
    status = {
        "duplicate_offer": 409,
        "not_editable": 409,
        "not_found": 404,
        "pinned_over_100": 422,
    }.get(exc.code, 422)
    return ServiceError(exc.code, str(exc), status, details={"campaign_id": str(campaign_id)})


def _batch(stream: StreamMirror) -> _Batch:
    return _Batch(
        links=[_from_row(link) for link in stream.links],
        snapshot=_snapshot(stream),
        offer_ids={link.id: link.offer_id for link in stream.links},
    )


def _from_row(link: OfferLink) -> EditorLink:
    return EditorLink(
        offer_id=link.offer_id,
        name=link.offer_name,
        share=link.share,
        pinned=link.pinned,
        status=_as_status(link.status),
        sync_state=link.sync_state,
        creation_order=link.creation_order,
        keitaro_link_id=link.keitaro_link_id,
    )


def _snapshot(stream: StreamMirror) -> list[EditorLink]:
    parsed: list[EditorLink] = []
    for item in stream.snapshot:
        offer_id = _as_int(item.get("offer_id"))
        share = _as_int(item.get("share"))
        order = _as_int(item.get("creation_order"))
        status = item.get("status")
        if offer_id is None or share is None or order is None or not isinstance(status, str):
            continue
        name = item.get("name")
        sync_state = item.get("sync_state")
        link_id = item.get("keitaro_link_id")
        parsed.append(
            EditorLink(
                offer_id=offer_id,
                name=name if isinstance(name, str) else "",
                share=share,
                pinned=item.get("pinned") is True,
                status=_as_status(status),
                sync_state=sync_state if isinstance(sync_state, str) else "",
                creation_order=order,
                keitaro_link_id=link_id if isinstance(link_id, int) else None,
            )
        )
    return parsed


def _save(
    session: Session,
    stream: StreamMirror,
    links: list[EditorLink],
    snapshot: list[EditorLink],
) -> None:
    existing = {row.offer_id: row for row in list(stream.links)}
    desired = {item.offer_id for item in links}
    for offer_id, row in existing.items():
        if offer_id not in desired:
            session.delete(row)
    session.flush()
    for item in links:
        current = existing.get(item.offer_id)
        if current is None:
            session.add(_new_row(stream.id, item))
            continue
        current.offer_name = item.name
        current.share = item.share
        current.pinned = item.pinned
        current.status = item.status
        current.sync_state = item.sync_state
        current.creation_order = item.creation_order
        current.keitaro_link_id = item.keitaro_link_id
    stream.snapshot = [_snapshot_row(item) for item in snapshot]
    flag_modified(stream, "snapshot")
    bump_version(session, stream.campaign_id, stream.campaign.version)
    stream.campaign.version += 1


def _new_row(stream_id: uuid.UUID, item: EditorLink) -> OfferLink:
    return OfferLink(
        stream_id=stream_id,
        offer_id=item.offer_id,
        offer_name=item.name,
        share=item.share,
        pinned=item.pinned,
        status=item.status,
        sync_state=item.sync_state,
        creation_order=item.creation_order,
        keitaro_link_id=item.keitaro_link_id,
    )


def _snapshot_row(item: EditorLink) -> dict[str, object]:
    return {
        "offer_id": item.offer_id,
        "name": item.name,
        "share": item.share,
        "pinned": item.pinned,
        "status": item.status,
        "sync_state": item.sync_state,
        "creation_order": item.creation_order,
        "keitaro_link_id": item.keitaro_link_id,
    }


def _as_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _as_status(value: str) -> LinkStatus:
    if value == "active":
        return "active"
    if value == "removed":
        return "removed"
    return "disabled"
