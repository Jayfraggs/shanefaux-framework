# 12b Camera solver: height without a level camera
## Task
Add `measure.py tilted` using horizon line l and vertical vanishing point v (homogeneous).
For base b and top t: s(b,t) = -|b x t| / ((l . b) * |v x t|)
Height = H_ref * s(b,t) / s(b_ref,t_ref). Take care that signs cancel; reject a negative result.
## Requirements
Both bases on the same flat ground; both objects upright. State both.
## Uncertainty
Monte Carlo resamples line endpoints, object points and reference size, refitting the camera each run. Over 5% failed fits: refuse.
## Tests
3D synthetic scenes with tilted, rolled cameras: noise-free error < 0.1%. Level camera agrees with `depth`. Vertical lines parallel in the image (v at infinity) works.
