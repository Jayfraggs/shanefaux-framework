# Pack 7: physics pack

## Before you start
Give the agent `00-README-context.md` first. Needs pack 5 (`--json`, `verdict()`); uses pack 1 tracks and pack 4 cards if present. Python, numpy; `pint` for units.

## Goal
`scripts/physics.py` with subcommands `projectile`, `collision`, `buoyancy`, `units`, `check`. All share the result contract, plus `"inputs"` and `"equations"`.

## Shared rules
- Every input is `value+-uncertainty unit`, e.g. `20+-1 m/s`. SI internally. Bare numbers are rejected.
- Uncertainty: Monte Carlo, 4000 seeded runs, uniform within the +-; report 2.5/50/97.5%.
- Print assumptions every time (g = 9.80665, rigid bodies, air density 1.225 kg/m3, and so on).
- Invalid input (negative mass, angle outside range) exits 2.
- A claim is judged with the existing `verdict()`. For "is it possible" questions report required value vs stated limit, and say the limit's source. A violated model means "inconsistent with these assumptions", not automatically "fake".

## projectile
    projectile --speed V --angle deg --height H [--drag --mass --diameter --cd] [--wind] --solve range|time|apex|speed|angle [--target D]
- No drag: closed form. Drag: RK4, F = 0.5*rho*Cd*A*v_rel^2, halve the step until range changes < 0.1%.
- Inverse solving: bisection; report both angles when two exist; say "unreachable" when none.
- `--track track.csv` fits x(t), y(t) in the motion plane. Warn that the plane must be roughly square to the camera, and compare fitted vertical acceleration with g.
Tests: 20 m/s, 45 deg, h=0 gives range 40.79 m, time 2.884 s, apex 10.20 m. Drag with Cd=0 matches these within 0.1%. A long drop reaches sqrt(2mg/(rho*A*Cd)).

## collision
    collision --m1 --u1 --m2 --u2 (--e E | --v1 --v2) [--2d with vectors and contact normal]
- Solve from restitution, or audit observed velocities: momentum residual, kinetic energy change, implied e.
- Flag e > 1 or energy gain beyond uncertainty, naming possible sources (explosive, spring, motor, external push, bad measurement).
- With `--duration`, report impulse and average force, labelled average, not peak.
Tests: m1=2 u1=3 m2=1 u2=0: e=1 gives v1=1, v2=4; e=0 gives 2, 2 and 3 J lost. Observed v2=5, v1=1 must flag.

## buoyancy
    buoyancy --mass M --volume V [--fluid water|seawater|air|<density>]
    buoyancy --lift M --gas helium|hot-air [--envelope-mass]
- Report average density, floats/sinks, submerged fraction, buoyant force, or gas volume needed.
- Use densities at stated temperature; air 1.225, helium 0.169 (about 15 C, sea level), water 1000, seawater 1025.
- State that surface tension, motion and dynamic lift are ignored.
Tests: 6 kg, 0.01 m3 in water: floats, 60% submerged, 98.07 N when fully under. Helium lifting 70 kg with no envelope: about 66.3 m3.

## units
    units "100 km/h" --to "m/s"
    units check "0.5*(2 kg)*(3 m/s)**2" --expect J
- Use pint's parser, never `eval`. Dimension mismatch exits 2 and shows both dimensions.
Tests: 100 km/h = 27.778 m/s; the example is 9 J; adding m to s fails.

## check (plausibility)
`references/limits.json`: each entry has quantity, value, conditions, source, date. Start with g and material densities. Add human or vehicle records only with a source I can open; never from memory. Exceeding a record is "extraordinary", not impossible.

## SKILL.md
Add: pick a model, list what it ignores, run it, have the skeptic change the biggest assumption, show whether the verdict survives.

## Acceptance
All tests above pass; same seed gives same output; drag step convergence tested; one worked example per subcommand in `references/physics-examples.md`; five synthetic physics cases added to the bench.
