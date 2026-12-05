from app.domain.editor import EditorLink
from app.domain.push import (
    ReturnedOffer,
    SentOffer,
    apply_push_response,
    offers_match,
    offers_to_send,
    share_push_problem,
)


def _link(
    offer_id: int,
    share: int,
    order: int,
    *,
    status: str = "active",
    sync_state: str = "synced",
    pinned: bool = False,
    link_id: int | None = 1,
) -> EditorLink:
    return EditorLink(
        offer_id=offer_id,
        name=f"Offer {offer_id}",
        share=share,
        pinned=pinned,
        status=status,  # type: ignore[arg-type]
        sync_state=sync_state,
        creation_order=order,
        keitaro_link_id=link_id,
    )


def test_push_body_omits_removed_and_keeps_disabled_in_creation_order() -> None:
    links = [
        _link(104, 34, 4, sync_state="pending_add", link_id=None),
        _link(102, 10, 2, status="disabled", sync_state="disabled_remote", link_id=70002),
        _link(101, 33, 1, pinned=True),
        _link(103, 0, 3, status="removed", sync_state="removed_local", link_id=70003),
    ]
    sent = offers_to_send(links)
    assert [(item.offer_id, item.share, item.state) for item in sent] == [
        (101, 33, "active"),
        (102, 10, "disabled"),
        (104, 34, "active"),
    ]


def test_match_ignores_order() -> None:
    remote = [
        ReturnedOffer(2, 102, 50, "active"),
        ReturnedOffer(1, 101, 50, "active"),
    ]
    intended = offers_to_send([_link(101, 50, 1), _link(102, 50, 2)])
    assert offers_match(remote, intended)
    assert not offers_match(remote, offers_to_send([_link(101, 40, 1), _link(102, 60, 2)]))


def test_removed_offer_stays_removed_when_the_response_includes_it() -> None:
    local = [_link(101, 0, 1, status="removed", sync_state="removed_local", link_id=1)]
    remote = [ReturnedOffer(9, 101, 100, "active")]
    result = apply_push_response(local, remote)
    assert result[0].status == "removed"
    assert result[0].share == 0
    assert result[0].sync_state == "removed_synced"
    assert result[0].keitaro_link_id is None


def test_duplicate_local_row_does_not_drop_later_offers() -> None:
    local = [
        _link(101, 50, 1, link_id=1),
        _link(101, 50, 2, link_id=2),
        _link(102, 50, 3, link_id=3),
    ]
    remote = [
        ReturnedOffer(1, 101, 50, "active"),
        ReturnedOffer(3, 102, 50, "active"),
    ]
    result = apply_push_response(local, remote)
    assert [(item.offer_id, item.creation_order, item.name) for item in result] == [
        (101, 1, "Offer 101"),
        (102, 3, "Offer 102"),
    ]


def test_response_keeps_disabled_state_and_appends_new_offers() -> None:
    local = [_link(101, 50, 1, link_id=1)]
    remote = [
        ReturnedOffer(1, 101, 40, "disabled"),
        ReturnedOffer(9, 101, 99, "active"),
        ReturnedOffer(3, 105, 60, "active"),
        ReturnedOffer(4, 106, 0, "paused"),
    ]
    result = {item.offer_id: item for item in apply_push_response(local, remote)}
    assert result[101].status == "disabled"
    assert result[101].sync_state == "disabled_remote"
    assert result[101].share == 40
    assert result[101].keitaro_link_id == 1
    assert result[105].creation_order == 2
    assert result[105].pinned is False
    assert result[105].name == ""
    assert result[105].status == "active"
    assert result[105].sync_state == "synced"
    assert result[105].keitaro_link_id == 3
    assert result[106].creation_order == 3
    assert result[106].status == "disabled"
    assert result[106].sync_state == "disabled_remote"


def test_new_offer_on_an_empty_stream_starts_at_order_one() -> None:
    result = apply_push_response([], [ReturnedOffer(3, 105, 100, "active")])
    assert result[0].creation_order == 1
    assert result[0].pinned is False
    assert result[0].name == ""


def test_response_assigns_ids_and_clears_removed() -> None:
    local = [
        _link(101, 33, 1, pinned=True, link_id=70001),
        _link(102, 0, 2, status="removed", sync_state="removed_local", link_id=70002),
        _link(104, 34, 4, sync_state="pending_add", link_id=None),
    ]
    remote = [
        ReturnedOffer(70001, 101, 33, "active"),
        ReturnedOffer(71050, 104, 34, "active"),
    ]
    result = {item.offer_id: item for item in apply_push_response(local, remote)}
    assert result[101].pinned is True
    assert result[101].status == "active"
    assert result[101].keitaro_link_id == 70001
    assert result[101].sync_state == "synced"
    assert result[102].sync_state == "removed_synced"
    assert result[102].keitaro_link_id is None
    assert result[102].share == 0
    assert result[104].status == "active"
    assert result[104].sync_state == "synced"
    assert result[104].keitaro_link_id == 71050
    assert result[104].creation_order == 4


def test_share_rules_reject_empty_and_a_sum_other_than_100() -> None:
    assert share_push_problem([]) == "empty"
    assert share_push_problem([SentOffer(101, 40, "active"), SentOffer(102, 40, "active")]) == "sum"
    assert (
        share_push_problem(
            [
                SentOffer(101, 0, "active"),
                SentOffer(102, 50, "active"),
                SentOffer(103, 50, "active"),
            ]
        )
        is None
    )
    assert (
        share_push_problem([SentOffer(101, 100, "active"), SentOffer(102, 0, "disabled")]) is None
    )
