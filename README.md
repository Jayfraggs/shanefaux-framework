<p align="center">
  <img src="assets/banner.jpg" alt="shanefaux-framework — Claim Detective: Measurement, Geometry, Physics" width="100%" />
</p>

<p align="center">
  <strong>Verify viral photo and video claims with measurement, geometry, physics, and receipts — zero guesswork, zero mental math.</strong>
</p>

<p align="center">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-00e5ff?style=for-the-badge&logo=python&logoColor=111318&labelColor=111318" />
  <img alt="Tests 235 passed" src="https://img.shields.io/badge/tests-235%20passed-16a34a?style=for-the-badge&logo=pytest&logoColor=white&labelColor=111318" />
  <img alt="Offline & deterministic runtime" src="https://img.shields.io/badge/runtime-offline%20%26%20deterministic-ffd600?style=for-the-badge&labelColor=111318" />
  <img alt="License MIT" src="https://img.shields.io/badge/license-MIT-94a3b8?style=for-the-badge&labelColor=111318" />
</p>

<p align="center">
  <a href="#-the-pipeline">Pipeline</a> ·
  <a href="#-toolkit">Toolkit</a> ·
  <a href="#-investigator-mode-packs-8--9">Investigator Mode</a> ·
  <a href="#-quick-start">Quick Start</a> ·
  <a href="#-evidence-card">Evidence Card</a> ·
  <a href="#-benchmark-results">Benchmarks</a> ·
  <a href="#-ci--releases-pack-10">CI &amp; Releases</a> ·
  <a href="#-honesty--privacy-rules">Rules &amp; Limits</a> ·
  <a href="docs/README.md">Docs</a>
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
| [`card.py`](claim-detective/scripts/card.py) | Renders a metadata-stripped, shareable PNG evidence card with letterboxed photo, crosshairs, dashed horizon / homography quad, verdict stamp, optional `POST-REVEAL` / `BLIND` / `NOT BLIND` / `ROBUST` / `FRAGILE` badges, two-line `As seen` / `Barefoot estimate` display, assumptions, and warnings. | `Pillow` |
| [`bench.py`](claim-detective/scripts/bench.py) | Runs measurement cases (`plane`, `depth`, `fall`, `homography`, `projectile`, `collision`, `buoyancy`), tracks error/coverage/verdict accuracy/false-confident count, compares runs (exits `1` on regression), and prints totals-only summaries (`summary`). | Stdlib |
| [`build_release.py`](claim-detective/scripts/build_release.py) | Builds a deterministic, allow-listed `claim-detective.zip` plus SHA-256 checksum (no media, tests, caches, or bench results). | Stdlib |
| [`make_synthetic.py`](claim-detective/scripts/make_synthetic.py) | Generates seeded pinhole-projection synthetic benchmark cases, including `cant-tell` and ±40 px `bad-horizon` adversarial cases. | Stdlib |

References: [`objects.md`](claim-detective/references/objects.md), [`limits.json`](claim-detective/references/limits.json), [`physics-examples.md`](claim-detective/references/physics-examples.md), [`corrections.json`](claim-detective/references/corrections.json), [`theories.json`](claim-detective/references/theories.json), and [`clue_map.json`](claim-detective/references/clue_map.json). Full agent workflow instructions live in [`claim-detective/SKILL.md`](claim-detective/SKILL.md).

---

## 🕵️ Investigator Mode (Packs 8 & 9)

For full case-file investigations, [`claim-detective/scripts/investigate/`](claim-detective/scripts/investigate/) adds a 9-step offline workflow (14 Python modules including `__init__.py` and `common.py`). Check case progress anytime without skipping steps silently:

