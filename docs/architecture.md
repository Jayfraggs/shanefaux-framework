# Architecture

`shanefaux-framework` packages **Claim Detective** (`claim-detective/`), an offline-first, deterministic toolkit for verifying quantitative photo and video claims. All arithmetic runs in Python scripts with explicit uncertainty modeling; no script invokes an LLM or accesses the network (except opt-in weight downloads in [`setup_models.py`](../claim-detective/scripts/setup_models.py)).

## System overview

```mermaid
flowchart TD
    subgraph Inputs["Inputs (never mutated)"]
        Media["Photos / Video clips"]
        Refs["references/* (objects, limits, corrections, theories, clue_map)"]
        Claim["Claim (number + unit)"]
    end

    subgraph Core["Core CLI Tools (claim-detective/scripts/)"]
        F["forensics.py (ExifTool)"]
        V["video.py (ffprobe/ffmpeg + OpenCV)"]
        D["detect.py* (optional offline AI)"]
        M["measure.py (grid, plane, depth, fall)"]
        R["rectify.py (homography)"]
        P["physics.py (projectile, collision, buoyancy, units, check)"]
    end

    subgraph Investigator["Investigator Mode (scripts/investigate/)"]
        BL["blind.py / blind_check.py"]
        EB["checklist.py / budget.py"]
        SU["suspects.py"]
        WI["witnesses.py"]
        TH["theories.py / theory_tests.py / clues.py"]
        EX["experiment.py"]
        RP["report.py"]
        OR["run.py"]
    end

    subgraph Outputs["Shared Outputs & Artifacts"]
        JSON["schema: 1 Result JSON (validated by result.schema.json)"]
        CARD["card.py → metadata-stripped PNG"]
        CASE["cases/<id>/ (case.json, sealed.json, runs/, case.md)"]
        BENCH["bench.py → timestamped results & totals-only summaries"]
    end

    Media --> F
    Media --> V
    Media --> D
    Media --> M
    Media --> R
    Refs --> P
    Refs --> EB
    Refs --> TH
    Claim --> BL
    D -. "source: auto (must confirm)" .-> M
    D -. "source: auto (must confirm)" .-> R
    V -- "track.csv" --> P
    M --> JSON
    R --> JSON
    V --> JSON
    P --> JSON
    JSON --> CARD
    JSON --> BENCH
    BL --> CASE
    EB --> CASE
    SU --> CASE
    WI --> CASE
    TH --> CASE
    EX --> CASE
    CASE --> RP
    OR -. "tracks status" .-> CASE
```

## Architectural layers

### 1. Core measurement & forensics layer
Standalone `argparse` scripts in [`claim-detective/scripts/`](../claim-detective/scripts/). Each script handles one domain and communicates through files and JSON stdout:

- **Evidence inspection:** [`forensics.py`](../claim-detective/scripts/forensics.py) (metadata via ExifTool) and [`video.py`](../claim-detective/scripts/video.py) (`info`, `sharp`, `extract`, `track`, `motion`).
- **Geometry & motion:** [`measure.py`](../claim-detective/scripts/measure.py) (`grid`, `plane`, `depth`, `fall`), [`rectify.py`](../claim-detective/scripts/rectify.py) (planar homography), and [`physics.py`](../claim-detective/scripts/physics.py) (projectile, collision, buoyancy, unit conversions, sanity checks).
- **Optional AI assist:** [`detect.py`](../claim-detective/scripts/detect.py) proposes segmentation masks and depth-ordering warnings; [`setup_models.py`](../claim-detective/scripts/setup_models.py) is the sole network-capable script and pins weights via `models.lock`. Core tools never import AI packages.
- **Presentation:** [`card.py`](../claim-detective/scripts/card.py) reads the unrotated original image and a `schema: 1` JSON result to produce a clean, metadata-stripped PNG receipt.

### 2. Shared contract & safety boundary
[`claim-detective/schema/result.schema.json`](../claim-detective/schema/result.schema.json) defines the common interface across measurement, rectification, video motion, and physics tools. Key invariants enforced in code:

