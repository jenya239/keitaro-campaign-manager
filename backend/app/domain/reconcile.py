"""Match remote offer links onto the local rows.

Shares are copied. Nothing in this module redistributes them. Identity is
the offer id: one local row per offer, even when the tracker mints a new
link id.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

LinkStatus = Literal["active", "removed", "disabled"]


@dataclass(frozen=True, slots=True)
class LocalLink:
    offer_id: int
    name: str
    share: int
    pinned: bool
    status: LinkStatus
    sync_state: str
    creation_order: int
    keitaro_link_id: int | None


@dataclass(frozen=True, slots=True)
class RemoteOffer:
    link_id: int
    offer_id: int
    share: int
    state: str


def reconcile_links(
    local: Sequence[LocalLink],
    remote: Sequence[RemoteOffer],
    names: Mapping[int, str],
) -> list[LocalLink]:
    """Return the next link list for one stream.

    Existing rows keep ``creation_order``. Offers that are new on this read
    are appended in the order of ``remote``. A repeated offer id in that
    array is ignored after the first. A remote state other than ``active``
    is stored as disabled so it stays out of the share pool.
    """
    first_remote: dict[int, RemoteOffer] = {}
    for remote_link in remote:
        if remote_link.offer_id not in first_remote:
            first_remote[remote_link.offer_id] = remote_link
    ordered = sorted(local, key=lambda link: (link.creation_order, link.offer_id))
    result: list[LocalLink] = []
    seen: set[int] = set()
    for current in ordered:
        if current.offer_id in seen:
            continue
        seen.add(current.offer_id)
        remote_item = first_remote.get(current.offer_id)
        if remote_item is None:
            result.append(_removed(current, names))
        else:
            result.append(_matched(current, remote_item, names))
    next_order = max((link.creation_order for link in ordered), default=0)
    for remote_link in remote:
        if remote_link.offer_id in seen:
            continue
        seen.add(remote_link.offer_id)
        next_order += 1
        status, sync_state = _remote_state(remote_link.state)
        result.append(
            LocalLink(
                offer_id=remote_link.offer_id,
                name=names.get(remote_link.offer_id, ""),
                share=remote_link.share,
                pinned=False,
                status=status,
                sync_state=sync_state,
                creation_order=next_order,
                keitaro_link_id=remote_link.link_id,
            )
        )
    return result


def _removed(item: LocalLink, names: Mapping[int, str]) -> LocalLink:
    return LocalLink(
        offer_id=item.offer_id,
        name=names.get(item.offer_id) or item.name,
        share=0,
        pinned=item.pinned,
        status="removed",
        sync_state="removed_remote",
        creation_order=item.creation_order,
        keitaro_link_id=None,
    )


def _matched(item: LocalLink, remote: RemoteOffer, names: Mapping[int, str]) -> LocalLink:
    status, sync_state = _remote_state(remote.state)
    return LocalLink(
        offer_id=item.offer_id,
        name=names.get(item.offer_id) or item.name,
        share=remote.share,
        pinned=item.pinned,
        status=status,
        sync_state=sync_state,
        creation_order=item.creation_order,
        keitaro_link_id=remote.link_id,
    )


def _remote_state(state: str) -> tuple[LinkStatus, str]:
    if state == "active":
        return "active", "synced"
    return "disabled", "disabled_remote"
