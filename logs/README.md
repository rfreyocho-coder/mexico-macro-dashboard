# Refresh logs
One file per run of `update.py` (`refresh_YYYYMMDD_HHMMSSZ.log`, UTC timestamps on every line). "no change: source has no new data" means the source returned exactly the values already stored.

| Log | Where | Result |
|---|---|---|
| 060930Z | GitHub Actions, first cloud run | policy FAIL (FRED timed out from GitHub) → last good data kept, chart flagged stale, exit 1 |
| 061329Z | Local, refresh 1 | all 8 OK |
| 061439Z | Local, refresh 2 | rer FAIL (BLS keyless daily quota used up by testing) → last good data kept, exit 1 |
| 061619Z | GitHub Actions | policy FAIL (Fed page parser lacked lxml, FRED fallback timed out) → kept, exit 1 |
| 062046Z | GitHub Actions, refresh A | all 8 OK, 35 tests pass, 8/8 verify PASS |
| 062340Z | GitHub Actions, refresh B | all 8 OK, identical values (sources had no new data), 8/8 PASS |

Later files are written by the daily scheduled run (19:30 UTC).