- **Monte Carlo uncertainty:** seeded RNGs (`seed=1` default) make runs reproducible while reporting `[2.5%, 50%, 97.5%]` quantiles.
- **Honest verdicts:** centralized [`verdict()`](../claim-detective/scripts/measure.py#L74-L83) logic prevents confident answers when uncertainty exceeds 10% of the estimate or when point sources remain `"auto"`.
- **Fail loud:** invalid geometry, missing files, bad units, and tampered hashes exit `2` with concise stderr messages and no Python tracebacks.

### 3. Investigator mode (`scripts/investigate/`)
A stateful, file-backed case workflow stored under `cases/<id>/` and tracked by [`run.py`](../claim-detective/scripts/investigate/run.py). Shared JSON I/O, SHA-256 hashing, and append-only logging live in [`common.py`](../claim-detective/scripts/investigate/common.py).

- **Blindness:** `blind.py` stores the claim with a random salt in `sealed.json` and writes only its SHA-256 digest to `case.json`. Post-reveal edits never overwrite prior runs; they create immutable `post_reveal` run records.
- **Auditability:** `report.py build` renders an 11-section `case.md` linking every claim and theory update back to saved run IDs and redacting GPS/serial patterns.

### 4. Verification, benchmarking & release layer
- **Benchmarks:** [`make_synthetic.py`](../claim-detective/scripts/make_synthetic.py) generates seeded pinhole-projection cases; [`bench.py`](../claim-detective/scripts/bench.py) executes cases, checks regressions (`compare`), and emits aggregate-only summaries (`summary`).
- **Packaging:** [`build_release.py`](../claim-detective/scripts/build_release.py) produces a deterministic zip strictly from an explicit allow-list (`SKILL.md`, `requirements-ai.txt`, `references/`, `schema/`, `scripts/**/*.py`) plus a `.sha256` file.
- **Tests & CI:** [`pyproject.toml`](../pyproject.toml) enforces `--disable-socket`, excludes `-m slow` by default, gates `ffmpeg`/`exiftool` tests via [`conftest.py`](../claim-detective/tests/conftest.py), and configures `ruff`. Five SHA-pinned workflows live under `.github/workflows/`.

## Data flow inside a single-photo case

```mermaid
sequenceDiagram
    participant U as User / Agent
    participant F as forensics.py
    participant M as measure.py
    participant C as card.py

    U->>F: forensics.py photo.jpg --json
    F-->>U: recorded metadata + warnings (GPS/serials redacted)
    U->>M: measure.py grid photo.jpg grid.png
    M-->>U: unrotated pixel-coordinate grid image
    U->>M: measure.py depth --ref ... --horizon ... --claim ... --json
    M-->>U: schema: 1 result JSON (estimate, low, high, verdict, warnings)
    U->>C: card.py --image photo.jpg --result result.json --out card.png
    C-->>U: fresh RGB PNG evidence card (metadata stripped)
```

## Design rules and dependency boundaries

1. **No network inside analysis scripts.** Enforced in tests with `pytest-socket` (`--disable-socket`).
2. **Core stays lightweight.** `requirements.txt` contains only `numpy`, `opencv-python-headless`, `pillow`, and `pint`. `measure.py` arithmetic uses the Python standard library only (`grid` imports Pillow lazily).
3. **Unrotated pixel coordinates.** `measure.py grid`, `rectify.py`, and `card.py` avoid EXIF auto-rotation so coordinates clicked on a grid always match drawn overlays and homographies.
4. **Immutable audit trail.** `investigate/` helpers preserve prior runs, keep outlier experiment trials, and never silently drop conflicting witnesses.
5. **Single source of truth for references.** Constants, corrections, theory templates, and clue mappings live as structured data in `claim-detective/references/`.

## Extending the toolkit

When adding a new measurement script:
1. Place one `argparse` script under `claim-detective/scripts/` supporting `--json` and exit codes `0` / `2`.
2. Return the shared `schema: 1` object validated against [`result.schema.json`](../claim-detective/schema/result.schema.json).
3. Enforce `point_sources` confirmation gating if the tool accepts auto-proposed coordinates.
4. Add unit, safety, and CLI contract tests under `claim-detective/tests/` (using code-generated fixtures only — never commit personal media).
5. Run `CI=true pytest` and `ruff check . && ruff format --check .` before opening a PR.
