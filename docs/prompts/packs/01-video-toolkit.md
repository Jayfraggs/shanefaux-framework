# Pack 1: video toolkit
## Goal
Turn a clip into trustworthy frames, timing and motion. Needs ffmpeg/ffprobe, opencv-python, numpy.

## `scripts/video.py`
- `info clip.mp4`: resolution, duration, rotation, avg and nominal frame rate, per-frame timestamps summary, variable-frame-rate flag, duplicate-frame count.
- `sharp clip.mp4 --start S --end E --top 5 --out frames/`: rank by variance of Laplacian; name files with frame index and timestamp.
- `extract clip.mp4 --frame N`: exact frame by decoding, not by approximate seek.
- `track clip.mp4 --start-frame N --end-frame M --point x,y --out track.csv`: Lucas-Kanade optical flow with forward-backward check; stop and report the frame where tracking is lost. Write an overlay video or contact sheet so I can verify it.
- `motion track.csv --scale-ref-px P --scale-ref-len L [--fit fall]`: speed and acceleration from a quadratic fit on real timestamps, with uncertainty from the fit residuals, click error and scale tolerance. Never differentiate raw positions twice.

## Honesty rules
- Use timestamps, not frame_index/fps.
- Slow motion and speed-ups often can't be detected from the file. Always list "real-time footage" as an assumption. For a free-fall fit, report fitted acceleration next to 9.81 m/s^2; a large gap means playback speed, scale, drag, perspective or editing, so name all five and don't pick one.
- Flag camera movement by tracking static background points; if they move more than 3 px, warn and refuse speed unless `--stabilize` succeeds.
- Scale is valid only for motion in the reference's plane. State it.

## Acceptance
- Generate synthetic clips in tests: dot falling at 9.81 m/s^2 with known scale (recover within 3%), constant horizontal speed (within 2%), shaking camera (must warn), object leaving frame (must report lost).
- Existing `fall` command unchanged.
- Add a "video claim" branch to SKILL.md: info, sharp, track, verify overlay, motion, card.
