"""Push a stream's offers and cancel back to the snapshot.

The database transaction starts after the tracker responds. A failed PUT
does not change local rows.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from app.domain.dirty import is_dirty
from app.domain.editor import EditorLink
from app.domain.fingerprint import remote_fingerprint
from app.domain.push import (
    ReturnedOffer,
    SentOffer,
    apply_push_response,
    offers_match,
    offers_to_send,
)
from app.integrations.keitaro.errors import KeitaroError
from app.integrations.keitaro.models import OfferLinkWrite, RemoteStream
from app.integrations.keitaro.protocol import KeitaroGateway
from app.services.editor import _batch, _save, load_stream
from app.services.errors import ServiceError, translate_keitaro


@dataclass(frozen=True, slots=True)
class _PushView:
    campaign_id: uuid.UUID
    remote_id: int
    fingerprint: str
    links: list[EditorLink]
    snapshot: list[EditorLink]
    dirty: bool


class PublishService:
    def __init__(self, sessions: sessionmaker[Session], gateway: KeitaroGateway) -> None:
        self._sessions = sessions
        self._gateway = gateway

    def push(self, stream_id: uuid.UUID) -> uuid.UUID:
        view = self._view(stream_id)
        if not view.dirty:
            return view.campaign_id
        remote = self._read_remote(view.remote_id)
        remote_rows = _returned(remote)
        intended = offers_to_send(view.links)
        fingerprint = _fingerprint(remote)
        unchanged = fingerprint == view.fingerprint
        if not unchanged and not offers_match(remote_rows, intended):
            raise ServiceError(
                "remote_conflict",
                "Keitaro changed this stream after it was loaded. Push was not sent.",
                409,
                details={
                    "campaign_id": str(view.campaign_id),
                    "base": _projection(view.snapshot),
                    "remote": _remote_projection(remote_rows),
                    "local": _projection(view.links),
                },
            )
        if not unchanged:
            applied = apply_push_response(view.links, remote_rows)
            self._store(stream_id, applied, fingerprint)
            return view.campaign_id
        try:
            self._gateway.update_stream_offers(view.remote_id, _writes(intended))
            confirmed = self._gateway.get_stream(view.remote_id)
        except KeitaroError as exc:
            raise translate_keitaro(exc) from exc
        confirmed_rows = _returned(confirmed)
        if not offers_match(confirmed_rows, intended):
            raise ServiceError(
                "push_not_confirmed",
                "Keitaro did not keep the offer set that was sent. The local draft was kept.",
                409,
                details={
                    "campaign_id": str(view.campaign_id),
                    "intended": [
                        {"offer_id": item.offer_id, "share": item.share, "state": item.state}
                        for item in intended
                    ],
                    "remote": _remote_projection(confirmed_rows),
                },
            )
        applied = apply_push_response(view.links, confirmed_rows)
        self._store(stream_id, applied, _fingerprint(confirmed))
        return view.campaign_id

    def cancel(self, stream_id: uuid.UUID) -> uuid.UUID:
        with self._sessions() as session:
            stream = load_stream(session, stream_id)
            if stream is None:
                raise ServiceError("not_found", "Stream was not found.", 404)
            batch = _batch(stream)
            _save(session, stream, batch.snapshot, batch.snapshot)
            session.commit()
            return stream.campaign_id

    def _view(self, stream_id: uuid.UUID) -> _PushView:
        with self._sessions() as session:
            stream = load_stream(session, stream_id)
            if stream is None:
                raise ServiceError("not_found", "Stream was not found.", 404)
            if stream.schema_name != "landings" or stream.keitaro_stream_id is None:
                raise ServiceError(
                    "not_editable",
                    "Only a landings stream with a tracker id can be pushed.",
                    409,
                    details={"campaign_id": str(stream.campaign_id)},
                )
            batch = _batch(stream)
            return _PushView(
                campaign_id=stream.campaign_id,
                remote_id=stream.keitaro_stream_id,
                fingerprint=stream.remote_fingerprint,
                links=batch.links,
                snapshot=batch.snapshot,
                dirty=_dirty(batch.links, batch.snapshot),
            )

    def _read_remote(self, remote_id: int) -> RemoteStream:
        try:
            return self._gateway.get_stream(remote_id)
        except KeitaroError as exc:
            raise translate_keitaro(exc) from exc

    def _store(self, stream_id: uuid.UUID, links: list[EditorLink], fingerprint: str) -> None:
        with self._sessions() as session:
            stream = load_stream(session, stream_id)
            if stream is None:
                raise ServiceError("not_found", "Stream was not found.", 404)
            _save(session, stream, links, links)
            stream.remote_fingerprint = fingerprint
            session.commit()


def _dirty(links: list[EditorLink], snapshot: list[EditorLink]) -> bool:
    return is_dirty(
        [(item.offer_id, item.share, item.status) for item in links],
        [(item.offer_id, item.share, item.status) for item in snapshot],
    )


def _returned(stream: RemoteStream) -> list[ReturnedOffer]:
    return [
        ReturnedOffer(link_id=item.id, offer_id=item.offer_id, share=item.share, state=item.state)
        for item in stream.offers
    ]


def _fingerprint(stream: RemoteStream) -> str:
    return remote_fingerprint(
        [(item.id, item.offer_id, item.share, item.state) for item in stream.offers]
    )


def _writes(offers: list[SentOffer]) -> list[OfferLinkWrite]:
    return [
        OfferLinkWrite(offer_id=item.offer_id, share=item.share, state=item.state)
        for item in offers
    ]


def _projection(links: list[EditorLink]) -> list[dict[str, object]]:
    ordered = sorted(links, key=lambda item: (item.creation_order, item.offer_id))
    return [
        {"offer_id": item.offer_id, "share": item.share, "status": item.status} for item in ordered
    ]


def _remote_projection(rows: list[ReturnedOffer]) -> list[dict[str, object]]:
    return [
        {"id": item.link_id, "offer_id": item.offer_id, "share": item.share, "state": item.state}
        for item in rows
    ]
