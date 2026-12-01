from typing import NoReturn

from app.config import Settings
from app.integrations.keitaro.errors import KeitaroNotConfigured
from app.integrations.keitaro.fake import FakeKeitaroGateway
from app.integrations.keitaro.http import HttpxKeitaroGateway
from app.integrations.keitaro.models import CampaignWrite, OfferLinkWrite, StreamWrite
from app.integrations.keitaro.protocol import KeitaroGateway


class UnconfiguredKeitaroGateway:
    """Real mode without a URL or a key. Every call fails the same way."""

    def get_offer(self, offer_id: int) -> NoReturn:
        raise KeitaroNotConfigured()

    def list_offers(self) -> NoReturn:
        raise KeitaroNotConfigured()

    def list_domains(self) -> NoReturn:
        raise KeitaroNotConfigured()

    def list_groups(self) -> NoReturn:
        raise KeitaroNotConfigured()

    def list_traffic_sources(self) -> NoReturn:
        raise KeitaroNotConfigured()

    def list_stream_filters(self) -> NoReturn:
        raise KeitaroNotConfigured()

    def list_stream_actions(self) -> NoReturn:
        raise KeitaroNotConfigured()

    def list_campaigns(self) -> NoReturn:
        raise KeitaroNotConfigured()

    def get_campaign(self, campaign_id: int) -> NoReturn:
        raise KeitaroNotConfigured()

    def create_campaign(self, body: CampaignWrite) -> NoReturn:
        raise KeitaroNotConfigured()

    def list_streams(self, campaign_id: int) -> NoReturn:
        raise KeitaroNotConfigured()

    def get_stream(self, stream_id: int) -> NoReturn:
        raise KeitaroNotConfigured()

    def create_stream(self, body: StreamWrite) -> NoReturn:
        raise KeitaroNotConfigured()

    def update_stream_offers(self, stream_id: int, offers: list[OfferLinkWrite]) -> NoReturn:
        raise KeitaroNotConfigured()


def build_gateway(settings: Settings) -> KeitaroGateway:
    mode = settings.keitaro_mode.strip().lower()
    if mode == "fake":
        return FakeKeitaroGateway()
    if mode == "real":
        if not settings.real_keitaro_configured:
            return UnconfiguredKeitaroGateway()
        return HttpxKeitaroGateway(
            settings.keitaro_url.strip(),
            settings.keitaro_api_key,
            timeout=settings.keitaro_timeout_seconds,
        )
    raise ValueError(f"KEITARO_MODE must be fake or real, got {settings.keitaro_mode!r}.")
