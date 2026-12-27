# Video Toolkit (`video.py`)

Source: [`claim-detective/scripts/video.py`](../../claim-detective/scripts/video.py) · Tests: [`tests/test_video.py`](../../claim-detective/tests/test_video.py).

`video.py` inspects timing and metadata, selects sharp frames, extracts exact frames sequentially, tracks moving objects with optical flow, and fits speed/acceleration on real per-frame timestamps.

## Dependencies

- `ffmpeg` and `ffprobe` on `PATH`
- `opencv-python-headless`, `numpy`

## Subcommands

### `info`
Reports resolution, duration, rotation, nominal/average FPS, frame count, real per-frame timestamp stats (`dt_min`, `dt_median`, `dt_max`, `dt_std`), variable frame rate (VFR) detection, and duplicate frame count.

```bash
python3 claim-detective/scripts/video.py info clip.mp4 --json
```

### `sharp`
Ranks frames in `[--start, --end]` by variance of Laplacian and exports the sharpest `--top` frames into `--out`.

```bash
python3 claim-detective/scripts/video.py sharp clip.mp4 --start 0 --end 2 --top 5 --out frames/ --json
```

### `extract`
Extracts one exact frame index by sequential decoding (avoids keyframe seek drift on VFR clips).

```bash
python3 claim-detective/scripts/video.py extract clip.mp4 --frame 42 --out frame42.png --json
```

### `track`
Tracks a clicked pixel point across `[--start-frame, --end-frame]` using Lucas-Kanade optical flow with forward-backward consistency check (`--fb-thresh`) and camera-shake measurement. Pass `--stabilize` to compensate moving cameras. Always inspect `--overlay` visually before trusting the track.

```bash
python3 claim-detective/scripts/video.py track clip.mp4 \
  --start-frame 0 --end-frame 24 --point 320,50 \
  --out track.csv --overlay track_overlay.png --stabilize --json
```

Output CSV columns: `frame,timestamp,x,y,fb_err,cam_dx,cam_dy`.

### `motion`
Fits speed and acceleration via quadratic least squares on **real per-frame timestamps** from `track.csv`.

```bash
python3 claim-detective/scripts/video.py motion track.csv \
  --scale-ref-px 100 --scale-ref-len 1.0 \
  --fit fall --unit m --err-px 3 --tol 0.02 --claim 9.81 --json > result.json
```

## Honesty rules

- Always assumes `"real-time footage"` in `assumptions[]` (playback speed often cannot be proven from metadata).
- Refuses unstabilized clips with camera shift `> 3 px` unless stabilized.
- When `--fit fall` diverges from `9.81 m/s²`, warnings explicitly name all five possible causes: **playback speed, scale, drag, perspective, or editing**.
