"""Run the domain tests and exit 1 on any pytest failure.

mutmut treats only exit code 1 as a killed mutant. Pytest uses 2 and 4 when
a mutant breaks collection, so those would be reported as survivors.
"""

import subprocess
import sys

raise SystemExit(
    0
    if subprocess.call(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/unit",
            "tests/replay",
            "-q",
            "--tb=no",
            "-p",
            "no:cacheprovider",
        ]
    )
    == 0
    else 1
)
