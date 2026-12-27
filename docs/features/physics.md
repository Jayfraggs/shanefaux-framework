# Physics Verification (`physics.py`)

Source: [`claim-detective/scripts/physics.py`](../../claim-detective/scripts/physics.py) · Examples: [`references/physics-examples.md`](../../claim-detective/references/physics-examples.md) · Tests: [`tests/test_physics.py`](../../claim-detective/tests/test_physics.py).

`physics.py` runs unit-checked, uncertainty-propagated physics calculations without `eval`. **Every numeric input must carry uncertainty and units** in the form `"value+-uncertainty unit"` (never bare numbers).

## Dependencies

- `numpy`, `pint`

## Subcommands

### `projectile`
Closed-form ballistics by default, or adaptive RK4 integration with quadratic air drag and wind when `--drag` is set. Supports solving for `range`, `time`, `apex`, `speed`, or `angle` (inverse bisection), or fitting directly against a `video.py` `--track` CSV.

```bash
python3 claim-detective/scripts/physics.py projectile \
  --speed "20+-0.5 m/s" --angle "45+-1 deg" --height "0+-0 m" \
  --solve range --json
```

Optional drag parameters: `--drag --mass "0.145+-0.005 kg" --diameter "0.074+-0.001 m" --cd "0.35+-0.05 dimensionless" --wind "0+-0.5 m/s"`.

### `collision`
1D or 2D (`--2d`) collision solver and momentum/energy/restitution auditor. Also computes average impact force when `--duration` is supplied.

```bash
python3 claim-detective/scripts/physics.py collision \
  --m1 "2+-0 kg" --u1 "3+-0 m/s" --m2 "1+-0 kg" --u2 "0+-0 m/s" \
  --v1 "1+-0 m/s" --v2 "5+-0 m/s" --json
```

### `buoyancy`
Computes float/sink fraction in liquids (`--fluid`) or lifting gas volume (`--gas helium|hot-air`, `--envelope-mass`, `--gas-temp`, `--lift`).

```bash
python3 claim-detective/scripts/physics.py buoyancy \
  --mass "6+-0 kg" --volume "0.01+-0 m^3" --fluid water --json
```

### `units`
Safe Pint unit conversion and dimensional expression checking (no `eval`).

```bash
python3 claim-detective/scripts/physics.py units "100 km/h" --to "m/s" --json
```

### `check`
Compares a measured quantity against documented constants and limits in [`claim-detective/references/limits.json`](../../claim-detective/references/limits.json).

```bash
python3 claim-detective/scripts/physics.py check --quantity g --value "9.81+-0.1 m/s^2" --json
python3 claim-detective/scripts/physics.py check --list --json
```

## Honesty rules

- Every run lists ignored effects explicitly (drag, spin, surface tension, dynamic lift, deformation, air currents).
- Violating a simplified model means **"inconsistent with these assumptions"**, not automatically *"fake"*.
- Exceeding a documented record is labeled **"extraordinary"**, not impossible.
