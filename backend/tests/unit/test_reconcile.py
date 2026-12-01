"""Link matching on fetch. Shares are copied; nothing is renormalised."""

import pytest

from app.domain.reconcile import LocalLink, RemoteOffer, reconcile_links


def _local(
    offer_id: int,
    share: int,
    order: int,
    *,
    pinned: bool = False,
    keitaro_link_id: int | None = None,
) -> LocalLink:
    return LocalLink(
        offer_id=offer_id,
        name=f"Offer {offer_id}",
        share=share,
        pinned=pinned,
        status="active",
        sync_state="synced",
        creation_order=order,
        keitaro_link_id=70000 + offer_id if keitaro_link_id is None else keitaro_link_id,
    )


def test_fetch_copies_shares_without_normalising() -> None:
    local = [_local(101, 33, 1), _local(102, 33, 2)]
    remote = [
        RemoteOffer(link_id=1, offer_id=101, share=25, state="active"),
        RemoteOffer(link_id=2, offer_id=102, share=25, state="active"),
    ]
    result = reconcile_links(local, remote, {})
    assert [(item.offer_id, item.share, item.status) for item in result] == [
        (101, 25, "active"),
        (102, 25, "active"),
    ]
    assert sum(item.share for item in result) == 50


def test_missing_offer_stays_as_a_removed_tombstone() -> None:
    local = [
        _local(101, 25, 1, pinned=True),
        _local(102, 25, 2),
    ]
    remote = [RemoteOffer(link_id=2, offer_id=102, share=25, state="active")]
    result = {item.offer_id: item for item in reconcile_links(local, remote, {})}
    assert result[101].share == 0
    assert result[101].status == "removed"
    assert result[101].sync_state == "removed_remote"
    assert result[101].pinned is True
    assert result[101].creation_order == 1
    assert result[101].keitaro_link_id is None
    assert result[102].share == 25
    assert result[102].keitaro_link_id == 2


def test_recreated_remote_link_updates_the_same_offer_row() -> None:
    local = [_local(101, 34, 3, keitaro_link_id=70001)]
    remote = [RemoteOffer(link_id=79999, offer_id=101, share=34, state="active")]
    result = reconcile_links(local, remote, {101: "Paper Lantern"})
    assert len(result) == 1
    assert result[0].creation_order == 3
    assert result[0].keitaro_link_id == 79999
    assert result[0].name == "Paper Lantern"


def test_new_offers_append_in_remote_array_order() -> None:
    local = [_local(103, 34, 1), _local(101, 33, 2)]
    remote = [
        RemoteOffer(link_id=3, offer_id=103, share=34, state="active"),
        RemoteOffer(link_id=1, offer_id=101, share=33, state="active"),
        RemoteOffer(link_id=4, offer_id=104, share=10, state="active"),
        RemoteOffer(link_id=5, offer_id=105, share=0, state="active"),
    ]
    result = reconcile_links(local, remote, {104: "Cinder", 105: "Alba"})
    by_offer = {item.offer_id: item for item in result}
    assert by_offer[103].creation_order == 1
    assert by_offer[101].creation_order == 2
    assert by_offer[104].creation_order == 3
    assert by_offer[105].creation_order == 4
    assert by_offer[104].sync_state == "synced"
    assert by_offer[104].pinned is False
    assert [item.offer_id for item in result if item.creation_order > 2] == [104, 105]


def test_disabled_remote_link_keeps_its_share() -> None:
    remote = [
        RemoteOffer(link_id=1, offer_id=101, share=25, state="active"),
        RemoteOffer(link_id=2, offer_id=102, share=10, state="disabled"),
    ]
    result = {item.offer_id: item for item in reconcile_links([], remote, {})}
    assert result[102].status == "disabled"
    assert result[102].sync_state == "disabled_remote"
    assert result[102].share == 10
    assert result[101].share == 25


def test_duplicate_remote_offer_id_keeps_the_first() -> None:
    remote = [
        RemoteOffer(link_id=1, offer_id=101, share=25, state="active"),
        RemoteOffer(link_id=9, offer_id=101, share=70, state="active"),
    ]
    result = reconcile_links([], remote, {})
    assert len(result) == 1
    assert result[0].share == 25
    assert result[0].keitaro_link_id == 1


def test_duplicate_local_offer_does_not_drop_the_rest() -> None:
    local = [_local(101, 50, 1), _local(101, 40, 2), _local(102, 50, 3)]
    remote = [
        RemoteOffer(link_id=1, offer_id=101, share=50, state="active"),
        RemoteOffer(link_id=3, offer_id=102, share=50, state="active"),
    ]
    result = reconcile_links(local, remote, {})
    assert [(item.offer_id, item.creation_order, item.name) for item in result] == [
        (101, 1, "Offer 101"),
        (102, 3, "Offer 102"),
    ]


def test_missing_offer_uses_the_fetched_name() -> None:
    local = [_local(101, 25, 1)]
    result = reconcile_links(local, [], {101: "Fetched name"})
    assert result[0].name == "Fetched name"
    assert result[0].status == "removed"


def test_new_offers_on_an_empty_stream_start_at_order_one() -> None:
    remote = [
        RemoteOffer(link_id=1, offer_id=105, share=60, state="active"),
        RemoteOffer(link_id=9, offer_id=105, share=1, state="active"),
        RemoteOffer(link_id=2, offer_id=106, share=40, state="paused"),
    ]
    result = reconcile_links([], remote, {})
    assert [
        (item.offer_id, item.creation_order, item.status, item.sync_state, item.name, item.pinned)
        for item in result
    ] == [
        (105, 1, "active", "synced", "", False),
        (106, 2, "disabled", "disabled_remote", "", False),
    ]


def test_unknown_remote_state_is_not_treated_as_active() -> None:
    remote = [RemoteOffer(link_id=1, offer_id=101, share=15, state="paused")]
    result = reconcile_links([], remote, {})
    assert result[0].status == "disabled"
    assert result[0].share == 15


def test_repeated_reconcile_is_stable() -> None:
    remote = [
        RemoteOffer(link_id=1, offer_id=102, share=25, state="active"),
        RemoteOffer(link_id=2, offer_id=101, share=25, state="active"),
    ]
    once = reconcile_links([], remote, {101: "A", 102: "B"})
    twice = reconcile_links(once, remote, {101: "A", 102: "B"})
    assert twice == once


@pytest.mark.parametrize("share", [0, 25, 100])
def test_active_share_is_copied_verbatim(share: int) -> None:
    remote = [RemoteOffer(link_id=1, offer_id=101, share=share, state="active")]
    assert reconcile_links([], remote, {})[0].share == share
