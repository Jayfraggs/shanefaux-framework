# Physics Clues (`investigate/clues.py`)

Source: [`claim-detective/scripts/investigate/clues.py`](../../claim-detective/scripts/investigate/clues.py) · Reference: [`clue_map.json`](../../claim-detective/references/clue_map.json) · Tests: [`tests/test_clues_optics.py`](../../claim-detective/tests/test_clues_optics.py), [`tests/test_clues_motion.py`](../../claim-detective/tests/test_clues_motion.py), [`tests/test_clue_map.py`](../../claim-detective/tests/test_clue_map.py).

Checks secondary optical and motion clues for internal consistency and maps saved clue JSON outputs directly onto a case's theory board.

## CLI subcommands

### `shadows` / `reflections`
Checks ray convergence across `[[x1,y1],[x2,y2]]` pixel pairs in `pairs_json` under click jitter `--err` (default `3.0 px`).

```bash
python3 claim-detective/scripts/investigate/clues.py shadows shadow_pairs.json --err 3 --out clue_shadows.json --json
python3 claim-detective/scripts/investigate/clues.py reflections refl_pairs.json --err 3 --out clue_refl.json --json
```

### `pendulum`
Compares observed oscillation period against small/finite-angle pendulum length (`--length` in m, `--period` in s, `--angle` in degrees, default `10`).

```bash
python3 claim-detective/scripts/investigate/clues.py pendulum --length 1.0 --period 2.006 --angle 10 --json
```

### `apply`
Applies saved clue JSON results to a case directory's `theories.json` using [`references/clue_map.json`](../../claim-detective/references/clue_map.json) (overridable via `--map`).

```bash
python3 claim-detective/scripts/investigate/clues.py apply cases/demo clues.json --json
```

## Library helpers

`clues.py` also exposes Python helpers wrapping motion/physics checks for programmatic tests and scripts:
- `check_fall_clue(timestamps, y_m, light_object=False, perspective_skewed=False)`
- `check_projectile_clue(timestamps, x_m, y_m, perspective_skewed=False)`
- `check_collision_clue(m1_range, m2_range, u1, u2, v1, v2, facing_camera=True, tol_rel=0.05)`
