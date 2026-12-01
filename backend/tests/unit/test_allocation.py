"""M1 allocation. These tests specify the rule; they do not replay a recording."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.allocation import AllocationError, ShareLink, allocate, display_order

Status = st.sampled_from(("active", "removed", "disabled"))


def link(
    offer_id: int,
    share: int,
    *,
    pinned: bool = False,
    status: str = "active",
    creation_order: int | None = None,
) -> ShareLink:
    return ShareLink(
        offer_id=offer_id,
        share=share,
        pinned=pinned,
        status=status,  # type: ignore[arg-type]
        creation_order=offer_id if creation_order is None else creation_order,
    )


def shares(links: list[ShareLink]) -> dict[int, int]:
    return {item.offer_id: item.share for item in allocate(links)}


def _by_offer(links: list[ShareLink]) -> list[int]:
    assigned = shares(links)
    return [assigned[item.offer_id] for item in links]


def test_equal_splits_for_one_to_five() -> None:
    # Equal incoming shares, so pre-order is creation order and the extra
    # points land on the last rows. Asserted in that order, not display order:
    # display order would move the larger shares to the top.
    expected = {
        1: [100],
        2: [50, 50],
        3: [33, 33, 34],
        4: [25, 25, 25, 25],
        5: [20, 20, 20, 20, 20],
    }
    for count, want in expected.items():
        links = [link(index, 0) for index in range(1, count + 1)]
        assert _by_offer(links) == want


def test_remainder_two_or_more_is_the_m1_decision() -> None:
    # n=6, P=100, r=4. Last four in pre-order receive +1. Not a recorded state.
    six = [link(index, 0) for index in range(1, 7)]
    assert _by_offer(six) == [16, 16, 17, 17, 17, 17]
    # n=7, P=100, r=2.
    seven = [link(index, 0) for index in range(1, 8)]
    assert _by_offer(seven) == [14, 14, 14, 14, 14, 15, 15]


def test_remainder_goes_to_the_last_pre_change_display_rows() -> None:
    # Equal shares, so pre-order is creation order. Removing the second link
    # leaves creation order 1, 3, 4. The last of those receives 34.
    links = [
        link(1, 25),
        link(2, 25, status="removed"),
        link(3, 25),
        link(4, 25),
    ]
    assert shares(links) == {1: 33, 2: 0, 3: 33, 4: 34}


def test_pinned_share_is_kept_and_the_rest_split_the_pool() -> None:
    # Pre-order of the unpinned rows is share descending: 4 (25) then 1 (0).
    links = [
        link(1, 0),
        link(2, 25, pinned=True),
        link(3, 0, status="removed"),
        link(4, 25),
    ]
    assert shares(links) == {1: 38, 2: 25, 3: 0, 4: 37}


def test_two_pins_split_the_remainder_evenly_when_r_is_zero() -> None:
    links = [
        link(1, 30, pinned=True),
        link(2, 30, pinned=True),
        link(3, 10),
        link(4, 10),
    ]
    assert shares(links) == {1: 30, 2: 30, 3: 20, 4: 20}


def test_pinned_sum_of_100_gives_unpinned_links_zero() -> None:
    links = [link(1, 100, pinned=True), link(2, 25)]
    assert shares(links) == {1: 100, 2: 0}


def test_pinned_sum_of_101_is_rejected() -> None:
    links = [link(1, 100, pinned=True), link(2, 1, pinned=True)]
    with pytest.raises(AllocationError) as caught:
        allocate(links)
    assert caught.value.code == "pinned_over_100"


def test_display_order_keeps_a_small_active_offer_above_a_large_removed_one() -> None:
    links = [link(1, 90, status="removed"), link(2, 10)]
    assert [item.offer_id for item in display_order(links)] == [2, 1]


def test_pinned_sum_above_100_is_rejected_without_a_partial_result() -> None:
    links = [link(1, 60, pinned=True), link(2, 50, pinned=True), link(3, 10)]
    with pytest.raises(AllocationError) as caught:
        allocate(links)
    assert caught.value.code == "pinned_over_100"
    assert "above 100" in str(caught.value)
    assert [item.share for item in links] == [60, 50, 10]


def test_all_pinned_below_100_are_left_alone() -> None:
    links = [link(1, 40, pinned=True), link(2, 40, pinned=True)]
    assert shares(links) == {1: 40, 2: 40}


def test_removed_links_are_zero_and_do_not_take_a_point() -> None:
    links = [link(1, 50), link(2, 40, status="removed"), link(3, 50)]
    assert shares(links) == {1: 50, 2: 0, 3: 50}


def test_disabled_links_keep_their_share_and_stay_out_of_the_pool() -> None:
    links = [link(1, 0), link(2, 15, status="disabled"), link(3, 0)]
    assert shares(links) == {1: 50, 2: 15, 3: 50}


def test_display_order_puts_active_before_removed_even_at_share_zero() -> None:
    # Decision: an active 0% row stays above a removed row. The recording
    # could not separate "share 0 sorts last" from "removed sorts last".
    links = [link(1, 0, status="removed"), link(2, 0)]
    ordered = display_order(allocate(links))
    assert [item.offer_id for item in ordered] == [2, 1]
    assert ordered[0].share == 100


def test_same_input_is_deterministic_and_creation_order_is_stable() -> None:
    links = [link(4, 10), link(1, 10), link(3, 80), link(2, 0, status="removed")]
    first = allocate(links)
    second = allocate(links)
    assert first == second
    assert [item.creation_order for item in first] == [4, 1, 3, 2]


def test_negative_share_is_rejected() -> None:
    with pytest.raises(AllocationError) as caught:
        allocate([link(1, -1)])
    assert caught.value.code == "negative_share"
    assert "negative" in str(caught.value)


@given(
    st.lists(
        st.tuples(
            st.integers(min_value=0, max_value=80),
            st.booleans(),
            Status,
        ),
        min_size=0,
        max_size=8,
        unique_by=lambda item: item,
    )
)
@settings(max_examples=80)
def test_m1_properties(rows: list[tuple[int, bool, str]]) -> None:
    links = [
        link(index + 1, share, pinned=pinned, status=status)
        for index, (share, pinned, status) in enumerate(rows)
    ]
    pinned_sum = sum(item.share for item in links if item.status == "active" and item.pinned)
    if any(item.share < 0 for item in links) or pinned_sum > 100:
        with pytest.raises(AllocationError):
            allocate(links)
        return
    result = allocate(links)
    by_id = {item.offer_id: item for item in result}
    for item in links:
        got = by_id[item.offer_id]
        assert got.creation_order == item.creation_order
        assert got.pinned is item.pinned
        assert got.status == item.status
        if item.status == "removed":
            assert got.share == 0
        if item.status == "disabled":
            assert got.share == item.share
        if item.status == "active" and item.pinned:
            assert got.share == item.share
    unpinned = [item for item in links if item.status == "active" and not item.pinned]
    active_sum = sum(item.share for item in result if item.status == "active")
    if not unpinned:
        assert active_sum == pinned_sum
        return
    pool = 100 - pinned_sum
    base, remainder = divmod(pool, len(unpinned))
    ordered = sorted(unpinned, key=lambda item: (-item.share, item.creation_order, item.offer_id))
    got_shares = [by_id[item.offer_id].share for item in ordered]
    assert got_shares == [base] * (len(unpinned) - remainder) + [base + 1] * remainder
    assert active_sum == 100
