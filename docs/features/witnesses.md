# Independent Witnesses (`investigate/witnesses.py`)

Source: [`claim-detective/scripts/investigate/witnesses.py`](../../claim-detective/scripts/investigate/witnesses.py) · Tests: [`tests/test_witnesses.py`](../../claim-detective/tests/test_witnesses.py), [`tests/test_witnesses_compare.py`](../../claim-detective/tests/test_witnesses_compare.py).

Coordinates multiple measurements ("witnesses") from different references or methods, scoring independence and refusing to average disagreeing measurements.

## Subcommands

### `plan`
Scores pairwise independence across candidate witnesses and selects up to 3 witnesses. Flags single-witness cases by capping robustness at `FRAGILE` and warns when no second reference is available.

```bash
python3 claim-detective/scripts/investigate/witnesses.py plan cases/demo --out plan.json --json
```

### `compare`
Compares witness intervals against each other and an optional `--claim`.

```bash
python3 claim-detective/scripts/investigate/witnesses.py compare cases/demo \
  --checks checks.json --claim 79 --out compare.json --json
```

## Conflict handling rules

- **Agreeing independent witnesses:** combined via conservative envelope (never falsely narrowed by averaging).
- **Conflicting witnesses:** sets `status: "conflict"`, forces `verdict: "CANT_TELL"`, never averages or silently drops either witness, and emits the 7-step investigation order:
  1. `reference_size`
  2. `depth_difference`
  3. `camera_tilt`
  4. `lens_edge`
  5. `click_error`
  6. `hidden_footwear`
  7. `edited_media`
