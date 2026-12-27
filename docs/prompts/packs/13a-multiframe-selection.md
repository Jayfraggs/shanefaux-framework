# 13a Multi-frame: choosing and tracking
## Task
`scripts/multiframe.py select clip.mp4 --every 0.2 --out frames/`: reject blurred, duplicate, cut-off and occluded frames, saying why.
Track head, base and reference points (pack 1 optical flow) with forward-backward check. Produce a contact sheet with points drawn; I confirm, correct or drop frames. Unconfirmed points can't give TRUE or FALSE.
Keep pose labels per frame: standing, mid-stride, bent, turning, unknown. My labels override guesses.
## Tests
Synthetic clip: blur, duplicate, exit and occlusion are each rejected; lost tracking is reported.
