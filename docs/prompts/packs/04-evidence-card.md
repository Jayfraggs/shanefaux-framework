# Pack 4: evidence card
## Goal
One shareable PNG showing what was measured, how, and the verdict. A wrong click must be visible at a glance. Needs the `--json` output from pack 5.

## Command
`scripts/card.py --image photo.jpg --result result.json --out card.png [--claim-text "He's 6'7\""] [--size 1080x1920]`

## Layout, top to bottom
1. Claim text, large, wrapped to 3 lines max.
2. Photo, aspect kept, letterboxed, never cropped or retouched.
3. Overlays: reference line (cyan), target line (yellow), horizon (dashed white, depth only). Endpoints drawn as small crosshairs that don't hide the pixel. Label each line with its length.
4. Verdict stamp: TRUE (green), FALSE (red), CAN'T TELL (amber). Always word plus colour.
5. Estimate and range, e.g. "75.8 in (73.9 to 77.8)".
6. "Assumes:" up to 3 lines, then warnings.

## Implementation
- Pillow only. Scale the points with the same transform as the photo; put that transform in one function and test it.
- Apply no EXIF rotation unless `measure.py grid` does the same; coordinates must match the grid file.
- Find a system TrueType font, fall back to Pillow default, never crash.
- Long text shrinks, then truncates with an ellipsis; the verdict and range never truncate.
- Numbers come only from the result JSON. The script computes nothing new about the claim.
- Strip all metadata from the output (it may contain GPS).

## Acceptance
- Tests: portrait, landscape and 200x200 inputs; point mapping within 1 px; missing horizon; 300-character claim; output has no EXIF.
- View one rendered card yourself and fix overlaps.
- Add to SKILL.md step 7: always produce a card, and show it before stating the verdict.
