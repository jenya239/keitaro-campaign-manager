def projection(links: list[tuple[int, int, str]]) -> tuple[tuple[int, int, str], ...]:
    """Publishable view of a stream: offer id, share, status. Pin is excluded."""
    return tuple(sorted(links))


def is_dirty(live: list[tuple[int, int, str]], snapshot: list[tuple[int, int, str]]) -> bool:
    return projection(live) != projection(snapshot)
