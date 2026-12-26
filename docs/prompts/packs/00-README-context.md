# claim-detective: shared context
Paste this file to the coding agent before any pack.

## Existing repo
    claim-detective/
      SKILL.md                 loop: claim, evidence, reference, measure, calculate, skeptic, verdict
      references/objects.md    typical reference sizes with tolerances
      scripts/measure.py       subcommands: grid, plane, depth, fall
`measure.py`: `plane(ref, rt, rb, t, b)`, `depth(ref, rt, rb, t, b, horizon)` (level camera, flat ground), `simulate(fn, args)` returns (2.5%, median, 97.5%) by Monte Carlo, `report(lo, mid, hi, claim)` prints it. `fall` uses h = g*t^2/2 with plus/minus one frame. `grid` needs Pillow.

## Run order
1. Pack 5 (test bench)  2. Pack 4 (evidence card)  3. Pack 1 (video)  4. Pack 2 (perspective)  5. Pack 3 (forensics)
One pack per agent session. Commit between packs.

## Rules for every pack
- Read the repo before editing. If it differs from this file, the repo wins; report the difference.
- Python 3.10+. One script per tool in `scripts/`, argparse, `--json` output, exit code 0 ok, 2 bad input.
- No network calls. No LLM calls inside scripts. All arithmetic in code.
- Every result carries: estimate, low, high, unit, method, assumptions[], warnings[].
- When the geometry or data can't support an answer, fail with a clear message. Never guess.
- Tests in `tests/` with pytest, using synthetic data with known answers. Do not loosen a tolerance to make a test pass.
- Don't change existing command behaviour. Add to it.
- Public claims and consenting people only. No identifying or locating private people, no body analysis of minors.
- Finish with: files changed, test output pasted, what is still unverified.

## Result JSON (shared contract)
    {"schema":1,"method":"plane","estimate":75.8,"low":73.9,"high":77.8,"unit":"in",
     "claim":79,"verdict":"FALSE","assumptions":["same distance"],"warnings":[],
     "points":{"ref_top":[100,50],"ref_base":[100,850],"top":[400,90],"base":[400,848]}}
`verdict`: TRUE, FALSE, CANT_TELL or null (no claim). FALSE if the claim is outside low..high. TRUE only if inside AND (high-low) <= 0.1*estimate. Otherwise CANT_TELL.
