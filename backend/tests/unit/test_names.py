from app.domain.names import apply_name_prefix


def test_empty_prefix_only_trims() -> None:
    assert apply_name_prefix("  Harbor lane  ", "") == "Harbor lane"
    assert apply_name_prefix("   ", "   ") == ""


def test_blank_name_stays_blank_when_a_prefix_is_set() -> None:
    assert apply_name_prefix("   ", "test_sample_") == ""


def test_prefix_is_applied_once() -> None:
    assert apply_name_prefix("campaign1", "test_sample_") == "test_sample_campaign1"
    assert apply_name_prefix("test_sample_campaign1", "test_sample_") == "test_sample_campaign1"
    assert apply_name_prefix("  campaign1  ", " test_sample_ ") == "test_sample_campaign1"
