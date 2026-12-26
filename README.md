<p align="center">
  <img src="assets/banner.jpg" alt="shanefaux-framework — Claim Detective: Measurement, Geometry, Physics" width="100%" />
</p>

<p align="center">
  <strong>Verify viral photo and video claims with measurement, geometry, physics, and receipts — zero guesswork, zero mental math.</strong>
</p>

<p align="center">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-00e5ff?style=for-the-badge&logo=python&logoColor=111318&labelColor=111318" />
  <img alt="Tests 42 passed" src="https://img.shields.io/badge/tests-42%20passed-16a34a?style=for-the-badge&logo=pytest&logoColor=white&labelColor=111318" />
  <img alt="No network / No LLM in scripts" src="https://img.shields.io/badge/runtime-offline%20%26%20deterministic-ffd600?style=for-the-badge&labelColor=111318" />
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
- **Offline & deterministic:** no network calls, no LLM calls inside scripts, all arithmetic in Python.
- **Shared JSON schema (`schema: 1`):** `estimate`, `low`, `high`, `unit`, `method`, `claim`, `verdict`, `assumptions[]`, `warnings[]`.
- **Fail loud, never guess:** exit code `0` on success, `2` on bad input or unstable geometry, `1` on benchmark regression.
- **Honest verdicts:** `FALSE` if the claim falls outside `[low, high]`; `TRUE` only if inside **and** `(high - low) <= 0.1 * estimate`; otherwise `CANT_TELL`.

---

## 🧭 The Pipeline

```mermaid
flowchart LR
    A["1. Claim<br/>Testable number + units"] --> B["2. Evidence<br/>forensics.py / video.py info"]
    B --> C["3. Reference<br/>objects.md / sharp frame"]
    C --> D["4. Measure<br/>grid / track + overlay"]
    D --> E["5. Calculate<br/>measure.py / rectify.py / motion"]
    E --> F["6. Skeptic<br/>bench.py / 2nd ref"]
    F --> G["7. Verdict<br/>card.py → PNG receipt"]
```

---

## 🧰 Toolkit

All tools live in [`claim-detective/scripts/`](claim-detective/scripts/). Every subcommand supports `--json` and uses standard `argparse`.

| Script | Purpose | Dependencies |
| --- | --- | --- |
| [`forensics.py`](claim-detective/scripts/forensics.py) | Reports recorded camera, history, and missing metadata (redacts GPS & serial numbers by default). | ExifTool |
| [`measure.py`](claim-detective/scripts/measure.py) | Draws coordinate grids (`grid`) and computes `plane`, `depth` (single-view height), and `fall` estimates with Monte Carlo uncertainty. | Stdlib (`Pillow` for `grid`) |
| [`rectify.py`](claim-detective/scripts/rectify.py) | Homography perspective correction for lengths ON a flat plane photographed at an angle, with 4,000-run Monte Carlo uncertainty & `--preview`. | `opencv-python`, `numpy`, `Pillow` |
| [`video.py`](claim-detective/scripts/video.py) | `info`, `sharp` (Laplacian ranking), `extract` (exact sequential decode), `track` (Lucas-Kanade forward-backward + camera-shake/stabilize + overlay), and `motion` (quadratic fit on real timestamps). | `ffmpeg`/`ffprobe`, `opencv-python`, `numpy` |
| [`card.py`](claim-detective/scripts/card.py) | Renders a metadata-stripped, shareable PNG evidence card with letterboxed photo, crosshairs, dashed horizon / homography quad, verdict stamp, range, assumptions, and warnings. | `Pillow` |
| [`bench.py`](claim-detective/scripts/bench.py) | Runs measurement cases (`plane`, `depth`, `fall`, `homography`), tracks error/coverage/verdict accuracy/false-confident count, and compares runs (exits `1` on regression). | Stdlib |
| [`make_synthetic.py`](claim-detective/scripts/make_synthetic.py) | Generates seeded pinhole-projection synthetic benchmark cases, including `cant-tell` and ±40 px `bad-horizon` adversarial cases. | Stdlib |

Reference sizes and tolerances live in [`claim-detective/references/objects.md`](claim-detective/references/objects.md). Full agent workflow instructions live in [`claim-detective/SKILL.md`](claim-detective/SKILL.md).

---

## ⚡ Quick Start

### 1. Install dependencies

```bash
python3 -m pip install pytest pillow numpy opencv-python-headless
# Debian / Ubuntu system tools (for video.py and forensics.py)
sudo apt-get install -y ffmpeg libimage-exiftool-perl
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

### 5. Run tests & benchmarks

```bash
cd claim-detective
python3 -m pytest -v tests/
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

Test suite: **`42 passed`** across `test_bench.py`, `test_card.py`, `test_video.py`, `test_rectify.py`, and `test_forensics.py`.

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
- **Metadata is recorded, never proven.** Missing metadata is normal after screenshots, messaging, and social apps. Software tags show a file passed through software — never a fake/real score. GPS and serial numbers are redacted by default.
- **Video honesty.** Fit motion on real per-frame timestamps (`ffprobe`), assume `"real-time footage"`, refuse unstabilized clips with `> 3 px` camera shift, and name all five causes (`playback speed, scale, drag, perspective, or editing`) when a free-fall fit diverges from `9.81 m/s²`.
- **Planar honesty.** `rectify.py` only measures points **ON** the calibrated plane and refuses non-convex, wrongly ordered, collinear, tiny (`< 1%`), or degenerate (`> 5%`) quads.

---

## 🗂️ Repository Layout

```text
shanefaux-framework/
├── assets/
│   ├── banner.jpg                # Hero banner
│   └── sample-card.png           # Rendered example card from card.py
├── claim-detective/
│   ├── SKILL.md                  # Agent workflow & command reference
│   ├── references/
│   │   └── objects.md            # Typical reference sizes & tolerances
│   ├── scripts/
│   │   ├── bench.py              # Benchmark runner & regression comparator
│   │   ├── card.py               # Evidence card PNG generator
│   │   ├── forensics.py          # ExifTool metadata reporter
│   │   ├── make_synthetic.py     # Synthetic pinhole benchmark generator
│   │   ├── measure.py            # grid, plane, depth, fall
│   │   ├── rectify.py            # Homography planar perspective correction
│   │   └── video.py              # info, sharp, extract, track, motion
│   ├── bench/
│   │   ├── README.md             # How to add a real photo case
│   │   ├── cases/                # 48 synthetic benchmark cases
│   │   └── results/              # Saved timestamped benchmark results
│   └── tests/                    # 42 pytest unit & integration tests
├── docs/prompts/packs/           # Original implementation packs (00–05)
└── LICENSE                       # MIT License
```

---

## 📄 License

[MIT](LICENSE) — © 2026 Folajimi Joshua Olabode.
