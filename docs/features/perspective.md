# Perspective Correction (`rectify.py`)

Source: [`claim-detective/scripts/rectify.py`](../../claim-detective/scripts/rectify.py) · Tests: [`tests/test_rectify.py`](../../claim-detective/tests/test_rectify.py).

`rectify.py` computes lengths **ON** a flat plane photographed at an angle by fitting a projective homography from four known rectangle corners (`TL TR BR BL`) to metric/real coordinates.

## Dependencies

- `opencv-python-headless`, `numpy`, `pillow`

## Usage

```bash
python3 claim-detective/scripts/rectify.py \
  --image tilted.jpg \
  --corners "x1,y1 x2,y2 x3,y3 x4,y4" \
  --width 36 --height 80 --unit in \
  --measure "ax,ay bx,by" \
  --err 3 --tol 0.02 --claim 42 \
  --preview flat.png --json > result.json
```

## Options

| Flag | Purpose |
| --- | --- |
| `--image` | Source image path (read without EXIF rotation). |
| `--corners` | 4 corners `'x,y x,y x,y x,y'` ordered `TL TR BR BL`. |
| `--width`, `--height` | Known real dimensions of the reference rectangle. |
| `--unit` | Unit label for output. |
| `--measure` | 2 endpoints `'x,y x,y'` lying **on the same flat plane**. |
| `--err`, `--tol` | Click error (px) and fractional reference tolerance. |
| `--claim` | Optional claimed length to evaluate verdict against. |
| `--preview` | Optional path to write flattened perspective-corrected PNG with measured line. |
| `--wide-angle` | Flags possible lens distortion (adds warning). |
| `--seed`, `--runs` | Monte Carlo RNG seed and sample count (default 4,000 runs). |
| `--points-json`, `--point-sources` | Enforces confirmation gate (`"auto"` forces `CANT_TELL`). |
| `--json` | Emit shared [`schema: 1` result](../result-schema.md). |

## Refusals & honesty guarantees

- Only measures features **ON** the calibrated plane — height off the plane produces invalid projections.
- Refuses non-convex, wrongly ordered, collinear, tiny (`< 1%` image area), or degenerate (`> 5%` failed Monte Carlo samples) quads with exit code `2`.
- [`card.py`](evidence-card.md) renders the 4-corner calibration quad in cyan directly from the result JSON.
