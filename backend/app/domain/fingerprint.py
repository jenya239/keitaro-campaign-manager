import hashlib
import json


def remote_fingerprint(offers: list[tuple[int, int, int, str]]) -> str:
    """SHA-256 of (link id, offer id, share, state) sorted by offer id."""
    rows = sorted(offers, key=lambda item: item[1])
    payload = json.dumps(rows, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()
