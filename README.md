<p align="center">
  <img src="assets/banner.jpg" alt="shanefaux-framework — Claim Detective: Measurement, Geometry, Physics" width="100%" />
</p>

<p align="center">
  <strong>Verify viral photo and video claims with measurement, geometry, physics, and receipts — zero guesswork, zero mental math.</strong>
</p>

<p align="center">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-00e5ff?style=for-the-badge&logo=python&logoColor=111318&labelColor=111318" />
  <img alt="Tests 54 passed" src="https://img.shields.io/badge/tests-54%20passed-16a34a?style=for-the-badge&logo=pytest&logoColor=white&labelColor=111318" />
  <img alt="Offline & deterministic runtime" src="https://img.shields.io/badge/runtime-offline%20%26%20deterministic-ffd600?style=for-the-badge&labelColor=111318" />
  <img alt="License MIT" src="https://img.shields.io/badge/license-MIT-94a3b8?style=for-the-badge&labelColor=111318" />
</p>

<p align="center">
  <a href="#-the-pipeline">Pipeline</a> ·
  <a href="#-toolkit">Toolkit</a> ·
  <a href="#-quick-start">Quick Start</a> ·
  <a href="#-evidence-card">Evidence Card</a> ·
  <a href="#-benchmark-results">Benchmarks</a> ·
  <a href="#-honesty--privacy-rules">Rules &amp; Limits</a>
</p>

---

## 🔍 What is this?

**`shanefaux-framework`** houses **Claim Detective** (`claim-detective/`), a modular toolkit and agent skill for turning *"is he really 6'7"?"*, *"how fast was that?"*, or *"is this drop real?"* into reproducible numbers with modeled uncertainty ranges and shareable evidence cards.

Every script follows the same contract:
- **Offline & deterministic:** no LLM calls inside scripts, all arithmetic in Python, and no network access except [`setup_models.py`](claim-detective/scripts/setup_models.py) (opt-in model downloads).
- **Shared JSON schema (`schema: 1`):** `estimate`, `low`, `high`, `unit`, `method`, `claim`, `verdict`, `assumptions[]`, `warnings[]`.
- **Fail loud, never guess:** exit code `0` on success, `2` on bad input or unstable geometry, `1` on benchmark regression.
- **Honest verdicts:** `FALSE` if the claim falls outside `[low, high]`; `TRUE` only if inside **and** `(high - low) <= 0.1 * estimate`; otherwise `CANT_TELL` (also forced whenever any point source is still `"auto"`).

---

## 🧭 The Pipeline

```mermaid
flowchart LR
    A["1. Claim<br/>Testable number + units"] --> B["2. Evidence<br/>forensics.py / video.py info"]
    B --> C["3. Reference<br/>objects.md / sharp frame"]
    C --> D["4. Measure<br/>grid / track / detect.py*"]
    D --> E["5. Calculate<br/>measure / rectify / physics / motion"]
    E --> F["6. Skeptic<br/>bench.py / 2nd ref"]
    F --> G["7. Verdict<br/>card.py → PNG receipt"]
```

---

## 🧰 Toolkit

All tools live in [`claim-detective/scripts/`](claim-detective/scripts/). Every subcommand supports `--json` and uses standard `argparse`.

