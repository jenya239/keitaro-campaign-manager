"""Integer share allocation.

M1: each active unpinned offer receives floor(P / n), and the last r offers
in the pre-change display order receive one extra point. P is 100 minus the
sum of pinned active shares. r is P mod n.

Display order is active first, then higher share, then lower creation_order,
then lower offer_id. The extra points use that order computed from the
shares passed in, so the rule does not depend on the shares it produces.

A second call on the result can move the extra points, because those points
change the display order. Callers apply this once per membership change.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

LinkStatus = Literal["active", "removed", "disabled"]


class AllocationError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class ShareLink:
    offer_id: int
    share: int
    pinned: bool
    status: LinkStatus
    creation_order: int


def display_order(links: Sequence[ShareLink]) -> list[ShareLink]:
    return sorted(links, key=_display_key)


def allocate(links: Sequence[ShareLink]) -> list[ShareLink]:
    if any(link.share < 0 for link in links):
        raise AllocationError("negative_share", "Share cannot be negative.")
    pinned = [link for link in links if link.status == "active" and link.pinned]
    unpinned = [link for link in links if link.status == "active" and not link.pinned]
    pinned_sum = sum(link.share for link in pinned)
    if pinned_sum > 100:
        raise AllocationError(
            "pinned_over_100",
            f"Pinned shares sum to {pinned_sum}, which is above 100.",
        )
    pool = 100 - pinned_sum
    ordered = sorted(unpinned, key=lambda item: (-item.share, item.creation_order, item.offer_id))
    assigned: dict[int, int] = {}
    if ordered:
        base, remainder = divmod(pool, len(ordered))
        cutoff = len(ordered) - remainder
        for index, item in enumerate(ordered):
            assigned[item.offer_id] = base + (1 if index >= cutoff else 0)
    result: list[ShareLink] = []
    for link in links:
        if link.status == "removed":
            result.append(_with_share(link, 0))
        elif link.status == "disabled" or link.pinned:
            result.append(link)
        else:
            result.append(_with_share(link, assigned[link.offer_id]))
    return result


def _display_key(link: ShareLink) -> tuple[int, int, int, int]:
    return (0 if link.status == "active" else 1, -link.share, link.creation_order, link.offer_id)


def _with_share(link: ShareLink, share: int) -> ShareLink:
    return ShareLink(
        offer_id=link.offer_id,
        share=share,
        pinned=link.pinned,
        status=link.status,
        creation_order=link.creation_order,
    )
