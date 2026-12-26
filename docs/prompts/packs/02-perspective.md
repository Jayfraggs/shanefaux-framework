# Pack 2: perspective correction
## Goal
Measure lengths on a flat surface photographed at an angle.

## `scripts/rectify.py`
`rectify.py --image p.jpg --corners "x,y x,y x,y x,y" --width W --height H --unit in --measure "x,y x,y" [--err 3] [--tol 0.02] [--claim N] [--preview flat.png] [--json]`
- Corners are top-left, top-right, bottom-right, bottom-left of a real rectangle of known width and height.
- Use `cv2.getPerspectiveTransform` to map image points to real units; measure the distance between mapped points.
- Uncertainty: Monte Carlo (4000 runs) over all 6 clicks and both dimensions. Return the shared contract with `method:"homography"`.
- `--preview` writes the flattened view with the measured line.

## Refuse when
Corners are wrongly ordered, non-convex or nearly collinear; the quad covers under 1% of the image; over 5% of simulations are degenerate.

## Warn when
A measured point is far outside the rectangle (error grows with extrapolation); the image looks wide-angle (user says so or EXIF focal length is short), since lens distortion bends straight lines.

## Hard rule
Valid only for points ON that plane. A person standing in front of a wall is not on the wall plane. Print this in `assumptions` every time.

## Acceptance
- Synthetic: project a 36x80 rectangle and two points on it with a rotated pinhole camera (yaw 0, 30, 55 degrees). Noise-free error < 0.1%; with 3 px noise the truth is inside the range in >= 90% of 100 seeds.
- Tests for each refusal.
- Card (pack 4) draws the quad; bench (pack 5) accepts method `homography`.
