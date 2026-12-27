# Sensitivity & Flip Points (`investigate/suspects.py`)

Source: [`claim-detective/scripts/investigate/suspects.py`](../../claim-detective/scripts/investigate/suspects.py) · Tests: [`tests/test_suspects.py`](../../claim-detective/tests/test_suspects.py), [`tests/test_flip_points.py`](../../claim-detective/tests/test_flip_points.py).

Identifies which modeling assumptions contribute the most uncertainty (`rank`) and searches single/pairwise parameter changes that would flip the verdict (`flip`), labeling verdicts `ROBUST` or `FRAGILE`.

## Subcommands

### `rank`
Ranks assumptions/budget terms by their contribution to overall output spread.

```bash
python3 claim-detective/scripts/investigate/suspects.py rank cases/demo --seed 1 --runs 2000 --out suspects.json --json
```

### `flip`
Tests whether plausible individual or pairwise assumption shifts flip the verdict, returning `ROBUST` or `FRAGILE` with the specific flip reason.

```bash
python3 claim-detective/scripts/investigate/suspects.py flip cases/demo --seed 1 --runs 2000 --out flips.json --json
```

Both subcommands accept either a case directory or a budget spec JSON. [`card.py`](evidence-card.md) displays the resulting `ROBUST` / `FRAGILE` pill next to the verdict stamp.
