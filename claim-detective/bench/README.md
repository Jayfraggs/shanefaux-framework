# Adding a real photo case
1. Save your own (or consented) photo as `bench/images/<id>.jpg`.
2. Read pixel points: `python3 scripts/measure.py grid bench/images/<id>.jpg /tmp/grid.png`.
3. Add `bench/cases/<id>.json`:
```json
{"id":"door-chair-01","method":"depth","image":"images/door-chair-01.jpg","args":{"ref":80,"ref_top":[100,50],"ref_base":[100,850],"top":[420,410],"base":[420,760],"horizon":360},"truth":34.5,"claim":40,"expected_verdict":"FALSE","unit":"in","tags":["indoor","level"],"source":"own photo, tape measured"}
```
4. Score: `python3 scripts/bench.py run --tag indoor` (saves to `bench/results/<timestamp>.json`).
5. Compare: `python3 scripts/bench.py compare bench/results/OLD.json bench/results/NEW.json`.
