"""HTTPX client for Keitaro Admin API v1.

Contract tests lock the paths and bodies. They do not call a live tracker.
"""

import logging
from typing import cast

import httpx

from app.integrations.keitaro.errors import (
    KeitaroNotFound,
    KeitaroRejected,
    KeitaroUnavailable,
)
from app.integrations.keitaro.models import (
    CampaignWrite,
    Domain,
    FilterWrite,
    Group,
    Offer,
    OfferLinkWrite,
    RemoteCampaign,
    RemoteStream,
    StreamActionInfo,
    StreamFilterInfo,
    StreamWrite,
    TrafficSource,
)
from app.integrations.keitaro.parsing import (
    as_list,
    parse_action_info,
    parse_campaign,
    parse_domain,
    parse_filter_info,
    parse_group,
    parse_offer,
    parse_source,
    parse_stream,
)

logger = logging.getLogger(__name__)


class HttpxKeitaroGateway:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        client: httpx.Client | None = None,
        timeout: float = 10.0,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._api_key = api_key
        self._client = client or httpx.Client(timeout=timeout)
        self._owns_client = client is None

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def get_offer(self, offer_id: int) -> Offer:
        return parse_offer(self._request("GET", f"/offers/{offer_id}"))

    def list_offers(self) -> list[Offer]:
        return [parse_offer(item) for item in self._list("GET", "/offers", "offers")]

    def list_domains(self) -> list[Domain]:
        return [parse_domain(item) for item in self._list("GET", "/domains", "domains")]

    def list_groups(self) -> list[Group]:
        return [parse_group(item) for item in self._list("GET", "/groups", "groups")]

    def list_traffic_sources(self) -> list[TrafficSource]:
        return [
            parse_source(item) for item in self._list("GET", "/traffic_sources", "traffic sources")
        ]

    def list_stream_filters(self) -> list[StreamFilterInfo]:
        return [
            parse_filter_info(item)
            for item in self._list("GET", "/stream_filters", "stream filters")
        ]

    def list_stream_actions(self) -> list[StreamActionInfo]:
        return [
            parse_action_info(item)
            for item in self._list("GET", "/streams_actions", "stream actions")
        ]

    def list_campaigns(self) -> list[RemoteCampaign]:
        return [parse_campaign(item) for item in self._list("GET", "/campaigns", "campaigns")]

    def get_campaign(self, campaign_id: int) -> RemoteCampaign:
        return parse_campaign(self._request("GET", f"/campaigns/{campaign_id}"))

    def create_campaign(self, body: CampaignWrite) -> RemoteCampaign:
        payload = {
            "alias": body.alias,
            "name": body.name,
            "type": "position",
            "state": "active",
            "cost_type": "CPC",
            "cost_value": 0,
            "cost_currency": "USD",
            "cookies_ttl": 24,
            "group_id": body.group_id,
            "traffic_source_id": body.traffic_source_id,
            "domain_id": body.domain_id,
        }
        return parse_campaign(self._request("POST", "/campaigns", payload))

    def list_streams(self, campaign_id: int) -> list[RemoteStream]:
        return [
            parse_stream(item)
            for item in self._list("GET", f"/campaigns/{campaign_id}/streams", "streams")
        ]

    def get_stream(self, stream_id: int) -> RemoteStream:
        return parse_stream(self._request("GET", f"/streams/{stream_id}"))

    def create_stream(self, body: StreamWrite) -> RemoteStream:
        payload = {
            "campaign_id": body.campaign_id,
            "name": body.name,
            "type": body.stream_type,
            "schema": body.schema_name,
            "action_type": body.action_type,
            "action_payload": body.action_payload,
            "position": body.position,
            "state": "active",
            "collect_clicks": True,
            "filter_or": False,
            "filters": [_filter_body(item) for item in body.filters],
            "offers": [_offer_body(item) for item in body.offers],
        }
        return parse_stream(self._request("POST", "/streams", payload))

    def update_stream_offers(self, stream_id: int, offers: list[OfferLinkWrite]) -> RemoteStream:
        # PUT replaces only the fields we send. Filters and the redirect URL stay.
        payload: dict[str, object] = {"offers": [_offer_body(item) for item in offers]}
        return parse_stream(self._request("PUT", f"/streams/{stream_id}", payload))

    def _list(self, method: str, path: str, what: str) -> list[object]:
        return as_list(self._request(method, path), what=what)

    def _request(self, method: str, path: str, payload: dict[str, object] | None = None) -> object:
        url = f"{self._base}/admin_api/v1{path}"
        try:
            response = self._client.request(
                method,
                url,
                headers={
                    "Api-Key": self._api_key,
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
        except httpx.TimeoutException as exc:
            raise KeitaroUnavailable("Keitaro timed out.") from exc
        except httpx.HTTPError as exc:
            raise KeitaroUnavailable("Keitaro is unavailable.") from exc
        logger.info("keitaro %s %s -> %s", method, path, response.status_code)
        if response.status_code >= 400:
            self._raise(response)
        return _json_body(response)

    def _raise(self, response: httpx.Response) -> None:
        status = response.status_code
        if status == 404:
            raise KeitaroNotFound()
        if status in {400, 406, 409, 422}:
            raise KeitaroRejected("Keitaro rejected the request.", status_code=status)
        if status in {401, 403}:
            raise KeitaroUnavailable("Keitaro rejected the API key.", status_code=status)
        raise KeitaroUnavailable(f"Keitaro returned HTTP {status}.", status_code=status)


def _json_body(response: httpx.Response) -> object:
    media = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media and media not in {"application/json", "application/problem+json"}:
        raise KeitaroRejected("Keitaro returned a response that was not JSON.")
    try:
        return cast(object, response.json())
    except ValueError:
        raise KeitaroRejected("Keitaro returned a response that was not JSON.") from None


def _filter_body(item: FilterWrite) -> dict[str, object]:
    return {"name": item.name, "mode": item.mode, "payload": list(item.payload)}


def _offer_body(item: OfferLinkWrite) -> dict[str, object]:
    return {"offer_id": item.offer_id, "share": item.share, "state": item.state}
