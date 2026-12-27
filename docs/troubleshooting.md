# Troubleshooting & Known Limits

## Common exit-code `2` errors

| Symptom | Cause | Fix |
| --- | --- | --- |
| `bases must be below the horizon and below their tops` | Reference or target base pixel `y` is ≤ `horizon`, or `base y <= top y`. | Remember pixel `y` grows downward. Verify horizon row from parallel ground lines and ensure image is unrotated. |
| `Unstable geometry: check points and horizon` | More than 5% of Monte Carlo samples became invalid or non-finite (usually base is too close to the horizon relative to `--err` / `--horizon-err`). | Pick a clearer reference farther from the horizon, tighten click precision via zoomed crop, or return `CANT_TELL`. |
| `Cannot open image ...` | Missing path or unreadable image file in `measure.py grid`. | Check file path and permissions; quote filenames containing spaces. |
| Negative coordinate parsed as flag (e.g., `--ref-top -20,100`) | `argparse` treats values starting with `-` as options. | Use `--flag=value` syntax, e.g., `--ref-top=-20,100`. |
| Filename starting with `-` | CLI treats `-photo.jpg` as a flag. | Pass `-- -photo.jpg` (supported by `forensics.py`) or use an explicit path like `./-photo.jpg` or an absolute path. |
| `reveal` fails with lock/hash error | `blind.py reveal` run before `lock`, or `sealed.json` / `lock.json` was modified after sealing. | Seal → lock → measure → reveal in order. Never edit `sealed.json`; make post-reveal changes as new `post_reveal` runs. |
| Unstabilized camera shift error in `video.py` | Background motion exceeded threshold. | Re-run `video.py track` with `--stabilize`, or pick a steadier clip segment. |
| Bare number rejected by `physics.py` | Inputs must include uncertainty and unit. | Pass `"value+-uncertainty unit"`, e.g., `"20+-0.5 m/s"`. |

## Tool & environment caveats

- **Pillow deprecation warning:** `test_blind_agent.py` emits 2 Pillow 14 deprecation warnings for `Image.getdata()`. Tests pass on Pillow 12–13; migrating to `get_flattened_data()` will silence it before Pillow 14 (2027-10-15).
- **`ffmpeg`/`exiftool` skipped locally:** Tests marked `ffmpeg` or `exiftool` skip cleanly when those binaries aren't installed locally, and fail loudly when `CI=true`.
- **Network disabled in tests:** `pytest` runs with `--disable-socket`. Any test that opens a network socket fails automatically.
- **No EXIF auto-rotation:** `measure.py grid`, `rectify.py`, and `card.py` intentionally operate on unrotated raw pixel coordinates so grid clicks match drawn overlays and homography warps.
- **AI packages are optional:** `detect.py` requires `claim-detective/requirements-ai.txt` and downloaded Apache-2.0 weights locked in `models.lock`. Core tools do not depend on them.

## What is still unverified in this repository

- No real, consented, tape-measured photo case has been added to a private benchmark yet (existing baseline metrics are synthetic pinhole cases only).
- Optional AI model weights and `-m slow` tests have not been executed in the default environment.
- Live GitHub Actions PR runs (green PR + intentionally broken-formula red PR), `models.yml`, `release.yml`, and `bench-private.yml` have not yet been executed on GitHub runners.
- Local verification ran on Python `3.12.16`; Python `3.10` and `3.13` support in `ci.yml` is backed by PyPI `requires_python` and wheel metadata until CI executes on those runners.
- The combined visual layout of all Pack 8 `card.py` badges (`POST-REVEAL`, `BLIND`/`NOT BLIND`, `ROBUST`/`FRAGILE`, two-line `As seen` / `Barefoot estimate`) has been verified by unit tests rather than manual visual review on a single combined card PNG.