| Script | Purpose | Dependencies |
| --- | --- | --- |
| [`forensics.py`](claim-detective/scripts/forensics.py) | Reports recorded camera, history, and missing metadata (redacts GPS & serial numbers by default). | ExifTool |
| [`measure.py`](claim-detective/scripts/measure.py) | Draws coordinate grids (`grid`) and computes `plane`, `depth` (single-view height), and `fall` estimates with Monte Carlo uncertainty and confirmation gate. | Stdlib (`Pillow` for `grid`) |
| [`rectify.py`](claim-detective/scripts/rectify.py) | Homography perspective correction for lengths ON a flat plane photographed at an angle, with 4,000-run Monte Carlo uncertainty, confirmation gate & `--preview`. | `opencv-python`, `numpy`, `Pillow` |
| [`video.py`](claim-detective/scripts/video.py) | `info`, `sharp` (Laplacian ranking), `extract` (exact sequential decode), `track` (Lucas-Kanade forward-backward + camera-shake/stabilize + overlay), and `motion` (quadratic fit on real timestamps). | `ffmpeg`/`ffprobe`, `opencv-python`, `numpy` |
| [`physics.py`](claim-detective/scripts/physics.py) | `projectile` (closed form + adaptive RK4 drag + inverse bisection + `--track`), `collision` (1D/2D solve/audit + average force), `buoyancy` (float/sink + gas lift), safe `units` (Pint, no `eval`), and `check` against `references/limits.json`. | `numpy`, `pint` |
| [`detect.py`](claim-detective/scripts/detect.py) | Optional offline AI helper (assist, never decide): `segment` (SAM 2.1 small point proposals), `depth` (DA3Metric-Large / DA V2 Small distance warning), and `confirm` (human confirmation + zoomed crops). | `requirements-ai.txt` (optional) |
| [`setup_models.py`](claim-detective/scripts/setup_models.py) | Sole network-capable script: downloads pinned Apache-2.0 weights after confirmation and records SHA-256 checksums in `models.lock`. | `huggingface-hub` (optional) |
| [`card.py`](claim-detective/scripts/card.py) | Renders a metadata-stripped, shareable PNG evidence card with letterboxed photo, crosshairs, dashed horizon / homography quad, verdict stamp, range, assumptions, and warnings. | `Pillow` |
| [`bench.py`](claim-detective/scripts/bench.py) | Runs measurement cases (`plane`, `depth`, `fall`, `homography`, `projectile`, `collision`, `buoyancy`), tracks error/coverage/verdict accuracy/false-confident count, and compares runs (exits `1` on regression). | Stdlib |
| [`make_synthetic.py`](claim-detective/scripts/make_synthetic.py) | Generates seeded pinhole-projection synthetic benchmark cases, including `cant-tell` and ±40 px `bad-horizon` adversarial cases. | Stdlib |

References: [`objects.md`](claim-detective/references/objects.md), [`limits.json`](claim-detective/references/limits.json), and [`physics-examples.md`](claim-detective/references/physics-examples.md). Full agent workflow instructions live in [`claim-detective/SKILL.md`](claim-detective/SKILL.md).

---

## ⚡ Quick Start

### 1. Install dependencies

```bash
python3 -m pip install pytest pillow numpy opencv-python-headless pint
# Debian / Ubuntu system tools (for video.py and forensics.py)
sudo apt-get install -y ffmpeg libimage-exiftool-perl

# Optional AI packages for detect.py (core tools do NOT need these)
python3 -m pip install -r claim-detective/requirements-ai.txt
python3 claim-detective/scripts/setup_models.py --dry-run
```

### 2. Run a measurement + render an evidence card

```bash
cd claim-detective

# Inspect recorded metadata first (GPS & serials stay redacted)
python3 scripts/forensics.py photo.jpg --json

# Overlay a pixel grid so coordinates can be read accurately
python3 scripts/measure.py grid photo.jpg grid.png

# Single-view depth height estimate (JSON contract)
python3 scripts/measure.py depth \
  --ref 80 --ref-top 200,120 --ref-base 200,680 \
  --top 670,176 --base 670,680 \
  --horizon 360 --claim 79 --unit in --json > result.json

# Render a shareable, metadata-stripped evidence card
python3 scripts/card.py \
  --image photo.jpg \
  --result result.json \
  --out card.png \
  --claim-text "Is he really 6'7\" standing next to this 80-inch doorway?"
```

### 3. Perspective correction on an angled flat plane

```bash
python3 scripts/rectify.py \
  --image tilted.jpg \
  --corners "x1,y1 x2,y2 x3,y3 x4,y4" \
  --width 36 --height 80 --unit in \
  --measure "ax,ay bx,by" \
  --preview flat.png --json > result.json
```

