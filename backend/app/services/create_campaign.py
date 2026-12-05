"""Create a positioned campaign and resume it after a partial failure.

Remote calls happen outside the database transaction. The journal is committed
after each step. Nothing is deleted when a later step fails.
"""

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from typing import Protocol, cast

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.orm.attributes import flag_modified

from app.domain.fingerprint import remote_fingerprint
from app.domain.geo import is_geo, normalize_geo
from app.domain.names import apply_name_prefix
from app.integrations.keitaro.errors import KeitaroError, KeitaroNotFound
from app.integrations.keitaro.models import (
    CampaignWrite,
    FilterWrite,
    OfferLinkWrite,
    RemoteCampaign,
    RemoteStream,
    StreamWrite,
)
from app.integrations.keitaro.protocol import KeitaroGateway
from app.persistence.locks import advisory_lock, session_engine
from app.persistence.orm import CampaignMirror, OfferLink, StreamMirror, SyncOperation
from app.services.errors import ServiceError, translate_keitaro

GOOGLE = "https://www.google.com/"
STEPS = (
    "check_offer",
    "resolve_bindings",
    "validate_catalog",
    "create_campaign",
    "create_filtered_stream",
    "create_fallback_stream",
    "verify",
    "persist_mirror",
)
_KEY = re.compile(r"[A-Za-z0-9_.:-]{1,200}")


@dataclass(frozen=True, slots=True)
class CreateCommand:
    name: str
    geo: str
    offer_id: int
    domain_id: int | None = None
    group_id: int | None = None
    traffic_source_id: int | None = None
    idempotency_key: str | None = None


@dataclass(frozen=True, slots=True)
class CreateResult:
    operation_id: uuid.UUID
    http_status: int
    created: bool


