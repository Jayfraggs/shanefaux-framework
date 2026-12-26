# Pack 3: file forensics
## Goal
Report what a file's metadata says, without overclaiming. Needs ExifTool; if missing, say how to install it and exit 2.

## `scripts/forensics.py file [--json] [--show-location]`
Run `exiftool -j -G1 -n` via subprocess with an argument list (no shell; safe for names starting with "-").
Report in three groups:
- **Camera:** make, model, focal length, 35 mm equivalent, digital zoom, dimensions, orientation.
- **History:** software tags, create vs modify dates, XMP edit history, mismatch between recorded and actual dimensions.
- **Missing:** which expected fields are absent.

## Interpretation rules
- Missing metadata is normal after social apps, screenshots and messaging. It is not evidence of editing.
- An editing-software tag means the file passed through that software, not that the content was faked.
- Metadata can be edited. Call findings "recorded", never "proven".
- Never output a fake/real score.
- 35 mm equivalent under 28 mm: warn that wide-angle distortion affects measurements, especially near edges.

## Privacy
Never print GPS or serial numbers by default; say only that location data is present. `--show-location` is for my own files. Never use location to find a person.

## Acceptance
- Tests create images with chosen tags using ExifTool: full camera data, stripped, edited-software tag, GPS (assert coordinates and serials never appear in default output), filename "-x.jpg".
- SKILL.md step 2 runs this first and lists warnings in the verdict.