### 4. Video timing & optical-flow motion

```bash
python3 scripts/video.py info clip.mp4 --json
python3 scripts/video.py sharp clip.mp4 --start 0 --end 2 --top 5 --out frames/
python3 scripts/video.py track clip.mp4 --start-frame 0 --end-frame 24 --point 320,50 --out track.csv
# Visually verify track_overlay.png before trusting the fit!
python3 scripts/video.py motion track.csv --scale-ref-px 100 --scale-ref-len 1.0 --fit fall --json > result.json
```

### 5. Physics checks (units required on every input)

```bash
python3 scripts/physics.py projectile --speed "20+-0.5 m/s" --angle "45+-1 deg" --height "0+-0 m" --solve range --json
python3 scripts/physics.py collision --m1 "2+-0 kg" --u1 "3+-0 m/s" --m2 "1+-0 kg" --u2 "0+-0 m/s" --v1 "1+-0 m/s" --v2 "5+-0 m/s" --json
python3 scripts/physics.py buoyancy --mass "6+-0 kg" --volume "0.01+-0 m^3" --fluid water --json
python3 scripts/physics.py units "100 km/h" --to "m/s" --json
python3 scripts/physics.py check --quantity g --value "15+-0.5 m/s^2" --json
```

### 6. Optional auto-detection (assist, never decide)

```bash
python3 scripts/detect.py segment --image photo.jpg --point 400,300 --out prop.json --preview prop.png
python3 scripts/detect.py depth --image photo.jpg --points "200,400 600,400" --focal-px 1000 --out depth.json --preview depth.png
# Human review only (agents must not run confirm on the user's behalf):
python3 scripts/detect.py confirm prop.json --set base=400,680 --out confirmed.json
```

### 7. Run tests & benchmarks

```bash
cd claim-detective
python3 -m pytest -v -m "not slow" tests/
python3 scripts/bench.py run
python3 scripts/bench.py compare bench/results/OLD.json bench/results/NEW.json
```

---

## 🖼️ Evidence Card

<p align="center">
  <img src="assets/sample-card.png" alt="Sample evidence card generated by card.py" width="360" />
</p>

Generated directly by `scripts/card.py` from `scripts/measure.py depth --json` output:
- Aspect-preserved, letterboxed, uncropped photo (no EXIF rotation applied so pixels match `measure.py grid`).
- Cyan reference line, yellow target line, dashed white horizon (`depth`) or cyan 4-corner quad (`homography`), with gapped crosshairs so the clicked pixel stays visible.
- Color + text verdict stamp (`TRUE`, `FALSE`, `CAN'T TELL`, or `ESTIMATE`), estimate + 95% range (never truncated), `Assumes:` block, and warnings.
- Fresh RGB PNG output with all metadata stripped.

---

## 📊 Benchmark Results

Current synthetic baseline ([`bench/results/20261226T170413_192652Z.json`](claim-detective/bench/results/20261226T170413_192652Z.json), 48 pinhole-projection cases from `make_synthetic.py --seed 1 --n 40`):

| Subset | n | Median Abs % Error | Worst Abs % Error | 95% Coverage | Verdict Accuracy | False-Confident |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Nominal (`level` / `noisy`, 3 px)** | 40 | **0.81%** | 7.19% | **100.0%** | **100.0%** | **0** |
| **`cant-tell` (wide uncertainty)** | 8 | 2.48% | 7.19% | 100.0% | 100.0% | 0 |
| **Adversarial (`bad-horizon`, ±40 px)** | 8 | 10.66% | 25.75% | 0.0% | 0.0% | 8 |

> The `bad-horizon` adversarial slice intentionally shifts the horizon by ±40 px to show why an unverified horizon creates biased, false-confident verdicts.

Test suite: **`54 passed, 1 deselected`** (`-m "not slow"`) across `test_bench.py`, `test_card.py`, `test_detect.py`, `test_forensics.py`, `test_physics.py`, `test_rectify.py`, and `test_video.py`.