class CreateCampaignService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        gateway: KeitaroGateway,
        *,
        name_prefix: str = "",
    ) -> None:
        self._sessions = sessions
        self._gateway = gateway
        self._name_prefix = name_prefix

    def start(self, command: CreateCommand) -> CreateResult:
        self._validate(command)
        key = command.idempotency_key or str(uuid.uuid4())
        operation_id, created = self._insert_operation(command, key)
        if not created:
            return CreateResult(operation_id, self._status_for(operation_id), created=False)
        return self._run(operation_id, created=True)

    def resume(self, operation_id: uuid.UUID) -> CreateResult:
        with self._sessions() as session:
            operation = session.get(SyncOperation, operation_id)
            if operation is None or operation.kind != "create_campaign":
                raise ServiceError("not_found", "Operation was not found.", 404)
            if operation.status == "succeeded":
                return CreateResult(operation_id, 200, created=False)
        return self._run(operation_id, created=False)

    def _campaign_name(self, raw: str) -> str:
        return apply_name_prefix(raw, self._name_prefix)

    def _validate(self, command: CreateCommand) -> None:
        name = self._campaign_name(command.name)
        if not name:
            raise ServiceError("invalid_name", "Campaign name is required.", 422)
        if len(name) > 200:
            raise ServiceError("invalid_name", "Campaign name is too long.", 422)
        if not is_geo(command.geo):
            raise ServiceError(
                "invalid_geo",
                "Use a two-letter country code, for example AU.",
                422,
            )
        if command.offer_id <= 0:
            raise ServiceError("invalid_offer", "Offer id must be a positive integer.", 422)
        key = command.idempotency_key
        if key is not None and _KEY.fullmatch(key) is None:
            raise ServiceError("invalid_key", "Idempotency key has an unsupported shape.", 422)

    def _insert_operation(self, command: CreateCommand, key: str) -> tuple[uuid.UUID, bool]:
        operation_id = uuid.uuid4()
        payload: dict[str, object] = {
            "name": self._campaign_name(command.name),
            "geo": normalize_geo(command.geo),
            "offer_id": command.offer_id,
            "domain_id": command.domain_id,
            "group_id": command.group_id,
            "traffic_source_id": command.traffic_source_id,
            "alias": "cm" + operation_id.hex[:12],
        }
        operation = SyncOperation(
            id=operation_id,
            kind="create_campaign",
            idempotency_key=key,
            payload_hash=_request_hash(payload),
            status="running",
            steps=[
                {"name": name, "status": "pending", "result": None, "error": None} for name in STEPS
            ],
            payload=payload,
        )
        with self._sessions() as session:
            session.add(operation)
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                existing = session.scalar(
                    select(SyncOperation).where(SyncOperation.idempotency_key == key)
                )
                if existing is None:
                    raise
                if existing.payload_hash != _request_hash(payload):
                    raise ServiceError(
                        "idempotency_conflict",
                        "This idempotency key was already used for a different request.",
                        409,
                    ) from None
                return existing.id, False
        return operation_id, True

    def _run(self, operation_id: uuid.UUID, *, created: bool) -> CreateResult:
        engine = session_engine(self._sessions.kw.get("bind"))
        with advisory_lock(engine, "operation", str(operation_id), block=True):
            return self._run_locked(operation_id, created=created)

    def _run_locked(self, operation_id: uuid.UUID, *, created: bool) -> CreateResult:
        while True:
            name, payload, results, done = self._next_step(operation_id)
            if done:
                return CreateResult(operation_id, 201 if created else 200, created=created)
            try:
                result = self._call(name, payload, results)
            except ServiceError as exc:
                self._fail(operation_id, name, exc)
                exc.details = {**exc.details, "operation_id": str(operation_id)}
                raise
            except KeitaroError as exc:
                mapped = translate_keitaro(exc)
                mapped.details = {"operation_id": str(operation_id)}
                self._fail(operation_id, name, mapped)
                raise mapped from exc
            self._succeed(operation_id, name, result)

    def _next_step(
        self, operation_id: uuid.UUID
    ) -> tuple[str, dict[str, object], dict[str, dict[str, object]], bool]:
        with self._sessions() as session:
            operation = session.get(SyncOperation, operation_id)
            if operation is None:
                raise ServiceError("not_found", "Operation was not found.", 404)
            results: dict[str, dict[str, object]] = {}
            pending: str | None = None
            for step in operation.steps:
                step_name = str(step["name"])
                if step["status"] == "succeeded" and isinstance(step.get("result"), dict):
                    results[step_name] = cast(dict[str, object], step["result"])
                elif pending is None and step["status"] != "succeeded":
                    pending = step_name
            payload = dict(operation.payload)
            if pending is None:
                operation.status = "succeeded"
                operation.error = None
                session.commit()
                return "", payload, results, True
            return pending, payload, results, False

    def _call(
        self,
        name: str,
        payload: dict[str, object],
        results: dict[str, dict[str, object]],
    ) -> dict[str, object]:
        if name == "check_offer":
            return self._check_offer(int(cast(int, payload["offer_id"])))
        if name == "resolve_bindings":
            return self._resolve_bindings(payload)
        if name == "validate_catalog":
            return self._validate_catalog()
        if name == "create_campaign":
            return self._create_campaign(payload, results)
        if name == "create_filtered_stream":
            return self._create_filtered(payload, results)
        if name == "create_fallback_stream":
            return self._create_fallback(payload, results)
        if name == "verify":
            return self._verify(payload, results)
        if name == "persist_mirror":
            return {"ready": True}
        raise ServiceError("unknown_step", f"Unknown step {name}.", 500)

    def _check_offer(self, offer_id: int) -> dict[str, object]:
        try:
            offer = self._gateway.get_offer(offer_id)
        except KeitaroNotFound as exc:
            raise ServiceError("not_found", f"Offer {offer_id} was not found.", 404) from exc
        return {"offer_id": offer.id, "offer_name": offer.name}

    def _resolve_bindings(self, payload: dict[str, object]) -> dict[str, object]:
        domains = [item for item in self._gateway.list_domains() if item.state == "active"]
        groups = [item for item in self._gateway.list_groups() if item.type == "campaigns"]
        sources = [item for item in self._gateway.list_traffic_sources() if item.state == "active"]
        domain = _pick(domains, payload.get("domain_id"), "domain")
        group = _pick(groups, payload.get("group_id"), "group")
        source = _pick(sources, payload.get("traffic_source_id"), "traffic source")
        return {
            "domain_id": domain.id,
            "domain_name": domain.name,
            "group_id": group.id,
            "group_name": group.name,
            "traffic_source_id": source.id,
            "traffic_source_name": source.name,
        }

    def _validate_catalog(self) -> dict[str, object]:
        filters = self._gateway.list_stream_filters()
        actions = self._gateway.list_stream_actions()
        country = next((item for item in filters if item.value == "country"), None)
        if country is None or "accept" not in country.modes:
            raise ServiceError(
                "catalog_missing",
                "The tracker catalogue has no country filter with accept mode.",
                422,
            )
        if not any(item.key == "http" for item in actions):
            raise ServiceError(
                "catalog_missing",
                "The tracker catalogue has no http stream action.",
                422,
            )
        return {"filter": "country", "action": "http"}

    def _create_campaign(
        self, payload: dict[str, object], results: dict[str, dict[str, object]]
    ) -> dict[str, object]:
        bindings = results["resolve_bindings"]
        alias = str(payload["alias"])
        existing = next(
            (item for item in self._gateway.list_campaigns() if item.alias == alias), None
        )
        if existing is None:
            existing = self._gateway.create_campaign(
                CampaignWrite(
                    alias=alias,
                    name=str(payload["name"]),
                    group_id=int(cast(int, bindings["group_id"])),
                    traffic_source_id=int(cast(int, bindings["traffic_source_id"])),
                    domain_id=int(cast(int, bindings["domain_id"])),
                )
            )
        confirmed = existing.domain_id == bindings["domain_id"]
        return {
            "keitaro_campaign_id": existing.id,
            "domain_binding_confirmed": confirmed,
        }

    def _create_filtered(
        self, payload: dict[str, object], results: dict[str, dict[str, object]]
    ) -> dict[str, object]:
        campaign_id = int(cast(int, results["create_campaign"]["keitaro_campaign_id"]))
        geo = str(payload["geo"])
        name = f"{geo} redirect"
        stream = _adopt(self._gateway.list_streams(campaign_id), name, "forced")
        if stream is None:
            stream = self._gateway.create_stream(
                StreamWrite(
                    campaign_id=campaign_id,
                    name=name,
                    stream_type="forced",
                    schema_name="redirect",
                    action_type="http",
                    action_payload=GOOGLE,
                    position=1,
                    filters=(FilterWrite(name="country", mode="accept", payload=(geo,)),),
                )
            )
        return {"keitaro_stream_id": stream.id, "name": stream.name}

    def _create_fallback(
        self, payload: dict[str, object], results: dict[str, dict[str, object]]
    ) -> dict[str, object]:
        campaign_id = int(cast(int, results["create_campaign"]["keitaro_campaign_id"]))
        offer_id = int(cast(int, payload["offer_id"]))
        name = "Fallback offer"
        stream = _adopt(self._gateway.list_streams(campaign_id), name, "default")
        if stream is None:
            stream = self._gateway.create_stream(
                StreamWrite(
                    campaign_id=campaign_id,
                    name=name,
                    stream_type="default",
                    schema_name="landings",
                    action_type="http",
                    action_payload="",
                    position=2,
                    offers=(OfferLinkWrite(offer_id=offer_id, share=100, state="active"),),
                )
            )
        link = next((item for item in stream.offers if item.offer_id == offer_id), None)
        return {
            "keitaro_stream_id": stream.id,
            "name": stream.name,
            "keitaro_link_id": None if link is None else link.id,
            "share": None if link is None else link.share,
        }

    def _verify(
        self, payload: dict[str, object], results: dict[str, dict[str, object]]
    ) -> dict[str, object]:
        bindings = results["resolve_bindings"]
        campaign_id = int(cast(int, results["create_campaign"]["keitaro_campaign_id"]))
        remote = self._gateway.get_campaign(campaign_id)
        streams = self._gateway.list_streams(campaign_id)
        problems, unverifiable = _shape_problems(
            payload,
            bindings,
            results,
            remote,
            streams,
        )
        if problems:
            raise ServiceError(
                "verify_failed",
                "Verification did not match the requested campaign: " + ", ".join(problems),
                502,
                details={"problems": problems, "unverifiable": unverifiable},
                attention=True,
            )
        return {"domain_id_echo": remote.domain_id, "unverifiable": unverifiable}

    def _succeed(self, operation_id: uuid.UUID, name: str, result: dict[str, object]) -> None:
        with self._sessions() as session:
            operation = session.get(SyncOperation, operation_id)
            if operation is None:
                raise ServiceError("not_found", "Operation was not found.", 404)
            self._apply(session, operation, name, result)
            steps = [dict(step) for step in operation.steps]
            for step in steps:
                if step["name"] == name:
                    step["status"] = "succeeded"
                    step["result"] = result
                    step["error"] = None
            operation.steps = steps
            flag_modified(operation, "steps")
            if name == "persist_mirror":
                operation.status = "succeeded"
                operation.error = None
            session.commit()

    def _fail(self, operation_id: uuid.UUID, name: str, error: ServiceError) -> None:
        with self._sessions() as session:
            operation = session.get(SyncOperation, operation_id)
            if operation is None:
                return
            steps = [dict(step) for step in operation.steps]
            for step in steps:
                if step["name"] == name:
                    step["status"] = "failed"
                    step["error"] = error.message
                    step["error_code"] = error.code
            operation.steps = steps
            flag_modified(operation, "steps")
            operation.error = error.message
            operation.status = "needs_attention" if error.attention else "failed"
            if error.attention and operation.campaign_id is not None:
                campaign = session.get(CampaignMirror, operation.campaign_id)
                if campaign is not None:
                    campaign.status = "needs_attention"
            session.commit()

    def _apply(
        self,
        session: Session,
        operation: SyncOperation,
        name: str,
        result: dict[str, object],
    ) -> None:
        payload = operation.payload
        if name == "create_campaign":
            campaign = _campaign_row(session, operation, payload, result)
            operation.campaign_id = campaign.id
        elif name == "create_filtered_stream":
            campaign = _require_campaign(session, operation)
            _stream_row(
                session,
                campaign,
                result,
                stream_type="forced",
                schema_name="redirect",
                position=1,
                role="filtered_redirect",
                action_payload=GOOGLE,
                filters=[
                    {
                        "name": "country",
                        "mode": "accept",
                        "payload": [str(payload["geo"])],
                    }
                ],
                fingerprint="",
                snapshot=[],
            )
        elif name == "create_fallback_stream":
            campaign = _require_campaign(session, operation)
            offer = _step_result(operation, "check_offer")
            stream = _stream_row(
                session,
                campaign,
                result,
                stream_type="default",
                schema_name="landings",
                position=2,
                role="fallback_offer",
                action_payload="",
                filters=[],
                fingerprint="",
                snapshot=[],
            )
            link_id = result.get("keitaro_link_id")
            reported_share = result.get("share")
            share = reported_share if isinstance(reported_share, int) else 100
            _offer_row(
                session,
                stream,
                offer_id=int(cast(int, payload["offer_id"])),
                offer_name=str(offer["offer_name"]),
                share=share,
                keitaro_link_id=link_id if isinstance(link_id, int) else None,
            )
            session.flush()
            links = list(session.scalars(select(OfferLink).where(OfferLink.stream_id == stream.id)))
            snapshot: list[dict[str, object]] = []
            for link in links:
                row: dict[str, object] = {
                    "offer_id": link.offer_id,
                    "name": link.offer_name,
                    "share": link.share,
                    "pinned": link.pinned,
                    "status": link.status,
                    "sync_state": link.sync_state,
                    "creation_order": link.creation_order,
                    "keitaro_link_id": link.keitaro_link_id,
                }
                snapshot.append(row)
            stream.snapshot = snapshot
            flag_modified(stream, "snapshot")
            stream.remote_fingerprint = remote_fingerprint(
                [(link.keitaro_link_id or 0, link.offer_id, link.share, "active") for link in links]
            )
        elif name == "verify" and result.get("domain_id_echo") is not None:
            campaign = _require_campaign(session, operation)
            bindings = _step_result(operation, "resolve_bindings")
            campaign.domain_binding_confirmed = result["domain_id_echo"] == bindings["domain_id"]
        elif name == "persist_mirror":
            campaign = _require_campaign(session, operation)
            campaign.status = "ready"

    def _status_for(self, operation_id: uuid.UUID) -> int:
        with self._sessions() as session:
            operation = session.get(SyncOperation, operation_id)
            if operation is None:
                return 404
            if operation.status == "succeeded":
                return 200
            if operation.status == "needs_attention":
                return 502
            if operation.status == "failed":
                failed = next(
                    (step for step in operation.steps if step["status"] == "failed"),
                    None,
                )
                if failed and failed["name"] == "check_offer":
                    return 404
                if failed and failed["name"] in {"resolve_bindings", "validate_catalog"}:
                    return 422
                return 502
            return 200


