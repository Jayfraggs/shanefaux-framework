#!/usr/bin/env python3
"""File metadata forensics reporter for claim-detective (requires ExifTool)."""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

INSTALL_MSG = (
    "ExifTool is required but not found on PATH.\n"
    "Install it with:\n"
    "  Debian/Ubuntu: sudo apt-get install libimage-exiftool-perl\n"
    "  macOS:         brew install exiftool\n"
    "  Windows:       winget install OliverBetz.ExifTool"
)

GPS_KEY_RE = re.compile(r"(:|^)GPS", re.IGNORECASE)
SERIAL_KEY_RE = re.compile(r"SerialNumber|CameraSerial|BodySerial|LensSerial|UniqueID", re.IGNORECASE)

EXPECTED_FIELDS = [
    ("make", "Make"),
    ("model", "Model"),
    ("focal_length", "FocalLength"),
    ("focal_length_35mm", "FocalLengthIn35mmFormat"),
    ("orientation", "Orientation"),
    ("create_date", "CreateDate"),
    ("modify_date", "ModifyDate"),
    ("software", "Software"),
]


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def tag_name(key):
    return key.split(":", 1)[-1]


def find_first(data, candidates):
    """Return the first non-empty recorded value matching any tag name in candidates."""
    cand_set = {c.lower() for c in candidates}
    for k, v in data.items():
        if v is None or v == "":
            continue
        if tag_name(k).lower() in cand_set:
            return v
    return None


def find_all(data, candidates):
    cand_set = {c.lower() for c in candidates}
    found = {}
    for k, v in data.items():
        if v is None or v == "":
            continue
        if tag_name(k).lower() in cand_set:
            found[k] = v
    return found


def to_float(val):
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    m = re.search(r"-?\d+(?:\.\d+)?", str(val))
    return float(m.group(0)) if m else None


def to_int(val):
    f = to_float(val)
    return int(round(f)) if f is not None else None


def run_exiftool(file_path):
    if shutil.which("exiftool") is None:
        die(INSTALL_MSG, code=2)

    # Use resolved absolute path so filenames starting with '-' are never parsed as flags.
    target = str(file_path.resolve())
    cmd = ["exiftool", "-j", "-G1", "-n", "--", target]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        die(INSTALL_MSG, code=2)
    except Exception as exc:
        die(f"ExifTool failed: {exc}", code=2)

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip()
        die(f"ExifTool error: {err}", code=2)

    try:
        items = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        die(f"Invalid JSON from ExifTool: {exc}", code=2)

    if not items or not isinstance(items[0], dict):
        die(f"ExifTool returned no metadata for {file_path}", code=2)
    return items[0]


def get_actual_dimensions(data, file_path):
    w = to_int(find_first(data, ["ImageWidth"]))
    h = to_int(find_first(data, ["ImageHeight"]))
    # Prefer File:ImageWidth/File:ImageHeight over EXIF if both exist.
    for k, v in data.items():
        if k.startswith("File:") and tag_name(k) == "ImageWidth":
            w = to_int(v)
        elif k.startswith("File:") and tag_name(k) == "ImageHeight":
            h = to_int(v)
    if w is not None and h is not None:
        return [w, h]
    try:
        from PIL import Image
        with Image.open(file_path) as im:
            return [int(im.width), int(im.height)]
    except Exception:
        return None


