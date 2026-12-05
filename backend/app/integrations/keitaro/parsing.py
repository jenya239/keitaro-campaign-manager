"""Turn Admin API JSON into gateway models.

The reader accepts the response shapes in the OpenAPI document, including the
places where the request and the response disagree (filter payload is an array
on write and a string on read; campaign domain_id exists only on the request).
"""

import json

from app.integrations.keitaro.errors import KeitaroRejected
from app.integrations.keitaro.models import (
    Domain,
    Group,
    Offer,
    RemoteCampaign,
    RemoteFilter,
    RemoteOfferLink,
    RemoteStream,
    StreamActionInfo,
    StreamFilterInfo,
    TrafficSource,
)


def as_object(value: object, *, what: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise KeitaroRejected(f"Keitaro returned an unexpected {what}.")
    return {str(key): item for key, item in value.items()}


def as_list(value: object, *, what: str) -> list[object]:
    if not isinstance(value, list):
        raise KeitaroRejected(f"Keitaro returned an unexpected {what}.")
    return list(value)


def required_int(body: dict[str, object], field: str) -> int:
    value = body.get(field)
    if isinstance(value, bool) or not isinstance(value, int):
        raise KeitaroRejected(f"Keitaro response is missing integer field {field}.")
    return value


def optional_int(body: dict[str, object], field: str) -> int | None:
    value = body.get(field)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        if isinstance(value, str) and value.isdigit():
            return int(value)
        return None
    return value


def optional_text(body: dict[str, object], field: str) -> str | None:
    if field not in body or body[field] is None:
        return None
    value = body[field]
    if isinstance(value, str):
        return value
    return None


def required_str(body: dict[str, object], field: str, default: str = "") -> str:
    value = body.get(field, default)
    if value is None:
        return default
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return json.dumps(value, sort_keys=True)
    return str(value)


def parse_offer(value: object) -> Offer:
    body = as_object(value, what="offer")
    return Offer(
        id=required_int(body, "id"),
        name=required_str(body, "name"),
        state=required_str(body, "state", "active") or "active",
    )


def parse_domain(value: object) -> Domain:
    body = as_object(value, what="domain")
    return Domain(
        id=required_int(body, "id"),
        name=required_str(body, "name"),
        state=required_str(body, "state", "active") or "active",
        default_campaign_id=optional_int(body, "default_campaign_id"),
    )


def parse_group(value: object) -> Group:
    body = as_object(value, what="group")
    return Group(
        id=required_int(body, "id"),
        name=required_str(body, "name"),
        type=required_str(body, "type"),
    )


def parse_source(value: object) -> TrafficSource:
    body = as_object(value, what="traffic source")
    return TrafficSource(
        id=required_int(body, "id"),
        name=required_str(body, "name"),
        state=required_str(body, "state", "active") or "active",
    )


def parse_filter_info(value: object) -> StreamFilterInfo:
    body = as_object(value, what="stream filter")
    modes_raw = body.get("modes")
    modes: list[str] = []
    if isinstance(modes_raw, dict):
        modes = [str(key) for key in modes_raw]
    return StreamFilterInfo(value=required_str(body, "value"), modes=tuple(modes))


def parse_action_info(value: object) -> StreamActionInfo:
    body = as_object(value, what="stream action")
    return StreamActionInfo(key=required_str(body, "key"), name=required_str(body, "name"))


def parse_campaign(value: object) -> RemoteCampaign:
    body = as_object(value, what="campaign")
    return RemoteCampaign(
        id=required_int(body, "id"),
        name=required_str(body, "name"),
        alias=required_str(body, "alias"),
        group_id=optional_int(body, "group_id"),
        traffic_source_id=optional_int(body, "traffic_source_id"),
        campaign_type=optional_text(body, "type"),
        state=optional_text(body, "state"),
        domain_id=optional_int(body, "domain_id"),
    )


def parse_payload(value: object) -> tuple[str, ...]:
    if isinstance(value, list):
        return tuple(str(item) for item in value)
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("["):
            try:
                decoded: object = json.loads(stripped)
            except json.JSONDecodeError:
                return (value,)
            if isinstance(decoded, list):
                return tuple(str(item) for item in decoded)
        if stripped == "":
            return ()
        return (value,)
    return ()


def parse_stream(value: object) -> RemoteStream:
    body = as_object(value, what="stream")
    filters: tuple[RemoteFilter, ...] | None
    if "filters" not in body or body["filters"] is None:
        filters = None
    else:
        parsed_filters: list[RemoteFilter] = []
        for item in as_list(body["filters"], what="filters"):
            raw = as_object(item, what="filter")
            parsed_filters.append(
                RemoteFilter(
                    id=optional_int(raw, "id"),
                    name=required_str(raw, "name"),
                    mode=required_str(raw, "mode"),
                    payload=parse_payload(raw.get("payload")),
                )
            )
        filters = tuple(parsed_filters)
    offers: list[RemoteOfferLink] = []
    for item in as_list(body.get("offers", []), what="offers"):
        raw = as_object(item, what="offer link")
        offers.append(
            RemoteOfferLink(
                id=required_int(raw, "id"),
                stream_id=required_int(raw, "stream_id"),
                offer_id=required_int(raw, "offer_id"),
                state=required_str(raw, "state", "active") or "active",
                share=required_int(raw, "share"),
            )
        )
    return RemoteStream(
        id=required_int(body, "id"),
        campaign_id=required_int(body, "campaign_id"),
        name=required_str(body, "name"),
        stream_type=required_str(body, "type"),
        schema_name=required_str(body, "schema"),
        position=optional_int(body, "position"),
        action_type=required_str(body, "action_type"),
        action_payload=required_str(body, "action_payload"),
        state=optional_text(body, "state"),
        filters=filters,
        offers=tuple(offers),
    )
