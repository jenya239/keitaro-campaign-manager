from app.domain.geo import GEO_CODES, is_geo, normalize_geo


def test_common_codes_are_accepted_and_unknown_codes_are_not() -> None:
    assert len(GEO_CODES) >= 240
    assert is_geo("au")
    assert normalize_geo(" au ") == "AU"
    assert is_geo("DE")
    assert is_geo("US")
    assert not is_geo("UK")
    assert not is_geo("ZZ")
    assert not is_geo("AUS")