def analyze_metadata(data, file_path, show_location=False):
    # Camera group
    make = find_first(data, ["Make"])
    model = find_first(data, ["Model"])
    focal_length = to_float(find_first(data, ["FocalLength"]))
    focal_length_35mm = to_float(
        find_first(data, ["FocalLengthIn35mmFormat", "FocalLengthIn35mmFilm", "FocalLength35efl"])
    )
    digital_zoom = to_float(find_first(data, ["DigitalZoomRatio", "DigitalZoom"]))
    orientation = find_first(data, ["Orientation"])

    actual_dims = get_actual_dimensions(data, file_path)
    rec_w = to_int(find_first(data, ["ExifImageWidth", "PixelXDimension"]))
    rec_h = to_int(find_first(data, ["ExifImageHeight", "PixelYDimension"]))
    recorded_dims = [rec_w, rec_h] if (rec_w is not None and rec_h is not None) else None

    # History group
    software_raw = find_all(data, ["Software", "CreatorTool", "ProcessingSoftware", "HistorySoftwareAgent"])
    software_list = []
    for _, v in software_raw.items():
        vals = v if isinstance(v, list) else [v]
        for item in vals:
            s = str(item).strip()
            if s and s not in software_list:
                software_list.append(s)

    create_date = find_first(data, ["DateTimeOriginal", "CreateDate", "DateCreated"])
    modify_date = find_first(data, ["ModifyDate", "MetadataDate"])
    date_mismatch = bool(create_date and modify_date and str(create_date) != str(modify_date))

    xmp_history_tags = {}
    for k, v in data.items():
        if k.startswith("XMP") and "history" in tag_name(k).lower():
            xmp_history_tags[k] = v

    dimension_mismatch = False
    if actual_dims and recorded_dims:
        dimension_mismatch = (
            sorted(actual_dims) != sorted(recorded_dims)
        )

    # Privacy scan: never emit GPS coordinates or serial numbers by default.
    gps_raw = {}
    serial_found = False
    for k, v in data.items():
        if v is None or v == "":
            continue
        if GPS_KEY_RE.search(k):
            gps_raw[k] = v
        if SERIAL_KEY_RE.search(tag_name(k)):
            serial_found = True

    location_present = bool(gps_raw)
    location_data = None
    if show_location and location_present:
        lat = find_first(gps_raw, ["GPSLatitude"])
        lon = find_first(gps_raw, ["GPSLongitude"])
        alt = find_first(gps_raw, ["GPSAltitude"])
        pos = find_first(gps_raw, ["GPSPosition"])
        location_data = {
            k: v
            for k, v in (
                ("latitude", lat),
                ("longitude", lon),
                ("altitude", alt),
                ("position", pos),
            )
            if v is not None
        }

    # Missing expected fields
    present_map = {
        "make": make,
        "model": model,
        "focal_length": focal_length,
        "focal_length_35mm": focal_length_35mm,
        "orientation": orientation,
        "create_date": create_date,
        "modify_date": modify_date,
        "software": software_list or None,
    }
    missing = [label for key, label in EXPECTED_FIELDS if not present_map.get(key)]

    assumptions = [
        "metadata can be edited; findings reflect what is recorded, never proven",
        "missing metadata is normal after social apps, screenshots, and messaging, and is not evidence of editing",
        "an editing-software tag means the file passed through that software, not that the content was faked",
        "never use location data to find or identify a private person",
    ]
    warnings = []
    if focal_length_35mm is not None and 0 < focal_length_35mm < 28.0:
        warnings.append(
            f"recorded 35 mm equivalent focal length is {focal_length_35mm:g} mm (< 28 mm); "
            "wide-angle distortion affects measurements, especially near edges"
        )
    if software_list:
        warnings.append(
            f"recorded software tag(s): {', '.join(software_list)} "
            "(means the file passed through that software, not that content was faked)"
        )
    if date_mismatch:
        warnings.append(f"recorded create date ({create_date}) differs from modify date ({modify_date})")
    if dimension_mismatch:
        warnings.append(
            f"recorded EXIF dimensions ({recorded_dims[0]}x{recorded_dims[1]}) differ from "
            f"actual dimensions ({actual_dims[0]}x{actual_dims[1]})"
        )
    if xmp_history_tags:
        warnings.append("recorded XMP edit history is present")

    camera = {
        "make": make,
        "model": model,
        "focal_length_mm": focal_length,
        "focal_length_35mm_mm": focal_length_35mm,
        "digital_zoom": digital_zoom,
        "actual_dimensions": actual_dims,
        "recorded_dimensions": recorded_dims,
        "orientation": orientation,
    }
    history = {
        "software": software_list,
        "create_date": create_date,
        "modify_date": modify_date,
        "date_mismatch": date_mismatch,
        "xmp_edit_history_present": bool(xmp_history_tags),
        "xmp_edit_history_fields": sorted(xmp_history_tags.keys()),
        "dimension_mismatch": dimension_mismatch,
    }
    privacy = {
        "location_present": location_present,
        "serial_numbers_present": serial_found,
        "serial_numbers_redacted": serial_found,
    }
    if show_location and location_present:
        privacy["location"] = location_data

    return {
        "schema": 1,
        "method": "forensics",
        "estimate": None,
        "low": None,
        "high": None,
        "unit": None,
        "claim": None,
        "verdict": None,
        "file": str(file_path),
        "camera": camera,
        "history": history,
        "missing": missing,
        "privacy": privacy,
        "assumptions": assumptions,
        "warnings": warnings,
    }


def print_report(res):
    cam = res["camera"]
    hist = res["history"]
    priv = res["privacy"]

    print(f"File: {res['file']} (recorded metadata only; not proof)")
    print("Camera:")
    print(f"  make/model:       {cam['make'] or 'not recorded'} / {cam['model'] or 'not recorded'}")
    print(f"  focal length:     {cam['focal_length_mm']} mm  (35 mm eq: {cam['focal_length_35mm_mm']} mm)")
    print(f"  digital zoom:     {cam['digital_zoom']}")
    print(f"  dimensions:       actual={cam['actual_dimensions']}  recorded={cam['recorded_dimensions']}")
    print(f"  orientation:      {cam['orientation']}")

    print("History:")
    print(f"  software:         {', '.join(hist['software']) if hist['software'] else 'none recorded'}")
    print(f"  create date:      {hist['create_date'] or 'not recorded'}")
    print(f"  modify date:      {hist['modify_date'] or 'not recorded'}")
    print(f"  xmp edit history: {'recorded' if hist['xmp_edit_history_present'] else 'none recorded'}")
    print(f"  dim mismatch:     {hist['dimension_mismatch']}")

    print("Missing:")
    print(f"  {', '.join(res['missing']) if res['missing'] else 'none'}")

    print("Privacy:")
    if priv["location_present"]:
        if "location" in priv:
            print(f"  location:         present (own file): {priv['location']}")
        else:
            print("  location:         location data is present (hidden; pass --show-location for your own files)")
    else:
        print("  location:         none recorded")
    if priv["serial_numbers_present"]:
        print("  serial numbers:   recorded (redacted)")

    for w_msg in res["warnings"]:
        print(f"Warning: {w_msg}")


def main():
    p = argparse.ArgumentParser(description="Report recorded file metadata without overclaiming.")
    p.add_argument("file", help="Path to image or media file (use '-- -name.jpg' if name starts with '-').")
    p.add_argument("--json", action="store_true", help="Emit JSON output.")
    p.add_argument("--show-location", action="store_true", help="Show recorded GPS coordinates for your own files.")
    a = p.parse_args()

    file_path = Path(a.file)
    if not file_path.is_file():
        die(f"File not found: {file_path}", code=2)

    data = run_exiftool(file_path)
    res = analyze_metadata(data, file_path, show_location=a.show_location)
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print_report(res)


if __name__ == "__main__":
    main()
