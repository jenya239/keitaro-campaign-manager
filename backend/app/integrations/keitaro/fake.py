"""In-memory Keitaro used by demo mode and tests.

The data is fictional. Offer replace keeps the link id when the offer id
matches and assigns a new id otherwise. That is the behaviour the editor
expects; it is not evidence about a live tracker.
"""

from dataclasses import dataclass, field
from threading import Lock

from app.integrations.keitaro.errors import KeitaroNotFound, KeitaroRejected, KeitaroUnavailable
from app.integrations.keitaro.models import (
    CampaignWrite,
    Domain,
    Group,
    Offer,
    OfferLinkWrite,
    RemoteCampaign,
    RemoteFilter,
    RemoteOfferLink,
    RemoteStream,
    StreamActionInfo,
    StreamFilterInfo,
    StreamWrite,
    TrafficSource,
)


@dataclass
class _Fault:
    method: str
    path_contains: str
    status_code: int
    times: int
    skip: int = 0
    seen: int = 0


@dataclass
class _StoredCampaign:
    id: int
    name: str
    alias: str
    group_id: int
    traffic_source_id: int
    domain_id: int
    state: str = "active"


@dataclass
class _StoredStream:
    id: int
    campaign_id: int
    name: str
    stream_type: str
    schema_name: str
    position: int
    action_type: str
    action_payload: str
    state: str = "active"
    filters: list[RemoteFilter] = field(default_factory=list)
    offers: list[RemoteOfferLink] = field(default_factory=list)


