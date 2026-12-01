"""Staged offer edits and the recorded share patterns. Push is a snapshot copy here."""

import pytest

from app.domain.allocation import ShareLink, display_order
from app.domain.editor import EditError, EditorLink, add_offer, bring_back, pin, remove_offer, unpin
from app.domain.reconcile import LinkStatus
from app.domain.search import SearchOffer, search_offers


def _link(
    offer_id: int,
    share: int,
    order: int,
    *,
    status: LinkStatus = "active",
    sync_state: str = "synced",
    pinned: bool = False,
    link_id: int | None = 1,
) -> EditorLink:
    return EditorLink(
        offer_id=offer_id,
        name=f"Offer {offer_id}",
        share=share,
        pinned=pinned,
        status=status,
        sync_state=sync_state,
        creation_order=order,
        keitaro_link_id=link_id,
    )


def _shares(links: list[EditorLink]) -> dict[int, int]:
    return {item.offer_id: item.share for item in links}


def _screen(links: list[EditorLink]) -> list[tuple[int, int, bool, str]]:
    ordered = display_order(
        [
            ShareLink(
                offer_id=item.offer_id,
                share=item.share,
                pinned=item.pinned,
                status=item.status,
                creation_order=item.creation_order,
            )
            for item in links
        ]
    )
    by_id = {item.offer_id: item for item in links}
    return [
        (item.offer_id, item.share, by_id[item.offer_id].pinned, by_id[item.offer_id].status)
        for item in ordered
    ]


def test_recorded_share_patterns() -> None:
    """VR-01..VR-13. Push and the remote delete are snapshot edits in this test."""
    links = [_link(101, 33, 1), _link(102, 33, 2), _link(103, 34, 3)]
    snapshot = list(links)
    assert _screen(links) == [
        (103, 34, False, "active"),
        (101, 33, False, "active"),
        (102, 33, False, "active"),
    ]

    links = add_offer(links, snapshot, offer_id=104, name="D")
    assert _shares(links) == {101: 25, 102: 25, 103: 25, 104: 25}
    assert _find(links, 104).sync_state == "pending_add"
    snapshot = list(links)  # VR-03 push

    links = add_offer(links, snapshot, offer_id=105, name="E")
    assert _shares(links) == {101: 20, 102: 20, 103: 20, 104: 20, 105: 20}
    links = list(snapshot)  # VR-05 cancel drops E
    assert _shares(links) == {101: 25, 102: 25, 103: 25, 104: 25}

    links = remove_offer(links, snapshot, 102)
    assert _screen(links) == [
        (104, 34, False, "active"),
        (101, 33, False, "active"),
        (103, 33, False, "active"),
        (102, 0, False, "removed"),
    ]
    assert _find(links, 102).sync_state == "removed_local"
    snapshot = list(links)  # VR-07 push

    links = bring_back(links, snapshot, 102)
    assert _shares(links) == {101: 25, 102: 25, 103: 25, 104: 25}
    assert _find(links, 102).sync_state == "synced"
    snapshot = list(links)  # VR-09 push

    # VR-10 fetch: remote deleted A and C and left B and D at 25.
    links = [
        _link(102, 25, 2),
        _link(104, 25, 4),
        _link(101, 0, 1, status="removed", sync_state="removed_remote", link_id=None),
        _link(103, 0, 3, status="removed", sync_state="removed_remote", link_id=None),
    ]
    snapshot = list(links)
    links, snapshot = pin(links, snapshot, 102)
    assert _find(links, 102).pinned is True
    assert _find(snapshot, 102).pinned is True
    assert _shares(links) == {101: 0, 102: 25, 103: 0, 104: 25}

    links = bring_back(links, snapshot, 101)
    assert _screen(links) == [
        (101, 38, False, "active"),
        (104, 37, False, "active"),
        (102, 25, True, "active"),
        (103, 0, False, "removed"),
    ]
    assert _find(links, 101).sync_state == "pending_restore"
    assert _find(snapshot, 102).pinned is True


