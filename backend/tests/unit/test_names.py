import pytest

from app.domain.names import apply_name_prefix, real_prefix_problem


def test_empty_prefix_only_trims() -> None:
    assert apply_name_prefix("  Harbor lane  ", "") == "Harbor lane"
    assert apply_name_prefix("   ", "   ") == ""


def test_blank_name_stays_blank_when_a_prefix_is_set() -> None:
    assert apply_name_prefix("   ", "test_sample_") == ""


@pytest.mark.parametrize(
    ("prefix", "problem"),
    [
        ("", "CAMPAIGN_NAME_PREFIX"),
        ("test_", "CAMPAIGN_NAME_PREFIX"),
        ("test_ivanov", "CAMPAIGN_NAME_PREFIX"),
        ("Test_Ivanov_", "CAMPAIGN_NAME_PREFIX"),
        ("campaign_", "CAMPAIGN_NAME_PREFIX"),
        ("test_ivanov_", None),
        ("test_Ivanov2_", None),
    ],
)
def test_real_prefix_shape(prefix: str, problem: str | None) -> None:
    result = real_prefix_problem(prefix)
    if problem is None:
        assert result is None
    else:
        assert result is not None
        assert problem in result


def test_prefix_is_applied_once() -> None:
    assert apply_name_prefix("campaign1", "test_sample_") == "test_sample_campaign1"
    assert apply_name_prefix("test_sample_campaign1", "test_sample_") == "test_sample_campaign1"
    assert apply_name_prefix("  campaign1  ", " test_sample_ ") == "test_sample_campaign1"
