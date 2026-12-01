from app.domain.dirty import is_dirty


def test_dirty_compares_offer_share_and_status_and_ignores_order() -> None:
    clean_a = [(2, 50, "active"), (1, 50, "active")]
    clean_b = [(1, 50, "active"), (2, 50, "active")]
    assert is_dirty(clean_a, clean_b) is False
    assert is_dirty([(1, 40, "active")], [(1, 50, "active")]) is True
    assert is_dirty([(1, 50, "removed")], [(1, 50, "active")]) is True
    assert is_dirty([(1, 100, "active")], []) is True
