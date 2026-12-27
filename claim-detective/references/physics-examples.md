# Physics Pack Worked Examples

Every numeric input requires `value+-uncertainty unit` (bare numbers are rejected). All examples use seeded Monte Carlo (`--seed 1`, `4000` runs).

## 1. Projectile
Compute horizontal range of a launch at 20 m/s, 45 deg, from ground level:

```bash
python3 scripts/physics.py projectile \
  --speed "20+-0 m/s" --angle "45+-0 deg" --height "0+-0 m" \
  --solve range --json
```
Expected: `estimate ≈ 40.79 m` (time `2.884 s`, apex `10.20 m`). Add `--drag --mass "0.145+-0.005 kg" --diameter "0.074+-0.001 m" --cd "0.35+-0.05 dimensionless"` to include air drag via adaptive-step RK4.

## 2. Collision
Audit observed velocities after a 2 kg mass at 3 m/s hits a stationary 1 kg mass:

```bash
python3 scripts/physics.py collision \
  --m1 "2+-0 kg" --u1 "3+-0 m/s" \
  --m2 "1+-0 kg" --u2 "0+-0 m/s" \
  --v1 "1+-0 m/s" --v2 "5+-0 m/s" --json
```
Expected: flags `e > 1` / kinetic energy gain and names possible sources (`explosive, spring, motor, external push, or bad measurement`).

## 3. Buoyancy
Check whether a 6 kg, 0.01 m³ object floats in freshwater:

```bash
python3 scripts/physics.py buoyancy \
  --mass "6+-0 kg" --volume "0.01+-0 m^3" --fluid water --json
```
Expected: floats, `0.60` (`60%`) submerged, `98.07 N` buoyant force when fully submerged.

Or helium volume needed to lift 70 kg (no envelope):

```bash
python3 scripts/physics.py buoyancy \
  --lift "70+-0 kg" --gas helium --json
```
Expected: `≈ 66.29 m^3`.

## 4. Units
Convert speed and check a kinetic-energy expression safely using Pint (never `eval`):

```bash
python3 scripts/physics.py units "100 km/h" --to "m/s" --json
python3 scripts/physics.py units check "0.5*(2 kg)*(3 m/s)**2" --expect J --json
```
Expected: `27.778 m/s` and `9.0 J`.

## 5. Check (plausibility)
Compare a measured quantity against `references/limits.json`:

```bash
python3 scripts/physics.py check --quantity g --value "15+-0.5 m/s^2" --json
```
Expected: flags value as `extraordinary` (never `impossible`) and cites the BIPM SI brochure source, conditions, and date.
