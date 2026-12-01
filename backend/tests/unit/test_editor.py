"""Staged offer edits. The recorded share walk lives in tests/replay."""

import pytest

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
    assert "active" in str(raised.value)


def test_pinned_over_100_does_not_change_shares() -> None:
    links = [
        _link(101, 60, 1, pinned=True),
        _link(102, 50, 2, pinned=True),
    ]
    with pytest.raises(EditError) as raised:
        add_offer(links, links, offer_id=103, name="C")
    assert raised.value.code == "pinned_over_100"
    assert _shares(links) == {101: 60, 102: 50}


def test_first_offer_on_an_empty_stream_starts_at_creation_order_one() -> None:
    added = add_offer([], [], offer_id=101, name="A")
    assert len(added) == 1
    assert added[0].creation_order == 1
    assert added[0].share == 100
    assert added[0].sync_state == "pending_add"
    assert added[0].keitaro_link_id is None


def test_disabled_offer_cannot_be_removed_or_brought_back() -> None:
    links = [_link(101, 10, 1, status="disabled", sync_state="disabled_remote")]
    with pytest.raises(EditError) as raised:
        remove_offer(links, links, 101)
    assert raised.value.code == "not_editable"
    assert "disabled" in str(raised.value)
    with pytest.raises(EditError) as raised:
        bring_back(links, links, 101)
    assert raised.value.code == "not_editable"
    assert "removed" in str(raised.value)


def test_missing_offer_is_not_found() -> None:
    with pytest.raises(EditError) as raised:
        remove_offer([], [], 101)
    assert raised.value.code == "not_found"
    assert "not found" in str(raised.value)


def test_bring_back_of_a_gone_remote_offer_is_pending_restore() -> None:
    for sync_state in ("removed_remote", "removed_synced"):
        snapshot = [_link(101, 0, 1, status="removed", sync_state=sync_state)]
        restored = bring_back(snapshot, snapshot, 101)
        assert _find(restored, 101).status == "active"
        assert _find(restored, 101).sync_state == "pending_restore"
        undone = remove_offer(restored, snapshot, 101)
        assert _find(undone, 101).status == "removed"
        assert _find(undone, 101).sync_state == sync_state


def test_duplicate_active_offer_is_rejected() -> None:
    links = [_link(101, 100, 1)]
    with pytest.raises(EditError) as raised:
        add_offer(links, links, offer_id=101, name="A")
    assert raised.value.code == "duplicate_offer"
    assert "already" in str(raised.value)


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
