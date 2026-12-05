"""Decide what a push sends, and what the response does to local links.

Removed links are omitted. Disabled links are echoed so a replace does not
drop them. The comparison ignores order: the tracker is not documented to
preserve offer-array order.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.domain.editor import EditorLink


@dataclass(frozen=True, slots=True)
class SentOffer:
    offer_id: int
    share: int
    state: str


@dataclass(frozen=True, slots=True)
class ReturnedOffer:
    link_id: int
    offer_id: int
    share: int
    state: str


def offers_to_send(links: Sequence[EditorLink]) -> list[SentOffer]:
    chosen = sorted(
        (link for link in links if link.status != "removed"),
        key=lambda link: (link.creation_order, link.offer_id),
    )
    return [
        SentOffer(
            offer_id=link.offer_id,
            share=link.share,
            state="active" if link.status == "active" else "disabled",
        )
        for link in chosen
    ]


def share_push_problem(intended: Sequence[SentOffer]) -> str | None:
    """Local rule for a push body. None means the body may be sent.

    An empty body would wipe the stream. Active shares are sent as written, so
    a sum other than 100 is rejected rather than hoping the tracker rescales.
    A pinned share of 0 is allowed when the active shares still sum to 100.
    Disabled shares are not part of that sum. None of this is confirmed live.
    """

    if not intended:
        return "empty"
    active = [item.share for item in intended if item.state == "active"]
    if sum(active) != 100:
        return "sum"
    return None


def offers_match(remote: Sequence[ReturnedOffer], intended: Sequence[SentOffer]) -> bool:
    return _pairs(remote) == _pairs(intended)


def apply_push_response(
    local: Sequence[EditorLink], remote: Sequence[ReturnedOffer]
) -> list[EditorLink]:
    """Copy ids and shares from the response. Pins and creation order stay."""
    first: dict[int, ReturnedOffer] = {}
    for item in remote:
        if item.offer_id not in first:
            first[item.offer_id] = item
    result: list[EditorLink] = []
    seen: set[int] = set()
    ordered = sorted(local, key=lambda link: (link.creation_order, link.offer_id))
    for link in ordered:
        if link.offer_id in seen:
            continue
        seen.add(link.offer_id)
        returned = first.get(link.offer_id)
        if link.status == "removed" or returned is None:
            result.append(
                replace(
                    link,
                    share=0,
                    status="removed",
                    sync_state="removed_synced",
                    keitaro_link_id=None,
                )
            )
            continue
        disabled = returned.state != "active"
        result.append(
            replace(
                link,
                share=returned.share,
                status="disabled" if disabled else "active",
                sync_state="disabled_remote" if disabled else "synced",
                keitaro_link_id=returned.link_id,
            )
        )
    next_order = max((link.creation_order for link in ordered), default=0)
    for item in remote:
        if item.offer_id in seen:
            continue
        seen.add(item.offer_id)
        next_order += 1
        disabled = item.state != "active"
        result.append(
            EditorLink(
                offer_id=item.offer_id,
                name="",
                share=item.share,
                pinned=False,
                status="disabled" if disabled else "active",
                sync_state="disabled_remote" if disabled else "synced",
                creation_order=next_order,
                keitaro_link_id=item.link_id,
            )
        )
    return result


def _pairs(rows: Sequence[SentOffer] | Sequence[ReturnedOffer]) -> tuple[tuple[int, int, str], ...]:
    return tuple(sorted((item.offer_id, item.share, item.state) for item in rows))
