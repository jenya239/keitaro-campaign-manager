"""Remainder sizes the recording never showed. This is our rule, not a replay."""

from app.domain.allocation import ShareLink, allocate


def test_six_and_seven_offers_follow_m1() -> None:
    six = allocate([_link(index) for index in range(1, 7)])
    assert [item.share for item in six] == [16, 16, 17, 17, 17, 17]
    seven = allocate([_link(index) for index in range(1, 8)])
    assert [item.share for item in seven] == [14, 14, 14, 14, 14, 15, 15]


def _link(offer_id: int) -> ShareLink:
    return ShareLink(
        offer_id=offer_id,
        share=0,
        pinned=False,
        status="active",
        creation_order=offer_id,
    )
