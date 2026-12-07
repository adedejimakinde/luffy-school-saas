"""`known_gap("H-xx")`: a test that asserts the *safe* behaviour and is expected to fail.

The audit part 3 brief (`docs/audit/2026-12-part3-offline-limits-backups.md`) asked
for each proof test to be committed as `pytest.mark.xfail(strict=True,
reason="H-xx")`, so CI stays green while the gap is open and the test becomes the
fix's acceptance test. This suite runs on Django's unittest runner, not pytest, so a
pytest mark would do nothing here and the failing assertion would turn CI red.

`unittest.expectedFailure` is the unittest spelling of the same thing, and it is
**strict**: a test marked with it that passes is reported as an "unexpected
success", which makes the run unsuccessful (`FAILED (unexpected successes=1)`), and
`scripts/run-tests.sh` reads that as a failure. So the day a fix lands, the test goes
red and says so — operating rule 5, "a test that asserts a gap": read a red one the
opposite way round, remove the decorator, and keep the test as the acceptance test.

The finding id is kept on the test (`known_gap_finding`) and in its docstring so a
search for `H-01` finds both the report and its proof.

**To see why each one fails**, run with `AUDIT_SHOW_GAPS=1`: the decorator then
leaves the test as it is and the runner prints the real assertion. That is how the
report's evidence was taken, and how a fixer checks the failure is the finding and
not a broken fixture.
"""

import os
import unittest


def known_gap(finding: str):
    """Mark a test as asserting the fix for audit finding `finding`, not yet made."""

    def mark(test):
        test.known_gap_finding = finding
        if os.environ.get("AUDIT_SHOW_GAPS"):
            return test
        return unittest.expectedFailure(test)

    return mark


__all__ = ["known_gap"]
