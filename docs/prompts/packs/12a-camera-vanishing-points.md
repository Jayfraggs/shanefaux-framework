# 12a Camera solver: vanishing points
## Task
`scripts/camera.py solve --x-lines ... --y-lines ... [--vertical-lines ...] --image p.jpg --json`
Each line is two clicked points; need 2+ per direction, prefer 3+ long ones. x and y are perpendicular horizontal directions (floor tiles, walls).
## Method
- Normalise coordinates; fit each vanishing point by SVD least squares on homogeneous lines. Allow points at infinity.
- Assume square pixels, no skew, principal point at image centre. Then f^2 = -(v1-c).(v2-c).
- Rotation from r1 = K^-1 v1, r2 = K^-1 v2 (normalised), r3 = r1 x r2; orthonormalise. Report pitch, roll, field of view, horizon line.
## Refuse
f^2 <= 0; nearly parallel pair giving unstable f; lines shorter than 5% of the image diagonal; residuals above threshold.
## Warn
Cropped image (centre assumption breaks), wide-angle distortion, directions maybe not perpendicular.
## Tests
Synthetic cameras with pitch -25 to 25 and roll -10 to 10 degrees: noise-free f within 0.1%. With 2 px noise report the error spread. Every refusal tested.
