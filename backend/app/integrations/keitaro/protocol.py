from typing import Protocol

from app.integrations.keitaro.models import (
    CampaignWrite,
    Domain,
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


class KeitaroGateway(Protocol):
    def get_offer(self, offer_id: int) -> Offer: ...

    def list_offers(self) -> list[Offer]: ...

    def list_domains(self) -> list[Domain]: ...

    def list_groups(self) -> list[Group]: ...

    def list_traffic_sources(self) -> list[TrafficSource]: ...

    def list_stream_filters(self) -> list[StreamFilterInfo]: ...

    def list_stream_actions(self) -> list[StreamActionInfo]: ...

    def list_campaigns(self) -> list[RemoteCampaign]: ...

    def get_campaign(self, campaign_id: int) -> RemoteCampaign: ...

    def create_campaign(self, body: CampaignWrite) -> RemoteCampaign: ...

    def list_streams(self, campaign_id: int) -> list[RemoteStream]: ...

    def get_stream(self, stream_id: int) -> RemoteStream: ...

    def create_stream(self, body: StreamWrite) -> RemoteStream: ...

    def update_stream_offers(
        self, stream_id: int, offers: list[OfferLinkWrite]
    ) -> RemoteStream: ...
