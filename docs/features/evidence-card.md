# Evidence Card (`card.py`)

Source: [`claim-detective/scripts/card.py`](../../claim-detective/scripts/card.py) · Tests: [`tests/test_card.py`](../../claim-detective/tests/test_card.py), [`tests/test_blind.py`](../../claim-detective/tests/test_blind.py), [`tests/test_blind_agent.py`](../../claim-detective/tests/test_blind_agent.py), [`tests/test_budget.py`](../../claim-detective/tests/test_budget.py), [`tests/test_flip_points.py`](../../claim-detective/tests/test_flip_points.py).

`card.py` renders a shareable, metadata-stripped RGB PNG receipt pairing the original image with geometry overlays, verdict stamp, modeled range, assumptions, and warnings.

## Dependencies

- `pillow` only

## Usage

```bash
python3 claim-detective/scripts/card.py \
  --image photo.jpg \
  --result result.json \
  --out card.png \
  --claim-text "Is he really 6'7\" standing next to this 80-inch doorway?" \
  --json
```

Optional `--size` adjusts output canvas dimensions.

## Visual features

- **Uncropped, unrotated framing:** letterboxes while preserving aspect ratio and avoids EXIF auto-rotation so plotted coordinates match `measure.py grid` and `rectify.py`.
- **Geometry overlays:** cyan reference line, yellow target line, dashed white horizon (`depth`), or cyan 4-corner quad (`homography`), with gapped crosshairs so clicked pixels remain visible.
- **Verdict stamp:** color + text (`TRUE`, `FALSE`, `CAN'T TELL`, or `ESTIMATE`).
- **Investigator-mode badges** (shown automatically when present in `result.json`):
  - `POST-REVEAL` (plus original pre-reveal result reference)
  - `BLIND` / `NOT BLIND`
  - `ROBUST` / `FRAGILE`
- **Two-line error-budget display:** shows both `As seen: ...` and `Barefoot estimate` (or `Corrected estimate`) when `as_seen` / `corrected` budget data is included.
- **Metadata stripping:** writes a fresh RGB PNG with no EXIF/GPS/software metadata carried over from the source image.
