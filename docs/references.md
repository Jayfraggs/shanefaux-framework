# Reference Data

Structured constants, tolerances, and templates live under [`claim-detective/references/`](../claim-detective/references/) so scripts and agents share a single source of truth.

| File | Format | Used by | Contents |
| --- | --- | --- | --- |
| [`objects.md`](../claim-detective/references/objects.md) | Markdown | Agents / human analysts | Typical dimensions and uncertainty tolerances for everyday reference objects (doorways, cars, sports equipment, etc.). |
| [`limits.json`](../claim-detective/references/limits.json) | JSON | [`physics.py check`](features/physics.md) | Physical constants, material/fluid densities, and documented sanity limits with sources. |
| [`physics-examples.md`](../claim-detective/references/physics-examples.md) | Markdown | Humans / agents | Worked command examples for `projectile`, `collision`, `buoyancy`, `units`, and `check`. |
| [`corrections.json`](../claim-detective/references/corrections.json) | JSON | [`investigate/checklist.py`](features/error-budget.md) | Footwear, hair, headwear, posture/slouch, and camera offset ranges with `op` (`add`/`sub`/etc.) and provenance tags. |
| [`theories.json`](../claim-detective/references/theories.json) | JSON | [`investigate/theories.py`](features/theories-and-tests.md) | Default rival-explanation templates covering physical, perspective, camera, and editing causes (**never** intent theories). |
| [`clue_map.json`](../claim-detective/references/clue_map.json) | JSON | [`investigate/clues.py apply`](features/physics-clues.md) | Mapping rules translating optical/motion clue outcomes into theory-board evidence updates. |

## Updating reference files

- Always include sources or explicit `"assumption"` tags on numeric entries.
- Prefer widening a tolerance range over picking a falsely narrow constant.
- Run `pytest` after editing any JSON file so schema, physics, checklist, theory, and clue-map tests verify compatibility.
