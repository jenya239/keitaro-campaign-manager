import pytest

from app.db import assert_test_database


def test_wipe_guard_refuses_a_database_whose_name_does_not_end_with_test() -> None:
    with pytest.raises(RuntimeError, match="campaigns"):
        assert_test_database("postgresql+psycopg://app:app@localhost:5432/campaigns")
    with pytest.raises(RuntimeError, match="_test"):
        assert_test_database("postgresql://app:app@localhost:5432/campaigns_testing")


def test_wipe_guard_allows_a_name_that_ends_with_test() -> None:
    assert_test_database("postgresql+psycopg://app:app@localhost:5432/campaigns_test")
    assert_test_database("postgresql+psycopg://app:app@localhost:5432/campaigns_e2e_test")
