"""Campaign names sent to Keitaro.

A configured prefix is applied once. An empty prefix leaves the trimmed name
unchanged. The caller still rejects a blank name and a name longer than the
column allows.
"""


def apply_name_prefix(name: str, prefix: str) -> str:
    trimmed = name.strip()
    marker = prefix.strip()
    if not trimmed or not marker or trimmed.startswith(marker):
        return trimmed
    return f"{marker}{trimmed}"
