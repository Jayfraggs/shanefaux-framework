# 13b Multi-frame: combining
`multiframe.py measure frames.json --method depth|plane|tilted`
- One estimate per confirmed frame; plot estimate over time.
- Frames share the same reference, camera and footwear, so they are NOT independent. Never shrink the range by sqrt(n).
- Draw shared errors (reference size, footwear, hair) once per Monte Carlo run and apply them to all frames; draw click noise per frame.
- Headline uses upright, confirmed frames: median of per-run medians. Report frame-to-frame spread separately.
- A trend with distance or screen position suggests a camera or horizon error: warn and don't average it away.
- Under 3 usable frames: fall back to single-frame.
## Tests
Shared reference error does not shrink with 100 frames; a wrong horizon triggers the trend warning; a bending subject is excluded by label.
