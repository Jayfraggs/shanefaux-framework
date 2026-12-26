# Pack 6: auto-detection (assist, never decide)

## Before you start
Give the agent `00-README-context.md` first. Needs pack 5 (bench, `--json`, `verdict()`) and pack 4 (card). Read the repo; if it differs from this pack, the repo wins and you report the difference.

## Goal
The tool proposes measurement points and depth warnings. I confirm or move them. Existing measure.py does all the measuring.

## Models (checked December 2026; re-check model cards and licences before installing)
| Job | Default | Licence | Alternative |
|---|---|---|---|
| Outlines from a click or box | SAM 2.1 small | Apache-2.0 | SAM 3.1 for text prompts: custom SAM License, gated access, heavier. Opt-in only |
| Metric depth | DA3Metric-Large | Apache-2.0 | none by default |
| Light relative depth | Depth Anything V2 Small | Apache-2.0 | ordering only |
Do not use CC-BY-NC checkpoints (DA3 Large/Giant/Nested, DA V2 Base/Large/Giant).

## Setup
- `requirements-ai.txt`, separate from core. Core commands must run without it.
- `scripts/setup_models.py`: the only code allowed to use the network. Downloads pinned revisions, records SHA-256 in `models.lock`, prints sizes and licences, asks before downloading.
- Inference runs offline. Imports are lazy. CPU must work; report runtime. Missing weights: exit 2 with the setup command.

## Commands
    detect.py segment --image p.jpg --point x,y [--point x,y --neg x,y | --box x1,y1,x2,y2] --out prop.json --preview prop.png
    detect.py depth --image p.jpg --points "x,y x,y" [--focal-px F] --out depth.json --preview depth.png
    detect.py confirm prop.json [--set top=x,y] [--set base=x,y] --out confirmed.json

## Proposing points
1. Segment from the click. Return up to 3 candidate masks with scores; don't silently pick.
2. Keep the connected component containing the click.
3. top = highest mask pixel (median x of the topmost 3 rows). base = same for the lowest 3 rows.
4. Warn when: the mask touches the frame edge (object cut off); base looks occluded; top is hair, a hat or a raised arm (tell me to check); height under 50 px; candidates disagree on height by more than 3%.
5. A mask edge is not a floor contact. For depth method, ask me to confirm the base every time.

## Confirmation gate (the core safety rule)
- Each point carries `"source":"auto"|"confirmed"|"moved"`.
- If any point used is `auto`, `verdict` is forced to CANT_TELL with warning "unconfirmed points".
- `confirm` shows zoomed crops around each point in the preview. Only my input marks points confirmed; the agent must not run `confirm` on my behalf.

## Uncertainty
Set click error from the data: `err = max(3, spread of top/base across candidate masks)`. Pass it into the existing Monte Carlo.

## Depth use
- Purpose: warn that reference and target are at different distances, so `plane` is wrong. It never produces the height.
- Metric: `metres = focal_px * net_output / 300` for DA3Metric (verify against the model card). No focal length (from me or EXIF, correctly scaled for resize and crop): don't report metres.
- Take the median over a patch inside each mask, not one pixel.
- Relative outputs may be disparity and are not ratio-safe. Use them only for "nearer/farther".
- Metric distances differing by more than 10%: warn and suggest `depth` or `rectify`. A small difference does not prove same depth.

## Tests
- Fake model backend for fast tests: clean mask, two candidates, edge-touching, empty, speckled.
- Point extraction within 1 px on synthetic masks.
- Unconfirmed points can never yield TRUE or FALSE (test every method).
- Core commands work with AI packages absent.
- Optional `-m slow` tests with real weights.

## Acceptance
- Bench 20 consented photos of objects with tape-measured truth, manual vs auto-proposed-then-confirmed. Report error, how often I had to move a point, and runtime.
- Auto stays opt-in unless confirmed auto is no worse than manual on median error and false-confident count.

## Privacy
Segment what I click. No face recognition, identification or batch processing of people. No body analysis of minors.
