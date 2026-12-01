"""Local offer search. The Admin API list has no search parameters."""

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SearchOffer:
    id: int
    name: str


def search_offers(
    offers: Sequence[SearchOffer], query: str, *, exclude: set[int] | None = None
) -> list[SearchOffer]:
    text = query.strip()
    if not text:
        return []
    skipped = exclude or set()
    folded = text.casefold()
    matched = [
        offer
        for offer in offers
        if offer.id not in skipped and (text in str(offer.id) or folded in offer.name.casefold())
    ]
    matched.sort(key=lambda offer: offer.id, reverse=True)
    return matched[:20]
