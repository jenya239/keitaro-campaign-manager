import hashlib
import json

from app.domain.fingerprint import remote_fingerprint


def test_fingerprint_sorts_by_offer_id_and_uses_compact_json() -> None:
    # Share order and offer-id order disagree, so sorting by the wrong column changes the hash.
    offers = [(9, 102, 1, "active"), (1, 101, 99, "disabled")]
    rows = sorted(offers, key=lambda item: item[1])
    payload = json.dumps(rows, separators=(",", ":"))
    digest = hashlib.sha256(payload.encode()).hexdigest()
    assert remote_fingerprint(offers) == digest
    assert remote_fingerprint(list(reversed(offers))) == digest
