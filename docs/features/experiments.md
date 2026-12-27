# Safe Home Experiments (`investigate/experiment.py`)

Source: [`claim-detective/scripts/investigate/experiment.py`](../../claim-detective/scripts/investigate/experiment.py) · Tests: [`tests/test_experiment_design.py`](../../claim-detective/tests/test_experiment_design.py), [`tests/test_experiment_results.py`](../../claim-detective/tests/test_experiment_results.py).

Validates safety and hypothesis separability before suggesting a home replication experiment, then records multi-trial results while preserving outliers.

## Subcommands

### `design`
Checks an experiment spec JSON against safety rules and tests whether two competing theory predictions are actually separable above measurement noise.

```bash
python3 claim-detective/scripts/investigate/experiment.py design exp_spec.json --out design.json --json
```

**Safety refusals:** refuses 10 hazard classes defined in `HAZARD_RULES` (`heights`, `human_fall`, `fire`, `mains_electricity`, `chemicals`, `weapons`, `vehicles`, `breath_holding`, `heavy_loads`, `animals`) and returns safer scaled-down alternatives instead of proceeding.

### `add`
Records observed trial results into a case directory and updates the theory board.

```bash
python3 claim-detective/scripts/investigate/experiment.py add cases/demo trials.json --json
```

## Statistical & epistemic rules

- Requires **3 or more trials** before accepting a trial batch.
- **Keeps outliers** (never silently trims inconvenient readings).
- Never rules out `real_as_claimed` based on a home experiment alone.