class FakeKeitaroGateway:
    def __init__(self, *, seed: bool = True) -> None:
        self._lock = Lock()
        self.calls: list[tuple[str, str]] = []
        self._faults: list[_Fault] = []
        self._offers: dict[int, Offer] = {}
        self._domains: dict[int, Domain] = {}
        self._groups: dict[int, Group] = {}
        self._sources: dict[int, TrafficSource] = {}
        self._filters: list[StreamFilterInfo] = []
        self._actions: list[StreamActionInfo] = []
        self._campaigns: dict[int, _StoredCampaign] = {}
        self._streams: dict[int, _StoredStream] = {}
        self._next_campaign = 520
        self._next_stream = 8200
        self._next_link = 71000
        if seed:
            self._seed()

    def arm_fault(
        self,
        *,
        method: str,
        path_contains: str,
        status_code: int,
        times: int = 1,
        skip: int = 0,
    ) -> None:
        with self._lock:
            self._faults.append(
                _Fault(
                    method=method.upper(),
                    path_contains=path_contains,
                    status_code=status_code,
                    times=times,
                    skip=skip,
                )
            )

    def has_stream(self, stream_id: int) -> bool:
        return stream_id in self._streams

    def replace_offers_externally(
        self, stream_id: int, offers: list[OfferLinkWrite]
    ) -> RemoteStream:
        """Apply an edit as if a person saved the stream in the tracker."""
        with self._lock:
            return self._to_stream(self._apply_offers(stream_id, offers))

    def call_count(self, method: str, path_prefix: str) -> int:
        return sum(
            1
            for item_method, path in self.calls
            if item_method == method and path.startswith(path_prefix)
        )

    def get_offer(self, offer_id: int) -> Offer:
        self._guard("GET", f"/offers/{offer_id}")
        with self._lock:
            offer = self._offers.get(offer_id)
            if offer is None or offer.state == "deleted":
                raise KeitaroNotFound(f"Offer {offer_id} was not found.")
            return offer

    def list_offers(self) -> list[Offer]:
        self._guard("GET", "/offers")
        with self._lock:
            return [item for item in self._offers.values() if item.state != "deleted"]

    def list_domains(self) -> list[Domain]:
        self._guard("GET", "/domains")
        with self._lock:
            return list(self._domains.values())

    def list_groups(self) -> list[Group]:
        self._guard("GET", "/groups")
        with self._lock:
            return list(self._groups.values())

    def list_traffic_sources(self) -> list[TrafficSource]:
        self._guard("GET", "/traffic_sources")
        with self._lock:
            return list(self._sources.values())

    def list_stream_filters(self) -> list[StreamFilterInfo]:
        self._guard("GET", "/stream_filters")
        with self._lock:
            return list(self._filters)

    def list_stream_actions(self) -> list[StreamActionInfo]:
        self._guard("GET", "/streams_actions")
        with self._lock:
            return list(self._actions)

    def list_campaigns(self) -> list[RemoteCampaign]:
        self._guard("GET", "/campaigns")
        with self._lock:
            return [self._to_campaign(item) for item in self._campaigns.values()]

    def get_campaign(self, campaign_id: int) -> RemoteCampaign:
        self._guard("GET", f"/campaigns/{campaign_id}")
        with self._lock:
            return self._to_campaign(self._require_campaign(campaign_id))

    def create_campaign(self, body: CampaignWrite) -> RemoteCampaign:
        self._guard("POST", "/campaigns")
        with self._lock:
            campaign_id = self._next_campaign
            self._next_campaign += 1
            stored = _StoredCampaign(
                id=campaign_id,
                name=body.name,
                alias=body.alias,
                group_id=body.group_id,
                traffic_source_id=body.traffic_source_id,
                domain_id=body.domain_id,
            )
            self._campaigns[campaign_id] = stored
            # domain_id is stored, but the documented Campaign response omits it.
            return self._to_campaign(stored)

    def list_streams(self, campaign_id: int) -> list[RemoteStream]:
        self._guard("GET", f"/campaigns/{campaign_id}/streams")
        with self._lock:
            self._require_campaign(campaign_id)
            rows = [item for item in self._streams.values() if item.campaign_id == campaign_id]
            rows.sort(key=lambda item: (item.position, item.id))
            return [self._to_stream(item) for item in rows]

    def get_stream(self, stream_id: int) -> RemoteStream:
        self._guard("GET", f"/streams/{stream_id}")
        with self._lock:
            return self._to_stream(self._require_stream(stream_id))

    def create_stream(self, body: StreamWrite) -> RemoteStream:
        self._guard("POST", "/streams")
        with self._lock:
            self._require_campaign(body.campaign_id)
            stream_id = self._next_stream
            self._next_stream += 1
            offers = [self._new_link(stream_id, item) for item in body.offers]
            stored = _StoredStream(
                id=stream_id,
                campaign_id=body.campaign_id,
                name=body.name,
                stream_type=body.stream_type,
                schema_name=body.schema_name,
                position=body.position,
                action_type=body.action_type,
                action_payload=body.action_payload,
                filters=[
                    RemoteFilter(name=item.name, mode=item.mode, payload=item.payload, id=index + 1)
                    for index, item in enumerate(body.filters)
                ],
                offers=offers,
            )
            self._streams[stream_id] = stored
            return self._to_stream(stored)

    def update_stream_offers(self, stream_id: int, offers: list[OfferLinkWrite]) -> RemoteStream:
        self._guard("PUT", f"/streams/{stream_id}")
        with self._lock:
            return self._to_stream(self._apply_offers(stream_id, offers))

    def _apply_offers(self, stream_id: int, offers: list[OfferLinkWrite]) -> _StoredStream:
        stored = self._require_stream(stream_id)
        existing = {item.offer_id: item for item in stored.offers}
        replaced: list[RemoteOfferLink] = []
        for item in offers:
            previous = existing.get(item.offer_id)
            if previous is None:
                replaced.append(self._new_link(stream_id, item))
            else:
                replaced.append(
                    RemoteOfferLink(
                        id=previous.id,
                        stream_id=stream_id,
                        offer_id=item.offer_id,
                        state=item.state,
                        share=item.share,
                    )
                )
        stored.offers = replaced
        return stored

    def _new_link(self, stream_id: int, item: OfferLinkWrite) -> RemoteOfferLink:
        link_id = self._next_link
        self._next_link += 1
        return RemoteOfferLink(
            id=link_id,
            stream_id=stream_id,
            offer_id=item.offer_id,
            state=item.state,
            share=item.share,
        )

    def _guard(self, method: str, path: str) -> None:
        with self._lock:
            self.calls.append((method, path))
            for fault in self._faults:
                if fault.times <= 0 or fault.method != method or fault.path_contains not in path:
                    continue
                if fault.seen < fault.skip:
                    fault.seen += 1
                    continue
                fault.times -= 1
                self._raise_fault(fault.status_code, path)

    def _raise_fault(self, status_code: int, path: str) -> None:
        if status_code == 404:
            raise KeitaroNotFound(f"Faulted 404 for {path}.")
        if status_code >= 500:
            raise KeitaroUnavailable(
                f"Faulted HTTP {status_code} for {path}.", status_code=status_code
            )
        raise KeitaroRejected(f"Faulted HTTP {status_code} for {path}.", status_code=status_code)

    def _require_campaign(self, campaign_id: int) -> _StoredCampaign:
        stored = self._campaigns.get(campaign_id)
        if stored is None:
            raise KeitaroNotFound(f"Campaign {campaign_id} was not found.")
        return stored

    def _require_stream(self, stream_id: int) -> _StoredStream:
        stored = self._streams.get(stream_id)
        if stored is None:
            raise KeitaroNotFound(f"Stream {stream_id} was not found.")
        return stored

    def _to_campaign(self, stored: _StoredCampaign) -> RemoteCampaign:
        return RemoteCampaign(
            id=stored.id,
            name=stored.name,
            alias=stored.alias,
            group_id=stored.group_id,
            traffic_source_id=stored.traffic_source_id,
            campaign_type="position",
            state=stored.state,
            domain_id=None,
        )

    def _to_stream(self, stored: _StoredStream) -> RemoteStream:
        return RemoteStream(
            id=stored.id,
            campaign_id=stored.campaign_id,
            name=stored.name,
            stream_type=stored.stream_type,
            schema_name=stored.schema_name,
            position=stored.position,
            action_type=stored.action_type,
            action_payload=stored.action_payload,
            state=stored.state,
            filters=tuple(stored.filters),
            offers=tuple(stored.offers),
        )

    def _seed(self) -> None:
        self._domains[7] = Domain(id=7, name="track.example.test", state="active")
        self._domains[8] = Domain(
            id=8, name="old.example.test", state="deleted", default_campaign_id=1
        )
        self._groups[3] = Group(id=3, name="Demo campaigns", type="campaigns")
        self._groups[9] = Group(id=9, name="Demo landers", type="landings")
        self._sources[4] = TrafficSource(id=4, name="Demo Ads", state="active")
        self._sources[6] = TrafficSource(id=6, name="Paused Ads", state="disabled")
        self._filters = [
            StreamFilterInfo(value="country", modes=("accept", "reject")),
            StreamFilterInfo(value="device_type", modes=("accept", "reject")),
        ]
        self._actions = [
            StreamActionInfo(key="http", name="HTTP redirect"),
            StreamActionInfo(key="do_nothing", name="Do nothing"),
        ]
        catalogue = [
            (101, "Northwind Serum [SAMPLE-RO-BE_0009]"),
            (102, "Harbor Tonic"),
            (103, "Paper Lantern"),
            (104, "104 Cinder Balm [SAMPLE-CL-BE_0155] [pl es -]"),
            (105, "105 Alba Cream [SAMPLE-DO-JO_0646] [land es -]"),
            (106, "106 Cinder Note [SAMPLE-CL-BE_0109]"),
            (107, "107 North Joint"),
            (108, "108 North Joint"),
        ]
        for offer_id, name in catalogue:
            self._offers[offer_id] = Offer(id=offer_id, name=name, state="active")
        self._campaigns[510] = _StoredCampaign(
            id=510,
            name="Harbor demo",
            alias="harbor-demo",
            group_id=3,
            traffic_source_id=4,
            domain_id=7,
        )
        self._streams[8101] = _StoredStream(
            id=8101,
            campaign_id=510,
            name="AU redirect",
            stream_type="forced",
            schema_name="redirect",
            position=1,
            action_type="http",
            action_payload="https://www.google.com/",
            filters=[RemoteFilter(id=1, name="country", mode="accept", payload=("AU",))],
        )
        self._streams[8102] = _StoredStream(
            id=8102,
            campaign_id=510,
            name="Fallback offer",
            stream_type="default",
            schema_name="landings",
            position=2,
            action_type="http",
            action_payload="",
            offers=[
                RemoteOfferLink(id=70001, stream_id=8102, offer_id=101, state="active", share=33),
                RemoteOfferLink(id=70002, stream_id=8102, offer_id=102, state="active", share=33),
                RemoteOfferLink(id=70003, stream_id=8102, offer_id=103, state="active", share=34),
            ],
        )
