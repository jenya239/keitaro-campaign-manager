import pytest

from app.integrations.keitaro.errors import KeitaroUnavailable
from app.integrations.keitaro.fake import FakeKeitaroGateway
from app.integrations.keitaro.models import CampaignWrite, OfferLinkWrite, StreamWrite


def test_create_stores_domain_id_but_does_not_park_the_domain() -> None:
    gateway = FakeKeitaroGateway()
    created = gateway.create_campaign(
        CampaignWrite(alias="cmabc", name="Harbor", group_id=3, traffic_source_id=4, domain_id=7)
    )
    assert created.domain_id is None
    assert gateway._campaigns[created.id].domain_id == 7
    domain = next(item for item in gateway.list_domains() if item.id == 7)
    assert domain.default_campaign_id is None


def test_offer_replace_keeps_ids_and_drops_omissions() -> None:
    gateway = FakeKeitaroGateway()
    stream = gateway.create_stream(
        StreamWrite(
            campaign_id=510,
            name="Fallback offer",
            stream_type="default",
            schema_name="landings",
            action_type="http",
            action_payload="",
            position=2,
            offers=(
                OfferLinkWrite(offer_id=101, share=50),
                OfferLinkWrite(offer_id=102, share=50),
            ),
        )
    )
    first, second = stream.offers
    updated = gateway.update_stream_offers(
        stream.id,
        [
            OfferLinkWrite(offer_id=102, share=40, state="active"),
            OfferLinkWrite(offer_id=104, share=60, state="active"),
        ],
    )
    by_offer = {item.offer_id: item for item in updated.offers}
    assert 101 not in by_offer
    assert by_offer[102].id == second.id
    assert by_offer[102].share == 40
    assert by_offer[104].id != first.id
    assert by_offer[104].id != second.id


def test_fault_fires_once() -> None:
    gateway = FakeKeitaroGateway()
    gateway.arm_fault(method="GET", path_contains="/offers/101", status_code=500, times=1)
    with pytest.raises(KeitaroUnavailable):
        gateway.get_offer(101)
    assert gateway.get_offer(101).name.startswith("Northwind")


def test_seeded_demo_campaign_is_fictional() -> None:
    gateway = FakeKeitaroGateway()
    campaign = gateway.get_campaign(510)
    streams = gateway.list_streams(510)
    assert campaign.name == "Harbor demo"
    assert [item.stream_type for item in streams] == ["forced", "default"]
    assert streams[0].filters[0].payload == ("AU",)
    assert [(item.offer_id, item.share) for item in streams[1].offers] == [
        (101, 33),
        (102, 33),
        (103, 34),
    ]
