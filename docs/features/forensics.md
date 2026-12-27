# Metadata Forensics (`forensics.py`)

Source: [`claim-detective/scripts/forensics.py`](../../claim-detective/scripts/forensics.py) · Tests: [`tests/test_forensics.py`](../../claim-detective/tests/test_forensics.py), [`tests/safety/test_safety_guards.py`](../../claim-detective/tests/safety/test_safety_guards.py).

`forensics.py` wraps ExifTool (`exiftool -j -G1 -n -- <abs_path>`) to report recorded camera, software/history, orientation, and missing metadata fields without overclaiming what metadata can prove.

## Dependencies

- `exiftool` (`libimage-exiftool-perl` on Debian/Ubuntu)

## Usage

```bash
# Default: GPS coordinates and serial numbers are redacted
python3 claim-detective/scripts/forensics.py photo.jpg --json

# Leading '-' filename
python3 claim-detective/scripts/forensics.py -- -photo.jpg --json

# Only for your own files when you intentionally want recorded GPS coordinates
python3 claim-detective/scripts/forensics.py my_photo.jpg --show-location --json
```

## Privacy & safety guarantees

- **Default redaction:** GPS latitude/longitude/altitude and camera/lens serial numbers are stripped from default output. Tested directly against synthetic JPEG files tagged with GPS + serials via `exiftool`.
- **Argument-injection safety:** always passes `--` before the resolved absolute file path when invoking ExifTool.
- **No editing verdict:** missing EXIF tags are normal after screenshots, messaging apps, and social media re-encoding. Software tags indicate a file passed through software — never a fake/real probability.

## Exit codes

- `0`: metadata inspected and reported.
- `2`: missing file, missing ExifTool, or ExifTool failure (short stderr message, no traceback).
