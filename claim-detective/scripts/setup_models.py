#!/usr/bin/env python3
"""Download and lock Apache-2.0 model weights for claim-detective auto-detection.

This is the ONLY script in claim-detective permitted to access the network.
Inference in scripts/detect.py runs strictly offline using models.lock.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DEST = BASE_DIR / "models"
DEFAULT_LOCK = BASE_DIR / "models.lock"

# Verified Apache-2.0 default models. CC-BY-NC checkpoints are intentionally excluded.
MODEL_CATALOG = {
    "sam2.1-small": {
        "repo_id": "facebook/sam2.1-hiera-small",
        "revision": "main",
        "license": "Apache-2.0",
        "approx_size_mb": 185,
        "role": "Click/box segmentation (default)",
        "allow_patterns": ["*.json", "*.safetensors", "*.pt"],
    },
    "da3metric-large": {
        "repo_id": "depth-anything/DA3METRIC-LARGE",
        "revision": "main",
        "license": "Apache-2.0",
        "approx_size_mb": 1350,
        "role": "Metric depth check (metres = focal_px * net_output / 300)",
        "allow_patterns": ["*.json", "*.safetensors", "*.yaml", "*.pt"],
    },
    "dav2-small": {
        "repo_id": "depth-anything/Depth-Anything-V2-Small-hf",
        "revision": "main",
        "license": "Apache-2.0",
        "approx_size_mb": 99,
        "role": "Light relative depth (nearer/farther ordering only)",
        "allow_patterns": ["*.json", "*.safetensors"],
    },
}

DEFAULT_MODELS = ["sam2.1-small", "da3metric-large", "dav2-small"]
ALLOWED_LICENSES = {"Apache-2.0"}


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_model_list(raw):
    if not raw:
        return list(DEFAULT_MODELS)
    names = [m.strip() for m in raw.split(",") if m.strip()]
    if not names:
        die("No valid model names specified")
    for n in names:
        if n not in MODEL_CATALOG:
            die(f"Unknown or disallowed model {n!r}. Allowed: {', '.join(sorted(MODEL_CATALOG))}")
        lic = MODEL_CATALOG[n]["license"]
        if lic not in ALLOWED_LICENSES:
            die(f"Refusing model {n!r} with non-approved license {lic!r}")
    return names


def print_catalog(names):
    total = 0
    print("Models selected:")
    for n in names:
        info = MODEL_CATALOG[n]
        total += info["approx_size_mb"]
        print(f"  - {n:<16} {info['repo_id']:<42} {info['license']:<11} ~{info['approx_size_mb']} MB  ({info['role']})")
    print(f"Estimated total download: ~{total} MB")


def lock_directory(model_dir, info, resolved_rev):
    files = {}
    for p in sorted(model_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(model_dir).as_posix()
        files[rel] = {
            "sha256": sha256_file(p),
            "bytes": p.stat().st_size,
        }
    return {
        "repo_id": info["repo_id"],
        "revision": resolved_rev,
        "license": info["license"],
        "role": info["role"],
        "local_dir": str(model_dir),
        "files": files,
    }


def download_models(names, dest_dir, lock_path, yes=False, dry_run=False):
    print_catalog(names)
    if dry_run:
        print("Dry run: no files downloaded.")
        return 0

    if not yes:
        if not sys.stdin.isatty():
            die("Non-interactive session requires --yes to confirm downloads.", code=2)
        reply = input("Proceed with download? [y/N]: ").strip().lower()
        if reply not in ("y", "yes"):
            print("Aborted by user.")
            return 0

    try:
        from huggingface_hub import HfApi, snapshot_download
    except ImportError:
        die(
            "huggingface-hub is not installed.\n"
            "Install optional AI dependencies with:\n"
            "  pip install -r claim-detective/requirements-ai.txt",
            code=2,
        )

    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    lock_data = {"schema": 1, "models": {}}
    if Path(lock_path).is_file():
        try:
            existing = json.loads(Path(lock_path).read_text(encoding="utf-8"))
            if isinstance(existing, dict) and isinstance(existing.get("models"), dict):
                lock_data["models"].update(existing["models"])
        except (OSError, json.JSONDecodeError):
            pass

    api = HfApi()
    for name in names:
        info = MODEL_CATALOG[name]
        # Pin to the exact commit SHA returned by the hub at download time.
        hub_info = api.model_info(info["repo_id"], revision=info["revision"])
        pinned_sha = getattr(hub_info, "sha", None) or info["revision"]
        target_dir = dest / name
        print(f"Downloading {name} ({info['repo_id']} @ {pinned_sha}) ...")
        snapshot_download(
            repo_id=info["repo_id"],
            revision=pinned_sha,
            local_dir=str(target_dir),
            allow_patterns=info["allow_patterns"],
        )
        lock_data["models"][name] = lock_directory(target_dir, info, pinned_sha)

    lp = Path(lock_path)
    lp.parent.mkdir(parents=True, exist_ok=True)
    lp.write_text(json.dumps(lock_data, indent=2) + "\n", encoding="utf-8")
    print(f"Recorded SHA-256 lock file: {lp}")
    return 0


def main():
    p = argparse.ArgumentParser(description="Download and lock Apache-2.0 models for claim-detective.")
    p.add_argument("--list", action="store_true", help="List available approved models and exit.")
    p.add_argument("--models", help="Comma-separated model keys (default: all Apache-2.0 defaults).")
    p.add_argument("--dest", default=str(DEFAULT_DEST), help="Directory to store downloaded weights.")
    p.add_argument("--lock", default=str(DEFAULT_LOCK), help="Path to write models.lock.")
    p.add_argument("--dry-run", action="store_true", help="Print plan without downloading.")
    p.add_argument("--yes", action="store_true", help="Skip interactive confirmation prompt.")
    a = p.parse_args()

    if a.list:
        print_catalog(DEFAULT_MODELS)
        return

    names = parse_model_list(a.models)
    raise SystemExit(download_models(names, a.dest, a.lock, yes=a.yes, dry_run=a.dry_run))


if __name__ == "__main__":
    main()