---

## 📦 Shared Result Contract

```json
{
  "schema": 1,
  "method": "plane",
  "estimate": 75.8,
  "low": 73.9,
  "high": 77.8,
  "unit": "in",
  "claim": 79,
  "verdict": "FALSE",
  "assumptions": ["same distance", "reference size within tolerance"],
  "warnings": [],
  "points": {
    "ref_top": [100, 50],
    "ref_base": [100, 850],
    "top": [400, 90],
    "base": [400, 848]
  }
}
```

---

## 🛡️ Honesty & Privacy Rules

- **Public claims and consenting people only.** Never identify or locate private people, and never analyze bodies of minors.
- **No false precision.** Always show the range alongside the estimate; wide ranges (`> 10%` of estimate) force `CANT_TELL` when the claim lies inside them.
- **Confirmation gate.** Any auto-proposed point (`"source": "auto"`) forces `verdict` to `CANT_TELL` with warning `"unconfirmed points"` across `plane`, `depth`, `fall`, and `homography`. Agents must never run `detect.py confirm` on the user's behalf.
- **Metadata is recorded, never proven.** Missing metadata is normal after screenshots, messaging, and social apps. Software tags show a file passed through software — never a fake/real score. GPS and serial numbers are redacted by default.
- **Video honesty.** Fit motion on real per-frame timestamps (`ffprobe`), assume `"real-time footage"`, refuse unstabilized clips with `> 3 px` camera shift, and name all five causes (`playback speed, scale, drag, perspective, or editing`) when a free-fall fit diverges from `9.81 m/s²`.
- **Planar honesty.** `rectify.py` only measures points **ON** the calibrated plane and refuses non-convex, wrongly ordered, collinear, tiny (`< 1%`), or degenerate (`> 5%`) quads.
- **Physics honesty.** Every numeric input requires `value+-uncertainty unit` (never bare numbers, no `eval`). A violated model means `"inconsistent with these assumptions"`, not automatically `"fake"`; exceeding a record is `"extraordinary"`, not impossible.

---

## 🗂️ Repository Layout

```text
shanefaux-framework/
├── assets/
│   ├── banner.jpg                # Hero banner
│   └── sample-card.png           # Rendered example card from card.py
├── claim-detective/
│   ├── SKILL.md                  # Agent workflow & command reference
│   ├── pytest.ini                # Registers optional -m slow marker
│   ├── requirements-ai.txt       # Optional AI dependencies (separate from core)
│   ├── references/
│   │   ├── limits.json           # Constants & densities with sources
│   │   ├── objects.md            # Typical reference sizes & tolerances
│   │   └── physics-examples.md   # Worked physics subcommand examples
│   ├── scripts/
│   │   ├── bench.py              # Benchmark runner & regression comparator
│   │   ├── card.py               # Evidence card PNG generator
│   │   ├── detect.py             # Optional offline SAM 2.1 / depth helper
│   │   ├── forensics.py          # ExifTool metadata reporter
│   │   ├── make_synthetic.py     # Synthetic pinhole benchmark generator
│   │   ├── measure.py            # grid, plane, depth, fall
│   │   ├── physics.py            # projectile, collision, buoyancy, units, check
│   │   ├── rectify.py            # Homography planar perspective correction
│   │   ├── setup_models.py       # Pinned Apache-2.0 model downloader + models.lock
│   │   └── video.py              # info, sharp, extract, track, motion
│   ├── bench/
│   │   ├── README.md             # How to add a real photo case
│   │   ├── cases/                # 53 synthetic cases (48 depth + 5 physics)
│   │   └── results/              # Saved timestamped benchmark results
│   └── tests/                    # 54 pytest tests (+1 optional slow test)
├── docs/prompts/packs/           # Original implementation packs (00–07)
└── LICENSE                       # MIT License
```

---

## 📄 License

[MIT](LICENSE) — © 2026 Folajimi Joshua Olabode.