class _HasId(Protocol):
    @property
    def id(self) -> int: ...


def _request_hash(payload: dict[str, object]) -> str:
    material = {
        "name": payload.get("name"),
        "geo": payload.get("geo"),
        "offer_id": payload.get("offer_id"),
        "domain_id": payload.get("domain_id"),
        "group_id": payload.get("group_id"),
        "traffic_source_id": payload.get("traffic_source_id"),
    }
    encoded = json.dumps(material, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _pick[T: _HasId](items: list[T], requested: object, label: str) -> T:
    ordered = sorted(items, key=lambda item: item.id)
    if requested is None:
        if not ordered:
            raise ServiceError(
                "bindings_missing",
                f"No active {label} is available in Keitaro.",
                422,
            )
        return ordered[0]
    if not isinstance(requested, int):
        raise ServiceError("bindings_missing", f"The {label} id is invalid.", 422)
    found = next((item for item in ordered if item.id == requested), None)
    if found is None:
        raise ServiceError("bindings_missing", f"The selected {label} was not found.", 422)
    return found


def _adopt(streams: list[RemoteStream], name: str, stream_type: str) -> RemoteStream | None:
    return next(
        (item for item in streams if item.name == name and item.stream_type == stream_type),
        None,
    )


def _shape_problems(
    payload: dict[str, object],
    bindings: dict[str, object],
    results: dict[str, dict[str, object]],
    remote: RemoteCampaign,
    streams: list[RemoteStream],
) -> tuple[list[str], list[str]]:
    problems: list[str] = []
    unverifiable: list[str] = []
    if remote.name != payload["name"]:
        problems.append("name")
    if remote.group_id != bindings["group_id"]:
        problems.append("group")
    if remote.traffic_source_id != bindings["traffic_source_id"]:
        problems.append("traffic source")
    _expect(remote.campaign_type, "position", "rotation type", problems, unverifiable)
    _expect(remote.state, "active", "campaign state", problems, unverifiable)
    if remote.domain_id is None:
        unverifiable.append("domain")
    elif remote.domain_id != bindings["domain_id"]:
        problems.append("domain")
    if len(streams) != 2:
        problems.append("stream count")
    by_id = {item.id: item for item in streams}
    forced_id = results["create_filtered_stream"]["keitaro_stream_id"]
    fallback_id = results["create_fallback_stream"]["keitaro_stream_id"]
    forced = by_id.get(int(cast(int, forced_id)))
    fallback = by_id.get(int(cast(int, fallback_id)))
    geo = str(payload["geo"])
    if forced is None:
        problems.append("filtered stream")
    else:
        if (forced.stream_type, forced.schema_name) != ("forced", "redirect"):
            problems.append("filtered stream shape")
        _expect(forced.position, 1, "filtered stream position", problems, unverifiable)
        _expect(forced.state, "active", "filtered stream state", problems, unverifiable)
        if forced.action_type != "http" or forced.action_payload != GOOGLE:
            problems.append("filtered redirect")
        if forced.filters is None:
            unverifiable.append("country filter")
        else:
            country = [
                item
                for item in forced.filters
                if item.name == "country" and item.mode == "accept" and item.payload == (geo,)
            ]
            if not country:
                problems.append("country filter")
    offer_id = int(cast(int, payload["offer_id"]))
    if fallback is None:
        problems.append("fallback stream")
    else:
        if (fallback.stream_type, fallback.schema_name) != ("default", "landings"):
            problems.append("fallback stream shape")
        _expect(fallback.position, 2, "fallback stream position", problems, unverifiable)
        _expect(fallback.state, "active", "fallback stream state", problems, unverifiable)
        matches = [
            item
            for item in fallback.offers
            if item.offer_id == offer_id and item.share == 100 and item.state == "active"
        ]
        if len(matches) != 1:
            problems.append("fallback offer")
    if (
        forced is not None
        and fallback is not None
        and forced.position is not None
        and fallback.position is not None
        and forced.position >= fallback.position
    ):
        problems.append("stream order")
    return problems, unverifiable


def _expect(
    actual: object,
    expected: object,
    label: str,
    problems: list[str],
    unverifiable: list[str],
) -> None:
    if actual is None:
        unverifiable.append(label)
    elif actual != expected:
        problems.append(label)


def _step_result(operation: SyncOperation, name: str) -> dict[str, object]:
    for step in operation.steps:
        if step["name"] == name and isinstance(step.get("result"), dict):
            return cast(dict[str, object], step["result"])
    raise ServiceError("journal", f"Step {name} has no recorded result.", 500)


def _require_campaign(session: Session, operation: SyncOperation) -> CampaignMirror:
    if operation.campaign_id is None:
        raise ServiceError("journal", "The campaign mirror is missing.", 500)
    campaign = session.get(CampaignMirror, operation.campaign_id)
    if campaign is None:
        raise ServiceError("journal", "The campaign mirror is missing.", 500)
    return campaign


def _campaign_row(
    session: Session,
    operation: SyncOperation,
    payload: dict[str, object],
    result: dict[str, object],
) -> CampaignMirror:
    remote_id = int(cast(int, result["keitaro_campaign_id"]))
    campaign = None
    if operation.campaign_id is not None:
        campaign = session.get(CampaignMirror, operation.campaign_id)
    if campaign is None:
        campaign = session.scalar(
            select(CampaignMirror).where(CampaignMirror.keitaro_campaign_id == remote_id)
        )
    bindings = _step_result(operation, "resolve_bindings")
    confirmed = bool(result.get("domain_binding_confirmed"))
    if campaign is None:
        campaign = CampaignMirror(
            name=str(payload["name"]),
            geo=str(payload["geo"]),
            seed_offer_id=int(cast(int, payload["offer_id"])),
            keitaro_campaign_id=remote_id,
            domain_id=int(cast(int, bindings["domain_id"])),
            domain_binding_confirmed=confirmed,
            group_id=int(cast(int, bindings["group_id"])),
            traffic_source_id=int(cast(int, bindings["traffic_source_id"])),
            alias=str(payload["alias"]),
            status="partial",
        )
        session.add(campaign)
        session.flush()
        return campaign
    campaign.keitaro_campaign_id = remote_id
    campaign.domain_id = int(cast(int, bindings["domain_id"]))
    campaign.domain_binding_confirmed = confirmed
    campaign.group_id = int(cast(int, bindings["group_id"]))
    campaign.traffic_source_id = int(cast(int, bindings["traffic_source_id"]))
    campaign.alias = str(payload["alias"])
    if campaign.status != "ready":
        campaign.status = "partial"
    return campaign


def _stream_row(
    session: Session,
    campaign: CampaignMirror,
    result: dict[str, object],
    *,
    stream_type: str,
    schema_name: str,
    position: int,
    role: str,
    action_payload: str,
    filters: list[dict[str, object]],
    fingerprint: str,
    snapshot: list[dict[str, object]],
) -> StreamMirror:
    remote_id = int(cast(int, result["keitaro_stream_id"]))
    stream = session.scalar(select(StreamMirror).where(StreamMirror.keitaro_stream_id == remote_id))
    if stream is None:
        stream = StreamMirror(
            campaign_id=campaign.id,
            keitaro_stream_id=remote_id,
            name=str(result["name"]),
            position=position,
            stream_type=stream_type,
            schema_name=schema_name,
            action_type="http",
            action_payload=action_payload,
            role=role,
            filters=filters,
            snapshot=snapshot,
            remote_fingerprint=fingerprint,
        )
        session.add(stream)
        session.flush()
        return stream
    stream.name = str(result["name"])
    stream.position = position
    stream.stream_type = stream_type
    stream.schema_name = schema_name
    stream.action_payload = action_payload
    stream.role = role
    stream.filters = filters
    return stream


def _offer_row(
    session: Session,
    stream: StreamMirror,
    *,
    offer_id: int,
    offer_name: str,
    share: int,
    keitaro_link_id: int | None,
) -> None:
    existing = session.scalar(
        select(OfferLink).where(OfferLink.stream_id == stream.id, OfferLink.offer_id == offer_id)
    )
    if existing is None:
        session.add(
            OfferLink(
                stream_id=stream.id,
                offer_id=offer_id,
                offer_name=offer_name,
                share=share,
                pinned=False,
                status="active",
                sync_state="synced",
                creation_order=1,
                keitaro_link_id=keitaro_link_id,
            )
        )
        return
    existing.offer_name = offer_name
    existing.share = share
    existing.keitaro_link_id = keitaro_link_id
    existing.status = "active"
    existing.sync_state = "synced"
