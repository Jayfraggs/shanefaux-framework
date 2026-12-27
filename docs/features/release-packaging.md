# Release Packaging (`build_release.py`)

Source: [`claim-detective/scripts/build_release.py`](../../claim-detective/scripts/build_release.py) · Workflow: [`.github/workflows/release.yml`](../../.github/workflows/release.yml) · Test: [`tests/unit/test_release_zip.py`](../../claim-detective/tests/unit/test_release_zip.py).

`build_release.py` constructs a deterministic `claim-detective.zip` archive strictly from an explicit allow-list (never zipping the entire repository) and writes a companion `<zip>.sha256` checksum file.

## Usage

```bash
python3 claim-detective/scripts/build_release.py --out dist/claim-detective.zip
cd dist && sha256sum -c claim-detective.zip.sha256
```

## Explicit allow-list

Included under `claim-detective/`:
- `SKILL.md`
- `requirements-ai.txt`
- `references/*.json`, `references/*.md`
- `schema/*.json`
- `scripts/**/*.py`

Explicitly excluded:
- All media files (`.jpg`, `.jpeg`, `.png`, `.heic`, `.mp4`, `.mov`, `.webp`, `.gif`)
- `bench/`, `tests/`, `models/`
- `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, `.pyc`

## Automated tag releases

Pushing a `v*` tag triggers [`.github/workflows/release.yml`](../../.github/workflows/release.yml):
1. Runs `pytest` with `CI=true` under read-only permissions.
2. Runs `build_release.py` and verifies `sha256sum -c claim-detective.zip.sha256`.
3. Attaches both files to the GitHub Release using SHA-pinned `softprops/action-gh-release` (`contents: write` scoped to the `release` job only).
