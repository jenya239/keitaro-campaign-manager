from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Offer:
    id: int
    name: str
    state: str = "active"


@dataclass(frozen=True, slots=True)
class Domain:
    id: int
    name: str
    state: str
    default_campaign_id: int | None = None


@dataclass(frozen=True, slots=True)
class Group:
    id: int
    name: str
    type: str


@dataclass(frozen=True, slots=True)
class TrafficSource:
    id: int
    name: str
    state: str


@dataclass(frozen=True, slots=True)
class StreamFilterInfo:
    value: str
    modes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class StreamActionInfo:
    key: str
    name: str


@dataclass(frozen=True, slots=True)
class RemoteFilter:
    name: str
    mode: str
    payload: tuple[str, ...]
    id: int | None = None


@dataclass(frozen=True, slots=True)
class RemoteOfferLink:
    id: int
    stream_id: int
    offer_id: int
    state: str
    share: int


@dataclass(frozen=True, slots=True)
class RemoteStream:
    id: int
    campaign_id: int
    name: str
    stream_type: str
    schema_name: str
    position: int | None
    action_type: str
    action_payload: str
    state: str | None
    filters: tuple[RemoteFilter, ...] | None = ()
    offers: tuple[RemoteOfferLink, ...] = ()


@dataclass(frozen=True, slots=True)
class RemoteCampaign:
    id: int
    name: str
    alias: str
    group_id: int | None
    traffic_source_id: int | None
    campaign_type: str | None
    state: str | None
    # Absent from the documented Campaign response. None means "not confirmed".
    domain_id: int | None = None


@dataclass(frozen=True, slots=True)
class CampaignWrite:
    alias: str
    name: str
    group_id: int
    traffic_source_id: int
    domain_id: int


@dataclass(frozen=True, slots=True)
class FilterWrite:
    name: str
    mode: str
    payload: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class OfferLinkWrite:
    offer_id: int
    share: int
    state: str = "active"


@dataclass(frozen=True, slots=True)
class StreamWrite:
    campaign_id: int
    name: str
    stream_type: str
    schema_name: str
    action_type: str
    action_payload: str
    position: int
    filters: tuple[FilterWrite, ...] = field(default_factory=tuple)
    offers: tuple[OfferLinkWrite, ...] = field(default_factory=tuple)
