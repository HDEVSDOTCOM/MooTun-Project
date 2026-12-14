# Phase 5 baseline

Measured on `ui-refresh/phase-5` at `d19928c` before code changes.

| Command | Result |
| --- | --- |
| `pytest -q` | 2,155 passed, 206 subtests passed, 66 warnings (144.61s) |
| `npm test --prefix frontend` | 216 passed across 27 test files |

The initial backend run hit the runner's 120-second timeout. The counts above are from the completed rerun with a longer timeout.
