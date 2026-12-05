"""Campaign names sent to Keitaro.

A configured prefix is applied once. An empty prefix leaves the trimmed name
unchanged. The caller still rejects a blank name and a name longer than the
column allows.

Real mode requires a prefix of the form test_<surname>_.
"""

import re

_REAL_PREFIX = re.compile(r"^test_[A-Za-z0-9]+_$")


def real_prefix_problem(prefix: str) -> str | None:
    if _REAL_PREFIX.fullmatch(prefix.strip()) is None:
        return "CAMPAIGN_NAME_PREFIX must look like test_<surname>_ when KEITARO_MODE=real."
    return None


def name_has_prefix(name: str, prefix: str) -> bool:
    marker = prefix.strip()
    return not marker or name.startswith(marker)


def apply_name_prefix(name: str, prefix: str) -> str:
    trimmed = name.strip()
    marker = prefix.strip()
    if not trimmed or not marker or trimmed.startswith(marker):
        return trimmed
    return f"{marker}{trimmed}"
