# 11a Confidence scoreboard: metrics
## Goal
Answer "when it says 95%, how often is it right?"
## Task
`scripts/scoreboard.py compute results.json... --out score.json`
Per method, tag and overall:
- n, covered (low <= truth <= high), coverage, and a Wilson 95% interval for coverage (47 of 50 is about 84% to 98%)
- median relative range width (stops huge ranges from gaming coverage)
- median and 90th percentile absolute error, and signed bias
- verdict table: TRUE/FALSE/CANT_TELL against expected; false-confident count; CANT_TELL rate
- refusals and crashes, counted and listed
## Rules
- Real and synthetic cases are never pooled.
- One case counts once: repeated runs of the same case don't raise n.
- n under 20: print "too few cases", no percentage headline.
- Cases used to tune corrections go in `split:"tune"`; the headline uses only `split:"holdout"`.
## Tests
Hand-made fixture with known counts; Wilson values checked; duplicates and small n handled.
