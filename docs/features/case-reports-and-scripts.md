# Case Reports & Video Scripts (`investigate/report.py`)

Source: [`claim-detective/scripts/investigate/report.py`](../../claim-detective/scripts/investigate/report.py) · Tests: [`tests/test_report.py`](../../claim-detective/tests/test_report.py), [`tests/test_script.py`](../../claim-detective/tests/test_script.py).

Generates auditable 11-section Markdown case files (`case.md`) and timed two-column video scripts (`60`, `90`, or `180` seconds) directly from saved case artifacts.

## Subcommands

### `build`
Compiles `cases/<id>/` into a Markdown case report.

```bash
python3 claim-detective/scripts/investigate/report.py build cases/demo --out cases/demo/case.md
```

(The shorthand `report.py cases/demo --out cases/demo/case.md` is also accepted.) Pass `--assert-number <val>` (repeatable) to verify specific computed numbers appear in the generated report.

Report guarantees:
- 11 structured sections linking evidence and theory updates back to saved run IDs.
- Strips GPS coordinates and serial-number key-value pairs before output.

### `script`
Generates a timed two-column narration/visual script targeting ~150 words per minute (±10%) for `60`, `90`, or `180` seconds.

```bash
python3 claim-detective/scripts/investigate/report.py script cases/demo --seconds 90 --out cases/demo/script.md
```
