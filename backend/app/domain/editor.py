"""Local offer edits. Allocation runs once per membership change."""

from dataclasses import dataclass, replace

from app.domain.allocation import AllocationError, ShareLink, allocate
from app.domain.reconcile import LinkStatus

_REMOTE_GONE = frozenset({"removed_synced", "removed_remote"})


class EditError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class EditorLink:
    offer_id: int
    name: str
    share: int
    pinned: bool
    status: LinkStatus
    sync_state: str
    creation_order: int
    keitaro_link_id: int | None


def add_offer(
    links: list[EditorLink],
    snapshot: list[EditorLink],
    *,
    offer_id: int,
    name: str,
) -> list[EditorLink]:
    existing = _find(links, offer_id)
    if existing is not None and existing.status == "removed":
        return bring_back(links, snapshot, offer_id)
    if existing is not None:
        raise EditError("duplicate_offer", "That offer is already on the stream.")
    order = max((item.creation_order for item in links), default=0) + 1
    added = EditorLink(
        offer_id=offer_id,
        name=name,
        share=0,
        pinned=False,
        status="active",
        sync_state="pending_add",
        creation_order=order,
        keitaro_link_id=None,
    )
    return _redistribute([*links, added])


def remove_offer(
    links: list[EditorLink], snapshot: list[EditorLink], offer_id: int
) -> list[EditorLink]:
    current = _require(links, offer_id)
    if current.status == "removed":
        return links
    if current.status != "active":
        raise EditError("not_editable", "A disabled offer cannot be removed.")
    if current.sync_state == "pending_add":
        return _redistribute([item for item in links if item.offer_id != offer_id])
    snap = _find(snapshot, offer_id)
    undoing_restore = snap is not None and snap.status == "removed"
    sync_state = snap.sync_state if undoing_restore and snap is not None else "removed_local"
    removed = replace(current, share=0, status="removed", sync_state=sync_state)
    return _redistribute(_replace(links, removed))


def bring_back(
    links: list[EditorLink], snapshot: list[EditorLink], offer_id: int
) -> list[EditorLink]:
    current = _require(links, offer_id)
    if current.status == "active":
        return links
    if current.status != "removed":
        raise EditError("not_editable", "Only a removed offer can be brought back.")
    snap = _find(snapshot, offer_id)
    remote_gone = snap is not None and snap.status == "removed" and snap.sync_state in _REMOTE_GONE
    restored = replace(
        current,
        status="active",
        sync_state="pending_restore" if remote_gone else "synced",
    )
    return _redistribute(_replace(links, restored))


def pin(
    links: list[EditorLink], snapshot: list[EditorLink], offer_id: int
) -> tuple[list[EditorLink], list[EditorLink]]:
    return _set_pinned(links, snapshot, offer_id, pinned=True)


def unpin(
    links: list[EditorLink], snapshot: list[EditorLink], offer_id: int
) -> tuple[list[EditorLink], list[EditorLink]]:
    return _set_pinned(links, snapshot, offer_id, pinned=False)


def _set_pinned(
    links: list[EditorLink],
    snapshot: list[EditorLink],
    offer_id: int,
    *,
    pinned: bool,
) -> tuple[list[EditorLink], list[EditorLink]]:
    current = _require(links, offer_id)
    if current.status != "active":
        raise EditError("not_editable", "Only an active offer can be pinned.")
    if current.pinned == pinned:
        return links, snapshot
    updated = replace(current, pinned=pinned)
    snap = _find(snapshot, offer_id)
    next_snapshot = snapshot if snap is None else _replace(snapshot, replace(snap, pinned=pinned))
    return _replace(links, updated), next_snapshot


def _redistribute(links: list[EditorLink]) -> list[EditorLink]:
    try:
        allocated = allocate(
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
    except AllocationError as exc:
        raise EditError(exc.code, str(exc)) from exc
    shares = {item.offer_id: item.share for item in allocated}
    return [replace(item, share=shares[item.offer_id]) for item in links]


def _require(links: list[EditorLink], offer_id: int) -> EditorLink:
    found = _find(links, offer_id)
    if found is None:
        raise EditError("not_found", "Offer link was not found.")
    return found


def _find(links: list[EditorLink], offer_id: int) -> EditorLink | None:
    return next((item for item in links if item.offer_id == offer_id), None)


def _replace(links: list[EditorLink], updated: EditorLink) -> list[EditorLink]:
    return [updated if item.offer_id == updated.offer_id else item for item in links]
