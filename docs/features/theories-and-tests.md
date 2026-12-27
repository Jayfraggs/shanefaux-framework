# Theories & Diagnostic Tests (`theories.py` & `theory_tests.py`)

Sources: [`theories.py`](../../claim-detective/scripts/investigate/theories.py), [`theory_tests.py`](../../claim-detective/scripts/investigate/theory_tests.py) · Reference: [`theories.json`](../../claim-detective/references/theories.json) · Tests: [`tests/test_theories.py`](../../claim-detective/tests/test_theories.py), [`tests/test_theory_tests.py`](../../claim-detective/tests/test_theory_tests.py).

Maintains a structured board of competing **physical, camera, and editing** explanations (never intent theories) and provides quantitative tests for four common rival hypotheses.

## `theories.py` subcommands

```bash
# Seed cases/demo/theories.json from references/theories.json
python3 claim-detective/scripts/investigate/theories.py init cases/demo --json

# Update one theory status with linked evidence
python3 claim-detective/scripts/investigate/theories.py update cases/demo \
  --id forced_perspective --status weakened --run run_001.json \
  --observation "Floor tiles show aligned depth plane" --falsifiable --json

# Display current board
python3 claim-detective/scripts/investigate/theories.py show cases/demo --json
```

Allowed statuses: `ruled_out`, `supported`, `untested`, `weakened`.

## `theory_tests.py` diagnostic tests

| Subcommand | Required flags | What it tests |
| --- | --- | --- |
| `forced-perspective` | `--apparent`, `--claimed` | Estimates distance ratio needed to create apparent size difference. |
| `playback-speed` | `--a-fit` (`--scale-factor`) | Estimates speed factor explaining an apparent acceleration mismatch vs. `g`. |
| `hidden-support` | `--track`, `--scale-ref-px`, `--scale-ref-len` (`--uncertainty-m`) | Checks tracked motion for non-free-fall forces or hidden supports. |
| `cut-composite` | `clip` | Inspects video clip for jump cuts / discontinuities suggesting compositing or editing. |

All subcommands support `--json`.
