# Shared Result Schema & Exit Codes

All core measurement, rectification, video-motion, and physics scripts emit the same JSON contract when invoked with `--json`. The formal JSON Schema (Draft 2020-12) lives at [`claim-detective/schema/result.schema.json`](../claim-detective/schema/result.schema.json) and is validated in CI by [`test_cli_contract.py`](../claim-detective/tests/cli/test_cli_contract.py).

## Example payload

```json
{
  "schema": 1,
  "method": "plane",
  "estimate": 75.8,
  "low": 73.9,
  "high": 77.8,
  "unit": "in",
  "claim": 79,
  "verdict": "FALSE",
  "assumptions": ["same distance", "reference size within tolerance"],
  "warnings": [],
  "points": {
    "ref_top": [100, 50],
    "ref_base": [100, 850],
    "top": [400, 90],
    "base": [400, 848]
  }
}
```

## Required fields

| Field | Type | Description |
| --- | --- | --- |
| `schema` | `1` (const) | Contract version. |
| `method` | `string` | Tool/method identifier (e.g., `plane`, `depth`, `fall`, `homography`, `projectile`, `collision`, `buoyancy`). |
| `estimate` | `number \| null` | Central estimate (typically Monte Carlo median), or `null` if not computable. |
| `low` | `number \| null` | Lower bound of modeled interval (typically 2.5th percentile). |
| `high` | `number \| null` | Upper bound of modeled interval (typically 97.5th percentile). |
| `unit` | `string` | Measurement unit string. |
| `claim` | `number \| null` | Claimed value being tested, or `null` for open estimation. |
| `verdict` | `"TRUE" \| "FALSE" \| "CANT_TELL" \| null` | Verdict under the shared decision table below. |
| `assumptions` | `string[]` | Explicit modeling assumptions required for the estimate to hold. |
| `warnings` | `string[]` | Risks, wide-range flags, unconfirmed-point warnings, or model caveats. |

## Optional extension fields

`result.schema.json` sets `"additionalProperties": true` so tools can attach rich context without breaking consumers:

- `points` (`object`): clicked coordinates used to render overlays on [`card.py`](features/evidence-card.md).
- `point_sources` (`dict[str, string]`): origin tag per point (e.g., `"auto"`, `"confirmed"`, `"user"`).
- `ref` (`number`), `horizon` (`number`): reference length and horizon row used by `measure.py`.
- Investigator-mode metadata read by `card.py`: `blind_status`, `post_reveal`, `original_result`, `robustness`, `as_seen`, `corrected`, `quantity`.

## Verdict decision table

Implemented in [`measure.verdict()`](../claim-detective/scripts/measure.py#L74-L83) and tested across exact boundaries in [`test_verdict.py`](../claim-detective/tests/safety/test_verdict.py):

| Condition | Result |
| --- | --- |
| Any point source is `"auto"` (case-insensitive) | `CANT_TELL` (adds warning `"unconfirmed points"`) |
| `claim` is `None` (no unconfirmed points) | `null` (`ESTIMATE` on evidence cards) |
| `claim < low` or `claim > high` | `FALSE` |
| `low <= claim <= high` **and** `(high - low) <= 0.1 * estimate` | `TRUE` |
| `low <= claim <= high` **and** `(high - low) > 0.1 * estimate` | `CANT_TELL` (adds warning `"range is wide (>10% of estimate)"`) |

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Success. Under `--json`, stdout contains pure JSON only. |
| `1` | Benchmark regression in `bench.py compare` (false-confident increased or median error worsened by > 0.5 percentage points). |
| `2` | Bad input, missing file, invalid units, unstable geometry, failed hash check, or refused hazard. Stderr prints a short message with no traceback. |
