"""VR-01..VR-13 against the pure editor.

Push and the remote delete are snapshot edits in this file. They are not HTTP.
`test_replay_http.py` drives the same shares through the API and the fake tracker.
"""

from app.domain.allocation import ShareLink, display_order
from app.domain.editor import EditorLink, add_offer, bring_back, pin, remove_offer
from app.domain.reconcile import LinkStatus


def test_recorded_share_patterns() -> None:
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
    snapshot = list(links)  # VR-03 push, represented as accepting the draft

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
    # The snapshot still says removed_local, which is not a remote deletion.
    assert _find(links, 102).sync_state == "synced"
    snapshot = list(links)  # VR-09 push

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


def _find(links: list[EditorLink], offer_id: int) -> EditorLink:
    return next(item for item in links if item.offer_id == offer_id)
