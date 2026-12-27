# Testing & CI

## Running tests locally

From the repository root:

```bash
pytest
ruff check . && ruff format --check .
```

All configuration lives in [`pyproject.toml`](../pyproject.toml):
- `testpaths = ["claim-detective/tests"]`
- `addopts = "-m 'not slow' --disable-socket"` (blocks accidental network calls with `pytest-socket` and skips AI weight tests by default)
- Ruff targets Python `3.10+`, line length `120`, rules `["E4", "E7", "E9", "F"]` (ignoring `E401`, `E402`, `E702`, `E731`).

## Test suite layout

32 test files currently pass (**`235 passed, 1 deselected`** under `CI=true pytest`; 1 `slow` test deselected):

| Path | Purpose |
| --- | --- |
| [`tests/conftest.py`](../claim-detective/tests/conftest.py) | Gates `@pytest.mark.ffmpeg` and `@pytest.mark.exiftool`: skips locally when tools are absent, fails when `CI=true`. |
| [`tests/fixtures/make.py`](../claim-detective/tests/fixtures/make.py) | Deterministic pinhole scenes (`f=1000`, `cam_h=1.5 m`, `horizon=400`), synthetic PNGs, and ffmpeg MP4 clips in `tmp_path`. |
| `tests/unit/` | Core math (`depth`, `plane`, `fall`, bad geometry), `bench.py summary` privacy leak test, and `build_release.py` allow-list zip test. |
| `tests/safety/` | Exact verdict boundary table (`test_verdict.py`) and safety guard tests (auto points, hidden feet, wide ranges, conflicting witnesses, missing ref, reveal before lock, unstable geometry, GPS/serial redaction, tampered seal). |
| `tests/property/` | Hypothesis properties (`ci` profile, `derandomize=True`): scale/translation invariance, linearity in reference length, range monotonicity under larger `err`/`tol`, and `low <= estimate <= high`. |
| `tests/cli/` | Subprocess `--help`, pure JSON + `result.schema.json` validation, bad input → exit `2` with no traceback, spaces/unicode/leading-`-` filenames, and core-only execution with AI imports blocked. |
| `tests/test_*.py` | Feature-specific tests for every core and `investigate/` module. |

## Markers

| Marker | Meaning | Default run | Missing dependency |
| --- | --- | --- | --- |
| `slow` | Requires downloaded AI model weights | Excluded (`-m 'not slow'`) | Run explicitly via `pytest -m slow -o addopts=""` |
| `ffmpeg` | Requires `ffmpeg` and `ffprobe` on `PATH` | Included | Skips locally; fails when `CI=true` |
| `exiftool` | Requires `exiftool` on `PATH` | Included | Skips locally; fails when `CI=true` |

## GitHub Actions workflows

Every workflow pins actions to full 40-character commit SHAs, sets top-level `permissions: contents: read`, avoids `pull_request_target`, sets `timeout-minutes` on every job, and runs on GitHub-hosted `ubuntu-latest` runners:

| Workflow | Triggers | Jobs / behavior |
| --- | --- | --- |
| [`ci.yml`](../.github/workflows/ci.yml) | `pull_request`, `push` to `main` | `lint` (`ruff check`, `ruff format --check`), `test` matrix (Python `3.10` & `3.13` with `ffmpeg`, `exiftool`, coverage), `core-only` (`requirements.txt` smoke test), `hygiene` (rejects media outside `assets/` and files > 2 MB). |
| [`bench.yml`](../.github/workflows/bench.yml) | `pull_request` | Runs base vs. PR against PR synthetic `--tag level` cases and calls `bench.py compare`; flags edits to bench cases/`bench.py`/workflows. |
| [`bench-private.yml`](../.github/workflows/bench-private.yml) | `push` to `main`, `workflow_dispatch` | Optional private real-photo bench under `private-bench` environment; outputs aggregate totals only. |
| [`models.yml`](../.github/workflows/models.yml) | `workflow_dispatch`, weekly cron | CPU-only `-m slow` tests cached on `models.lock` (note: GitHub disables scheduled workflows in public repos after 60 days without activity). |
| [`release.yml`](../.github/workflows/release.yml) | Tags `v*` | Runs tests, builds allow-listed `claim-detective.zip` + `.sha256`, attaches to GitHub Release (`contents: write` scoped to the `release` job only). |

Dependency updates are configured in [`.github/dependabot.yml`](../.github/dependabot.yml) for grouped `pip` and `github-actions` updates with a 14-day cooldown.

## Recommended branch protection checks

Mark these status checks as required on `main`:
- `lint`
- `test (py3.10)`
- `test (py3.13)`
- `core-only`
- `hygiene`
- `bench (synthetic)`
