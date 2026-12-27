# Orchestrator (`investigate/run.py`)

Source: [`claim-detective/scripts/investigate/run.py`](../../claim-detective/scripts/investigate/run.py) · Tests: [`tests/test_orchestrator.py`](../../claim-detective/tests/test_orchestrator.py).

`run.py` tracks the 9-step investigator-mode workflow inside a case directory (`cases/<id>/`), reporting completed steps, blocked steps, and the exact next step so no stage is silently skipped.

## Usage

```bash
python3 claim-detective/scripts/investigate/run.py status cases/demo --json
```

Exits `2` if the case directory does not exist.

## 9-step case workflow

1. **Intake & seal** — [`blind.py seal`](blind-measuring.md)
2. **Blind measure** — [`blind_check.py`](blind-measuring.md) + measurement tool
3. **Witnesses** — [`witnesses.py`](witnesses.md)
4. **Lock & reveal** — [`blind.py lock` / `reveal`](blind-measuring.md)
5. **Error budget** — [`checklist.py` + `budget.py`](error-budget.md)
6. **Suspects** — [`suspects.py rank` / `flip`](sensitivity-and-flip-points.md)
7. **Theory board & clues** — [`theories.py`, `theory_tests.py`](theories-and-tests.md), [`clues.py`](physics-clues.md)
8. **Experiment (optional)** — [`experiment.py`](experiments.md)
9. **Case file & card** — [`report.py`](case-reports-and-scripts.md) + [`card.py`](evidence-card.md)

## Case directory layout

Shared helpers in [`common.py`](../../claim-detective/scripts/investigate/common.py) manage JSON reads/writes, SHA-256 digests, and append-only event logs across `case.json`, `sealed.json`, `lock.json`, `runs/`, `witnesses.json`, `theories.json`, and `case.md`.
