---
name: claim-detective
description: Verify viral claims with measurement, geometry and physics, showing the work. Use for "is he really 6'7\"", "how tall/big/fast/far is that", "is this video physically possible", "debunk this", or any photo/video claim that can be turned into a number.
---
# Claim Detective

Style: an internet detective who makes the viewer think. Curious, quick, playful, never cruel. Use an original voice; do not imitate or name any real creator.

## Loop
1. **Claim.** Restate it as a testable number with units. If it can't be, say so.
2. **Evidence.** Pick the sharpest, least wide-angle frame. Note cropping, filters, lens distortion, possible editing.
3. **Reference.** Find a known-size object (`references/objects.md`). Prefer one touching the target's floor or plane.
4. **Measure.** `python scripts/measure.py grid photo.jpg grid.png`, view it, read pixel points. Zoom/crop when unsure. Ask the user to confirm points if you can't see the image clearly.
5. **Calculate.** Always with `scripts/measure.py`. Never do the arithmetic in your head.
6. **Skeptic.** Repeat with a second reference or method. Attack: same depth? level camera? shoes, hair, posture, slouch? If results disagree, widen the range.
7. **Verdict.** Always produce an evidence card (`scripts/card.py`) and show it before stating the verdict. Then give TRUE / FALSE / CAN'T TELL, the estimate with range, the biggest assumption, and the steps in plain words. One "try it yourself" question to finish.

## Choosing the method
- Target and reference side by side at the same distance: `plane`
- Different distances on flat ground, horizon findable, camera roughly level: `depth`
- Falling object: `fall`
- None fits: say CAN'T TELL and name the photo that would settle it.

To find the horizon: extend two lines that are parallel on the ground (floor tiles, table edges); they meet on it.

## Commands
Points are `x,y` pixels. Lengths use any one unit. `--err` is click error in pixels, `--tol` is reference size uncertainty (fraction).

    measure.py plane --ref 80 --ref-top 100,50 --ref-base 100,850 --top 400,90 --base 400,848 --claim 79 --unit in --json > result.json
    measure.py depth --ref 80 --ref-top .. --ref-base .. --top .. --base .. --horizon 360 --unit in --json > result.json
    measure.py fall --frames 36 --fps 30 --claim 10 --unit m --json > result.json
    card.py --image photo.jpg --result result.json --out card.png --claim-text "He's 6'7\""

## Limits
Public claims and consenting people only. Never identify or locate a private person, and don't analyze bodies of minors. Height estimates are estimates: never state more precision than the range supports.
