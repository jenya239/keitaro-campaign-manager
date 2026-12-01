from app.domain.editor import EditorLink
from app.domain.push import ReturnedOffer, apply_push_response, offers_match, offers_to_send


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
    assert result[101].keitaro_link_id == 70001
    assert result[101].sync_state == "synced"
    assert result[102].sync_state == "removed_synced"
    assert result[102].keitaro_link_id is None
    assert result[102].share == 0
    assert result[104].sync_state == "synced"
    assert result[104].keitaro_link_id == 71050
    assert result[104].creation_order == 4
