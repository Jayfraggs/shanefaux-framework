# Pack 5: test bench
## Goal
Score the tools against tape-measured truth so every change is judged by numbers.

## Step 1: machine-readable results
Add `--json` and `--unit` to `plane`, `depth`, `fall` in `measure.py`, emitting the shared contract. Put the verdict rule in one function `verdict(low, mid, high, claim)`. Plain text output stays.

## Step 2: case format, `bench/cases/<id>.json`
    {"id":"door-chair-01","method":"depth","image":"images/door-chair-01.jpg",
     "args":{"ref":80,"ref_top":[0,0],"ref_base":[0,0],"top":[0,0],"base":[0,0],"horizon":0},
     "truth":34.5,"claim":40,"expected_verdict":"FALSE","unit":"in",
     "tags":["indoor","level"],"source":"own photo, tape measured"}
`image` is optional for synthetic cases. Images must be my own or used with consent.

## Step 3: `scripts/bench.py`
`bench.py run [--tag X] [--json]` and `bench.py compare old.json new.json`.
Metrics, overall and per method and tag:
- median and worst absolute percent error
- coverage: share of cases where low <= truth <= high
- verdict accuracy
- false-confident count: verdict TRUE or FALSE and wrong (the most important number)
- failures: cases the tool refused or crashed on, listed separately, never dropped
`run` saves to `bench/results/<timestamp>.json`. `compare` exits 1 if false-confident rises or median error worsens by more than 0.5 points.

## Step 4: synthetic cases
`scripts/make_synthetic.py --seed 1 --n 40`: pinhole projection (f=1000 px, cx=500, camera height 1.5 m, horizon y=400), x = cx + f*X/Z, y = horizon + f*(1.5-Y)/Z. Vary depth 2 to 10 m and target height 0.5 to 2.2 m, add 3 px Gaussian click noise. Include cases that must be CANT_TELL. Also generate adversarial cases (horizon off by 40 px, tagged `bad-horizon`).

## Acceptance
- Noise-free synthetic cases: error < 0.1%.
- 3 px noise, correct horizon: median error < 3%, coverage >= 90%. If it misses, report it, don't tune the cases.
- A deliberately broken formula makes `compare` exit 1.
- `bench/README.md` explains how to add a real photo case in under 10 lines.