def test_add_of_a_removed_offer_is_bring_back() -> None:
    links = [_link(101, 100, 1), _link(102, 0, 2, status="removed", sync_state="removed_local")]
    snapshot = [_link(101, 50, 1), _link(102, 50, 2)]
    updated = add_offer(links, snapshot, offer_id=102, name="B")
    assert _find(updated, 102).status == "active"
    assert _find(updated, 102).sync_state == "synced"
    assert len(updated) == 2


def test_remove_pending_add_deletes_it_and_restores_shares() -> None:
    base = [_link(101, 50, 1), _link(102, 50, 2)]
    added = add_offer(base, base, offer_id=103, name="C")
    assert _shares(added) == {101: 33, 102: 33, 103: 34}
    removed = remove_offer(added, base, 103)
    assert [item.offer_id for item in removed] == [101, 102]
    assert _shares(removed) == {101: 50, 102: 50}


def test_second_remove_does_not_redistribute_again() -> None:
    links = [_link(101, 50, 1), _link(102, 50, 2)]
    once = remove_offer(links, links, 102)
    twice = remove_offer(once, links, 102)
    assert twice == once


def test_bring_back_of_active_is_unchanged() -> None:
    links = [_link(101, 100, 1)]
    assert bring_back(links, links, 101) is links


def test_pin_and_unpin_do_not_change_shares() -> None:
    links = [_link(101, 40, 1), _link(102, 60, 2)]
    pinned, snapshot = pin(links, links, 101)
    assert _shares(pinned) == {101: 40, 102: 60}
    assert _find(snapshot, 101).pinned is True
    again, _snapshot = pin(pinned, snapshot, 101)
    assert again == pinned
    unpinned, snapshot = unpin(pinned, snapshot, 101)
    assert _shares(unpinned) == {101: 40, 102: 60}
    assert _find(snapshot, 101).pinned is False
    same, _snapshot = unpin(unpinned, snapshot, 101)
    assert same == unpinned


def test_pin_of_removed_is_rejected() -> None:
    links = [_link(101, 0, 1, status="removed", sync_state="removed_local")]
    with pytest.raises(EditError) as raised:
        pin(links, links, 101)
    assert raised.value.code == "not_editable"


def test_pinned_over_100_does_not_change_shares() -> None:
    links = [
        _link(101, 60, 1, pinned=True),
        _link(102, 50, 2, pinned=True),
    ]
    with pytest.raises(EditError) as raised:
        add_offer(links, links, offer_id=103, name="C")
    assert raised.value.code == "pinned_over_100"
    assert _shares(links) == {101: 60, 102: 50}


def test_duplicate_active_offer_is_rejected() -> None:
    links = [_link(101, 100, 1)]
    with pytest.raises(EditError) as raised:
        add_offer(links, links, offer_id=101, name="A")
    assert raised.value.code == "duplicate_offer"


def test_search_matches_id_or_name_and_caps_results() -> None:
    offers = [
        SearchOffer(101, "Northwind Serum"),
        SearchOffer(104, "104 Cinder Balm"),
        SearchOffer(108, "108 North Joint"),
    ]
    assert search_offers(offers, "  ") == []
    assert [item.id for item in search_offers(offers, "cinder")] == [104]
    assert [item.id for item in search_offers(offers, "10")] == [108, 104, 101]
    assert search_offers(offers, "10", exclude={101, 104}) == [SearchOffer(108, "108 North Joint")]
    many = [SearchOffer(index, f"Offer {index}") for index in range(1, 40)]
    assert [item.id for item in search_offers(many, "offer")][:1] == [39]
    assert len(search_offers(many, "offer")) == 20


def _find(links: list[EditorLink], offer_id: int) -> EditorLink:
    return next(item for item in links if item.offer_id == offer_id)
