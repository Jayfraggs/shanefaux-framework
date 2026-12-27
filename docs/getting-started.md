# Getting Started

This guide covers installing dependencies and running your first measurement, evidence card, and test suite from a fresh clone.

## Requirements

- **Python 3.10 – 3.13** (pinned dependencies in `requirements.txt` and `requirements-dev.txt` support Python 3.10 through 3.13).
- **System tools** (needed for [`video.py`](../claim-detective/scripts/video.py) and [`forensics.py`](../claim-detective/scripts/forensics.py)):
  - `ffmpeg` and `ffprobe`
  - `exiftool` (`libimage-exiftool-perl` on Debian/Ubuntu)

## 1. Install dependencies

From the repository root:

```bash
# Full development and test environment (includes core deps + pytest, hypothesis, jsonschema, pytest-cov, pytest-socket, ruff)
python3 -m pip install -r requirements-dev.txt

# Or core runtime only:
python3 -m pip install -r requirements.txt

# System tools (Debian / Ubuntu)
sudo apt-get update && sudo apt-get install -y ffmpeg libimage-exiftool-perl
```

Core scripts never require AI packages. If you want to use optional segmentation/depth proposals in [`detect.py`](../claim-detective/scripts/detect.py):

```bash
python3 -m pip install -r claim-detective/requirements-ai.txt
python3 claim-detective/scripts/setup_models.py --dry-run
```

## 2. Verify the install

From the repository root:

```bash
pytest
ruff check . && ruff format --check .
```

`pytest` reads [`pyproject.toml`](../pyproject.toml), disables network sockets (`--disable-socket`), and excludes `-m slow` model tests by default. Local runs skip `ffmpeg`/`exiftool` tests if those binaries are missing; setting `CI=true` turns missing tools into test failures.

## 3. Run your first measurement + evidence card

```bash
# 1. Inspect recorded metadata (GPS and serial numbers stay redacted by default)
python3 claim-detective/scripts/forensics.py photo.jpg --json

# 2. Render an unrotated pixel-coordinate grid to read coordinates accurately
python3 claim-detective/scripts/measure.py grid photo.jpg grid.png

# 3. Run single-view depth height estimation (shared schema: 1 JSON)
python3 claim-detective/scripts/measure.py depth \
  --ref 80 --ref-top 200,120 --ref-base 200,680 \
  --top 670,176 --base 670,680 \
  --horizon 360 --claim 79 --unit in --json > result.json

# 4. Generate a metadata-stripped PNG evidence card
python3 claim-detective/scripts/card.py \
  --image photo.jpg \
  --result result.json \
  --out card.png \
  --claim-text "Is he really 6'7\" next to this 80-inch doorway?"
```

## 4. Explore other workflows

- Angled flat surfaces: [Perspective Correction](features/perspective.md)
- Video clips & motion tracking: [Video Toolkit](features/video.md)
- Projectile, collision & buoyancy checks: [Physics Verification](features/physics.md)
- Full 9-step blind case workflow: [Orchestrator](features/orchestrator.md)
