# Error Budget & Visibility Checklist (`budget.py` & `checklist.py`)

Sources: [`budget.py`](../../claim-detective/scripts/investigate/budget.py), [`checklist.py`](../../claim-detective/scripts/investigate/checklist.py) · Reference: [`corrections.json`](../../claim-detective/references/corrections.json) · Tests: [`tests/test_budget.py`](../../claim-detective/tests/test_budget.py), [`tests/test_corrections.py`](../../claim-detective/tests/test_corrections.py).

Models real-world offsets (footwear, hair, headwear, posture/slouch, camera cues) separately from raw pixel measurement error so reports display both the *as seen* value and the corrected range.

## `checklist.py`

Maps visibility answers (`seen`, `not_visible`, `none`, `no`, etc.) into Monte Carlo budget terms using [`corrections.json`](../../claim-detective/references/corrections.json).

```bash
python3 claim-detective/scripts/investigate/checklist.py checklist.json --out terms.json --json
```

Key safety rules enforced in `build_terms_from_checklist()`:
- **Hidden feet or floor contact:** sets `force_cant_tell = True` and adds a warning requiring a full-body photo showing shoes and ground contact.
- **Unknown footwear:** widens the range to cover barefoot through boots (`footwear_unknown`) — **never** assumes zero.
- **Bent leg / leaning:** adds `bent_leg_leaning` and sets `force_cant_tell = True`.
- **Heels / platforms:** widens range and warns to measure shoe height directly.

## `budget.py`

Applies Monte Carlo sampling over a measurement interval plus error-budget terms to produce both `as_seen` and corrected intervals.

```bash
python3 claim-detective/scripts/investigate/budget.py spec.json --seed 1 --runs 4000 --out budget.json --json
```

[`card.py`](evidence-card.md) displays both lines (`As seen: ...` and `Barefoot estimate` / `Corrected estimate`) when present in the result JSON.
