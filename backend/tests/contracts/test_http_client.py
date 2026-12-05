"""The HTTP client builds Admin API requests. Responses are prepared fixtures."""

import json
import logging

import httpx
import pytest
from pytest import LogCaptureFixture

from app.integrations.keitaro.errors import KeitaroNotFound, KeitaroRejected, KeitaroUnavailable
from app.integrations.keitaro.http import HttpxKeitaroGateway
from app.integrations.keitaro.models import (
    CampaignWrite,
    FilterWrite,
    OfferLinkWrite,
    StreamWrite,
)

API_KEY = "fixture-key"
BASE = "https://tracker.example.test"


def gateway(handler: httpx.MockTransport) -> HttpxKeitaroGateway:
    return HttpxKeitaroGateway(BASE, API_KEY, client=httpx.Client(transport=handler))


def test_create_campaign_body_binds_domain_on_the_campaign() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "id": 510,
                "name": "Harbor",
                "alias": "cmabc123",
                "group_id": 3,
                "traffic_source_id": 4,
                "type": "position",
                "state": "active",
            },
        )

    created = gateway(httpx.MockTransport(handler)).create_campaign(
        CampaignWrite(
            alias="cmabc123",
            name="Harbor",
            group_id=3,
            traffic_source_id=4,
            domain_id=7,
        )
    )
    request = seen[0]
    assert request.method == "POST"
    assert request.url.path == "/admin_api/v1/campaigns"
    assert request.headers["Api-Key"] == API_KEY
    body = json.loads(request.content)
    assert body["domain_id"] == 7
    assert isinstance(body["domain_id"], int)
    assert isinstance(body["group_id"], int)
    assert isinstance(body["traffic_source_id"], int)
    assert "default_campaign_id" not in body
    assert body["type"] == "position"
    assert body["alias"] == "cmabc123"
    # The documented response schema has no domain_id, so it stays unconfirmed.
    assert created.domain_id is None
    assert created.id == 510


def test_stream_creates_use_forced_redirect_then_default_landings() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        body = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": 8100 + len(seen),
                "campaign_id": 510,
                "name": body["name"],
                "type": body["type"],
                "schema": body["schema"],
                "position": body["position"],
                "action_type": body["action_type"],
                "action_payload": body["action_payload"],
                "state": "active",
                "filters": body["filters"],
                "offers": [
                    {
                        "id": 71000,
                        "stream_id": 8100 + len(seen),
                        "offer_id": item["offer_id"],
                        "state": item["state"],
                        "share": item["share"],
                    }
                    for item in body["offers"]
                ],
            },
        )

    client = gateway(httpx.MockTransport(handler))
    client.create_stream(
        StreamWrite(
            campaign_id=510,
            name="AU redirect",
            stream_type="forced",
            schema_name="redirect",
            action_type="http",
            action_payload="https://www.google.com/",
            position=1,
            filters=(FilterWrite(name="country", mode="accept", payload=("AU",)),),
        )
    )
    client.create_stream(
        StreamWrite(
            campaign_id=510,
            name="Fallback offer",
            stream_type="default",
            schema_name="landings",
            action_type="http",
            action_payload="",
            position=2,
            offers=(OfferLinkWrite(offer_id=101, share=100, state="active"),),
        )
    )
    first = json.loads(seen[0].content)
    second = json.loads(seen[1].content)
    assert seen[0].url.path == "/admin_api/v1/streams"
    assert first["type"] == "forced"
    assert first["schema"] == "redirect"
    assert first["position"] == 1
    assert first["filters"] == [{"name": "country", "mode": "accept", "payload": ["AU"]}]
    assert first["action_payload"] == "https://www.google.com/"
    assert second["type"] == "default"
    assert second["schema"] == "landings"
    assert second["offers"] == [{"offer_id": 101, "share": 100, "state": "active"}]


def test_push_sends_only_offers_on_put() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "id": 8102,
                "campaign_id": 510,
                "name": "Fallback offer",
                "type": "default",
                "schema": "landings",
                "position": 2,
                "action_type": "http",
                "action_payload": "",
                "state": "active",
                "filters": [],
                "offers": [
                    {
                        "id": 70001,
                        "stream_id": 8102,
                        "offer_id": 101,
                        "state": "active",
                        "share": 38,
                    }
                ],
            },
        )

    gateway(httpx.MockTransport(handler)).update_stream_offers(
        8102,
        [OfferLinkWrite(offer_id=101, share=38, state="active")],
    )
    request = seen[0]
    assert request.method == "PUT"
    assert request.url.path == "/admin_api/v1/streams/8102"
    assert set(json.loads(request.content)) == {"offers"}


def test_get_offer_path_and_missing_offer() -> None:
    def missing(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/admin_api/v1/offers/404"
        assert request.headers["Api-Key"] == API_KEY
        return httpx.Response(404, json={"error": "missing"})

    with pytest.raises(KeitaroNotFound):
        gateway(httpx.MockTransport(missing)).get_offer(404)


def test_filter_payload_string_is_accepted_on_read() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/admin_api/v1/campaigns/510/streams"
        return httpx.Response(
            200,
            json=[
                {
                    "id": 8101,
                    "campaign_id": 510,
                    "name": "AU redirect",
                    "type": "forced",
                    "schema": "redirect",
                    "position": 1,
                    "action_type": "http",
                    "action_payload": "https://www.google.com/",
                    "state": "active",
                    "filters": [
                        {"id": 1, "name": "country", "mode": "accept", "payload": '["AU"]'}
                    ],
                    "offers": [],
                }
            ],
        )

    streams = gateway(httpx.MockTransport(handler)).list_streams(510)
    assert streams[0].filters[0].payload == ("AU",)


def test_rejected_body_does_not_keep_the_api_key() -> None:
    secret = "fixture-key"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text=f"bad alias and key {secret}")

    with pytest.raises(KeitaroRejected) as caught:
        gateway(httpx.MockTransport(handler)).create_campaign(
            CampaignWrite(alias="x", name="n", group_id=1, traffic_source_id=1, domain_id=1)
        )
    assert secret not in str(caught.value)
    assert "bad alias" not in str(caught.value)


def test_invalid_json_is_a_typed_error_and_is_not_logged(caplog: LogCaptureFixture) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b'{"not": "closed"',
            headers={"content-type": "application/json", "X-Trace": "trace-secret"},
        )

    with caplog.at_level(logging.DEBUG):
        with pytest.raises(KeitaroRejected) as caught:
            gateway(httpx.MockTransport(handler)).get_campaign(1)
    assert "closed" not in str(caught.value)
    assert "trace-secret" not in caplog.text
    assert "closed" not in caplog.text
    assert API_KEY not in caplog.text


def test_wrong_content_type_is_a_typed_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b"<html>secret-page</html>",
            headers={"content-type": "text/html"},
        )

    with pytest.raises(KeitaroRejected) as caught:
        gateway(httpx.MockTransport(handler)).get_campaign(1)
    assert "secret-page" not in str(caught.value)


def test_unexpected_campaign_shape_is_a_typed_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": 1, "name": {"secret": "nested"}})

    with pytest.raises(KeitaroRejected) as caught:
        gateway(httpx.MockTransport(handler)).get_campaign(1)
    assert "nested" not in str(caught.value)
    assert "secret" not in str(caught.value)


def test_timeout_is_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timed out")

    with pytest.raises(KeitaroUnavailable):
        gateway(httpx.MockTransport(handler)).list_domains()