| Module | Subcommands / Role |
| --- | --- |
| [`run.py`](claim-detective/scripts/investigate/run.py) | `status` — orchestrator tracker enforcing step order across `cases/<id>/` (Pack 9). |
| [`blind.py`](claim-detective/scripts/investigate/blind.py) | `seal`, `lock`, `reveal` — salted `sealed.json` hash lock, `case.json` stores SHA-256 only, immutable `post_reveal` runs. |
| [`blind_check.py`](claim-detective/scripts/investigate/blind_check.py) | `check-task`, `mask-caption`, `status` — neutral-task leak checker, caption masking, and role-separation (`BLIND` / `NOT BLIND`) grading. |
| [`budget.py`](claim-detective/scripts/investigate/budget.py) | Error budget engine combining measurement and correction terms into *as seen* and corrected estimates. |
| [`checklist.py`](claim-detective/scripts/investigate/checklist.py) | Builds clothing, posture, footwear, and camera error-budget terms from `references/corrections.json` (hidden feet forces `CANT_TELL`). |
| [`suspects.py`](claim-detective/scripts/investigate/suspects.py) | `rank`, `flip` — sensitivity ranking, pairwise flip-point search, and `ROBUST` / `FRAGILE` verdict labels. |
| [`witnesses.py`](claim-detective/scripts/investigate/witnesses.py) | `plan`, `compare` — independent witness planning, independence scoring, conservative envelope, and 7-step conflict investigation order. |
| [`theories.py`](claim-detective/scripts/investigate/theories.py) | `init`, `update`, `show` — rival-explanations theory board seeded from `references/theories.json`. |
| [`theory_tests.py`](claim-detective/scripts/investigate/theory_tests.py) | `forced-perspective`, `playback-speed`, `hidden-support`, `cut-composite` — diagnostic tests for rival explanations. |
| [`clues.py`](claim-detective/scripts/investigate/clues.py) | `shadows`, `reflections`, `pendulum`, `apply` (plus `fall` / `projectile` / `collision` library helpers) mapped to theories via `references/clue_map.json`. |
| [`experiment.py`](claim-detective/scripts/investigate/experiment.py) | `design`, `add` — safe home experiment planner (refuses 10 hazard classes with safe alternatives) and 3+ trial recorder (keeps outliers). |
| [`report.py`](claim-detective/scripts/investigate/report.py) | `build`, `script` — 11-section `case.md` report (run-id links, number checks, GPS/serial redaction) and `60`/`90`/`180s` video scripts (~150 wpm ±10%). |
| [`common.py`](claim-detective/scripts/investigate/common.py) | Shared case-folder, hashing, and append-only logging helpers. |

---

## ⚡ Quick Start

### 1. Install dependencies

```bash
python3 -m pip install -r requirements-dev.txt   # core + pytest, hypothesis, jsonschema, pytest-cov, pytest-socket, ruff
# Core runtime only:
# python3 -m pip install -r requirements.txt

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

### 7. Investigator mode case tracker (Packs 8 & 9)

```bash
python3 scripts/investigate/blind.py seal --case-dir cases/demo --claim 79 --unit in --claim-text "He is 6'7\""
python3 scripts/investigate/run.py status cases/demo
python3 scripts/investigate/report.py build cases/demo --out cases/demo/case.md
```

### 8. Run tests, lint & benchmarks

```bash
# From the repository root (reads pyproject.toml, disables network sockets, excludes -m slow)
pytest
ruff check . && ruff format --check .

python3 claim-detective/scripts/bench.py run
python3 claim-detective/scripts/bench.py compare OLD.json NEW.json
python3 claim-detective/scripts/bench.py summary NEW.json
python3 claim-detective/scripts/build_release.py --out dist/claim-detective.zip
```

---

## 🖼️ Evidence Card

<p align="center">
  <img src="assets/sample-card.png" alt="Sample evidence card generated by card.py" width="360" />
</p>

Generated directly by `scripts/card.py` from `scripts/measure.py depth --json` output:
- Aspect-preserved, letterboxed, uncropped photo (no EXIF rotation applied so pixels match `measure.py grid`).
- Cyan reference line, yellow target line, dashed white horizon (`depth`) or cyan 4-corner quad (`homography`), with gapped crosshairs so the clicked pixel stays visible.
- Color + text verdict stamp (`TRUE`, `FALSE`, `CAN'T TELL`, or `ESTIMATE`), optional `POST-REVEAL`, `BLIND` / `NOT BLIND`, and `ROBUST` / `FRAGILE` badges, estimate + 95% range (never truncated), two-line `As seen:` / `Barefoot estimate` (or `Corrected estimate`) display when error-budget data is present, `Assumes:` block, and warnings.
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

