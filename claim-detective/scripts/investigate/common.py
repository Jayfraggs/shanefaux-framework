"""Shared case-folder, hashing, and append-only logging helpers for investigator mode."""

import datetime as dt
import hashlib
import json
from pathlib import Path


def utc_now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def utc_stamp():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")


def canonical_json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data, mode=None):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if mode is not None:
        p.chmod(mode)


def append_log(case_dir, step, inputs, outputs):
    """Append one JSONL record to cases/<id>/log.jsonl (never overwrites)."""
    log_path = Path(case_dir) / "log.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "time": utc_now(),
        "step": step,
        "inputs": inputs,
        "outputs": outputs,
    }
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")
