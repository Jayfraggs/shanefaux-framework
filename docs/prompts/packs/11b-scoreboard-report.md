# 11b Confidence scoreboard: report and trend
- `scoreboard.py report score.json --out SCOREBOARD.md` plus a PNG calibration chart: nominal 50, 80, 95% against observed coverage. Requires samples or those three intervals in each result; add them to the result JSON without breaking the schema.
- Headline: "Truth inside the 95% range in X of N held-out real cases", with the interval.
- `history.jsonl`: date, commit, case-set hash, metrics. Don't compare trends across different case sets without saying so.
- Coverage under 90%: suggest which error term may be too narrow. Never change ranges automatically.
- Publish totals only for private cases (pack 10.5 rules).
## Tests
Golden report; changed case set is flagged; no case ids from private data appear.