Test suite: **`235 passed, 1 deselected`** (`CI=true pytest`, `--disable-socket`, `-m "not slow"`) across 32 test files in [`claim-detective/tests/`](claim-detective/tests/) (2 Pillow 14 deprecation warnings on `Image.getdata()` in [`test_blind_agent.py`](claim-detective/tests/test_blind_agent.py)).

---

## ⚙️ CI & Releases (Pack 10)

All GitHub Actions workflows pin every action to a full 40-character commit SHA, default to `permissions: contents: read`, never use `pull_request_target`, and define timeouts and concurrency controls:

| File | Trigger | Purpose |
| --- | --- | --- |
| [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | `pull_request`, `push` to `main` | `lint` (`ruff check`, `ruff format --check`), `test` matrix (Python `3.10` & `3.13` with `ffmpeg`, `exiftool`, coverage), `core-only` (`requirements.txt` only smoke test), and `hygiene` (blocks disallowed media & files > 2 MB). |
| [`.github/workflows/bench.yml`](.github/workflows/bench.yml) | `pull_request` | Compares base vs. PR on synthetic cases via `bench.py compare`, fails if false-confident rises or median error worsens > 0.5 pp, and flags edits to bench cases/`bench.py`/thresholds. |
| [`.github/workflows/bench-private.yml`](.github/workflows/bench-private.yml) | `push` to `main`, `workflow_dispatch` | Optional private real-photo benchmark via `private-bench` environment & read-only deploy key; outputs aggregate totals only (`bench.py summary`). |
| [`.github/workflows/models.yml`](.github/workflows/models.yml) | `workflow_dispatch`, weekly cron | CPU-only `-m slow` model weight check keyed on `models.lock` (auto-disables after 60 days inactive on public repos). |
| [`.github/workflows/release.yml`](.github/workflows/release.yml) | tags `v*` | Runs tests, builds allow-listed `claim-detective.zip` + `.sha256` via [`build_release.py`](claim-detective/scripts/build_release.py), and publishes release (`contents: write` scoped to the `release` job only). |
| [`.github/dependabot.yml`](.github/dependabot.yml) | weekly | Grouped updates for `pip` and `github-actions` with a 14-day cooldown. |

Shared result JSON contract schema: [`claim-detective/schema/result.schema.json`](claim-detective/schema/result.schema.json).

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
- **Investigator honesty & safety (Packs 8 & 9).** Seal claims with a salted hash before measuring and treat post-reveal edits as immutable `post_reveal` runs (`BLIND` / `NOT BLIND` role separation). Hidden feet forces `CANT_TELL`. Never create intent theories, never average conflicting witnesses, refuse 10 hazard classes in `experiment.py design` (offering safe scaled alternatives), keep outlier trials, never invent fake verdicts, and redact GPS/serial numbers in `case.md`.

---

## 🗂️ Repository Layout

```text
shanefaux-framework/
├── .github/
│   ├── dependabot.yml            # Grouped pip & github-actions (14-day cooldown)
│   └── workflows/                # ci.yml, bench.yml, bench-private.yml, models.yml, release.yml
├── assets/
│   ├── banner.jpg                # Hero banner
│   └── sample-card.png           # Rendered example card from card.py
├── claim-detective/
│   ├── SKILL.md                  # Agent workflow & command reference
│   ├── requirements-ai.txt       # Optional AI dependencies (separate from core)
│   ├── schema/
│   │   └── result.schema.json    # Shared JSON result contract schema
│   ├── references/
│   │   ├── clue_map.json         # Physics clues → theory board updates
│   │   ├── corrections.json      # Clothing, posture, footwear & camera offsets
│   │   ├── limits.json           # Constants & densities with sources
│   │   ├── objects.md            # Typical reference sizes & tolerances
│   │   ├── physics-examples.md   # Worked physics subcommand examples
│   │   └── theories.json         # Rival explanation templates (no intent theories)
│   ├── scripts/
│   │   ├── bench.py              # Benchmark runner, comparator & totals-only summary
│   │   ├── build_release.py      # Allow-listed claim-detective.zip + SHA-256 builder
│   │   ├── card.py               # Evidence card PNG generator
│   │   ├── detect.py             # Optional offline SAM 2.1 / depth helper
│   │   ├── forensics.py          # ExifTool metadata reporter
│   │   ├── make_synthetic.py     # Synthetic pinhole benchmark generator
│   │   ├── measure.py            # grid, plane, depth, fall
│   │   ├── physics.py            # projectile, collision, buoyancy, units, check
│   │   ├── rectify.py            # Homography planar perspective correction
│   │   ├── setup_models.py       # Pinned Apache-2.0 model downloader + models.lock
│   │   ├── video.py              # info, sharp, extract, track, motion
│   │   └── investigate/          # Pack 8 & 9 investigator mode (14 .py files)
│   │       ├── __init__.py
│   │       ├── blind.py          # Salted seal, lock, reveal
│   │       ├── blind_check.py    # Leak checker, caption masking, role status
│   │       ├── budget.py         # Error budget engine
│   │       ├── checklist.py      # Visibility checklist corrections
│   │       ├── clues.py          # shadows, reflections, pendulum, apply
│   │       ├── common.py         # Shared hashing & append-only helpers
│   │       ├── experiment.py     # Safe design & 3+ trial recorder
│   │       ├── report.py         # case.md report & 60/90/180s script
│   │       ├── run.py            # Pipeline orchestrator status tracker
│   │       ├── suspects.py       # Sensitivity rank & flip-point analysis
│   │       ├── theories.py       # Rival explanations board
│   │       ├── theory_tests.py   # Diagnostic rival-theory tests
│   │       └── witnesses.py      # Witness planning & conflict comparison
│   ├── bench/
│   │   ├── README.md             # How to add a real photo case
│   │   ├── cases/                # 53 synthetic cases (48 depth + 5 physics)
│   │   └── results/              # Saved timestamped benchmark results
│   └── tests/                    # 32 test files — 235 passed (+1 optional slow test)
│       ├── conftest.py           # ffmpeg / exiftool marker gating (fail on CI=true)
│       ├── fixtures/             # Deterministic pinhole scene/image/clip builders
│       ├── unit/                 # Core math, bench summary privacy & release zip tests
│       ├── safety/               # Verdict boundary table & safety guard tests
│       ├── property/             # Hypothesis geometry & monotonicity tests
│       └── cli/                  # Subprocess, schema, odd-filename & core-only tests
├── docs/                         # Architecture, per-feature guides, contracts & ops docs
├── pyproject.toml                # pytest markers, --disable-socket & ruff config
├── requirements.txt              # Pinned core dependencies (Python 3.10–3.13)
├── requirements-dev.txt          # Pinned dev/test dependencies (Python 3.10–3.13)
└── LICENSE                       # MIT License
```

> Implementation prompt packs live on the [`Dev`](https://github.com/Jayfraggs/shanefaux-framework/tree/Dev/docs/prompts/packs) branch.

---

## 📄 License

[MIT](LICENSE) — © 2026 Folajimi Joshua Olabode.
