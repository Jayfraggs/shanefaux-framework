# Honesty, Safety & Privacy Rules

Claim Detective is built so uncertainty, missing evidence, and modeling limits cannot be hidden behind confident-sounding output. Most rules are enforced directly in code and covered by [`claim-detective/tests/safety/`](../claim-detective/tests/safety/).

## People & privacy

- **Public claims and consenting people only.** Do not use this toolkit to identify or locate private people, and never analyze bodies of minors.
- **No face recognition or identity tracking.** Optional segmentation in [`detect.py`](features/auto-detection.md) operates only on user-clicked regions.
- **Metadata redaction by default.** [`forensics.py`](features/forensics.md) omits GPS coordinates and camera/lens serial numbers unless `--show-location` is explicitly passed for your own files.
- **Report redaction.** [`report.py build`](features/case-reports-and-scripts.md) strips GPS and serial key-value pairs before writing `case.md`.
- **Public-repo hygiene.** CI ([`ci.yml`](../.github/workflows/ci.yml)) rejects media files outside `assets/` and any file over 2 MB. Benchmark summaries ([`bench.py summary`](benchmarking.md)) emit aggregate totals only — never case IDs, filenames, or image paths.

## Epistemic honesty rules

1. **No false precision.** Always report `[low, high]` alongside `estimate`. When `(high - low) > 0.1 * estimate` and the claim falls inside `[low, high]`, the verdict is forced to `CANT_TELL`.
2. **Confirmation gate for AI proposals.** Any point tagged `"source": "auto"` forces `verdict` to `CANT_TELL` with warning `"unconfirmed points"` across `plane`, `depth`, `fall`, and `homography`. Agents must never run `detect.py confirm` on a human's behalf.
3. **Metadata is recorded, never proven.** Missing EXIF tags are normal after screenshots, messaging apps, and social media uploads. Software tags mean a file passed through software — never a fake/real probability.
4. **Video honesty.** Motion fits run on real per-frame timestamps from `ffprobe`, assume `"real-time footage"`, reject unstabilized clips with camera shift above threshold, and list all five mismatch causes when free-fall diverges from `9.81 m/s²`: **playback speed, scale, drag, perspective, or editing**.
5. **Planar geometry honesty.** [`rectify.py`](features/perspective.md) measures only points **ON** the calibrated flat plane and refuses non-convex, misordered, collinear, tiny (`< 1%`), or degenerate (`> 5%`) quads.
6. **Physics honesty.** Every numeric input requires `value+-uncertainty unit` (never bare numbers, no `eval`). Failing a physics model means *"inconsistent with these assumptions"*, not automatically *"fake"*; exceeding a record is *"extraordinary"*, not impossible.

## Investigator mode safeguards

- **Blind measuring.** [`blind.py`](features/blind-measuring.md) seals the claim with a random salt in `sealed.json`, keeps only its SHA-256 hash in `case.json`, refuses `reveal` before `lock`, detects tampered seals, and preserves edits after reveal as immutable `post_reveal` runs.
- **Role separation.** [`blind_check.py`](features/blind-measuring.md) flags numbers or leading words in task prompts, masks captions on a copy, and labels runs `BLIND` or `NOT BLIND`.
- **Hidden feet rule.** [`checklist.py`](features/error-budget.md) forces `CANT_TELL` whenever feet or floor contact are not clearly visible; hidden footwear is widened rather than assumed zero.
- **No intent theories.** [`theories.json`](../claim-detective/references/theories.json) includes physical/camera/editing explanations only — never motives or claims about intent.
- **Never average conflicting witnesses.** [`witnesses.py compare`](features/witnesses.md) returns `CANT_TELL` with `status: "conflict"` and emits a 7-step conflict investigation order instead of averaging disagreeing intervals.
- **Safe experiments only.** [`experiment.py design`](features/experiments.md) refuses 10 hazard classes with safer scaled alternatives. `experiment.py add` requires 3+ trials, keeps outliers, and never rules out `real_as_claimed` on its own.
