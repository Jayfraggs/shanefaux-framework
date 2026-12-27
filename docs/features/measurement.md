# Measurement (`measure.py`)

Source: [`claim-detective/scripts/measure.py`](../../claim-detective/scripts/measure.py) · Tests: [`tests/unit/test_measure_math.py`](../../claim-detective/tests/unit/test_measure_math.py), [`tests/property/test_measure_properties.py`](../../claim-detective/tests/property/test_measure_properties.py), [`tests/safety/test_verdict.py`](../../claim-detective/tests/safety/test_verdict.py).

`measure.py` provides pixel-grid rendering and three geometric/timing estimators using Python's standard library only (Pillow is imported lazily only for `grid`).

## Subcommands

### `grid`
Draws a labeled pixel coordinate grid over an unrotated RGB image so coordinates can be read accurately and reused directly in `plane`, `depth`, `rectify.py`, and `card.py`.

```bash
python3 claim-detective/scripts/measure.py grid photo.jpg grid.png --step 100
```

Exits `2` with a short stderr message if the source image cannot be opened or the output cannot be saved.

### `plane`
Estimates length when target and reference stand at the **same camera distance**:

`target = ref * dist(top, base) / dist(ref_top, ref_base)`

```bash
python3 claim-detective/scripts/measure.py plane \
  --ref 80 --ref-top 100,100 --ref-base 100,500 \
  --top 300,140 --base 300,500 \
  --err 3 --tol 0.02 --claim 72 --unit in --json
```

### `depth`
Single-view height estimation for objects at **different distances** on flat ground with a roughly level camera and known horizon row `horizon`:

`camera = ref * (ref_base_y - horizon) / (ref_base_y - ref_top_y)`  
`target = camera * (base_y - top_y) / (base_y - horizon)`

```bash
python3 claim-detective/scripts/measure.py depth \
  --ref 2.0 --ref-top 233,233 --ref-base 233,900 \
  --top 680,340 --base 680,700 \
  --horizon 400 --horizon-err 10 \
  --err 3 --tol 0.02 --claim 1.8 --unit m --json
```

### `fall`
Drop height in metres from free-fall frame count assuming real-time footage, start from rest, and no air drag (`h = 0.5 * g * (frames / fps)^2`, `g = 9.80665 m/s²`), with interval bounds at `frames - 1` and `frames + 1`.

```bash
python3 claim-detective/scripts/measure.py fall --frames 36 --fps 30 --claim 7.06 --unit m --json
```

## Uncertainty & safety behavior

- **Monte Carlo simulation:** `plane` and `depth` run `n=4000` seeded iterations (`seed=1`) with Gaussian pixel click jitter (`--err`, default `3`), uniform fractional reference tolerance (`--tol`, default `0.02`), and Gaussian horizon error (`--horizon-err`, default `10` for `depth`). Reports `[2.5%, 50%, 97.5%]`.
- **Unstable geometry refusal:** if fewer than `95%` of samples produce valid finite values, exits `2` (`Unstable geometry: check points and horizon`).
- **Confirmation gate:** pass `--points-json` or `--point-sources top=auto,base=confirmed`. Any `"auto"` source forces `verdict` to `CANT_TELL` and appends `"unconfirmed points"`.
- **Negative coordinates:** use `--flag=value` syntax (e.g., `--ref-top=-250,150`).

## Output contract

Under `--json`, emits the shared [`schema: 1` result](../result-schema.md), including `points`, `ref`, and (for `depth`) `horizon` so [`card.py`](evidence-card.md) can draw exact overlays.
