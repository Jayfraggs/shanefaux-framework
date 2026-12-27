# Auto-Detection (`detect.py` & `setup_models.py`)

Sources: [`claim-detective/scripts/detect.py`](../../claim-detective/scripts/detect.py), [`claim-detective/scripts/setup_models.py`](../../claim-detective/scripts/setup_models.py) · Tests: [`tests/test_detect.py`](../../claim-detective/tests/test_detect.py).

Optional offline AI helpers that **assist, never decide**. Core tools never import AI packages.

## Approved Apache-2.0 models

`setup_models.py` is the **sole network-capable script** in the repository. It downloads pinned Apache-2.0 weights only after interactive confirmation (or `--yes`) and records SHA-256 checksums in `models.lock`:

- `sam2.1-small` (`facebook/sam2.1-hiera-small`, ~185 MB) — click/box segmentation
- `da3metric-large` (`depth-anything/DA3METRIC-LARGE`, ~1350 MB) — metric depth distance check (`metric_depth = focal_px * net_output / 300`)
- `dav2-small` (`depth-anything/Depth-Anything-V2-Small-hf`, ~99 MB) — lightweight relative depth ordering

```bash
python3 -m pip install -r claim-detective/requirements-ai.txt
python3 claim-detective/scripts/setup_models.py --list
python3 claim-detective/scripts/setup_models.py --dry-run
```

## `detect.py` subcommands

### `segment`
Proposes a mask and candidate `top`/`base` pixel points marked `"source": "auto"` from user clicks or a box.

```bash
python3 claim-detective/scripts/detect.py segment \
  --image photo.jpg --point 400,300 --out prop.json --preview prop.png --json
```

### `depth`
Checks relative or metric distance differences between two image points to warn against using `plane`. It **never** outputs a target height verdict.

```bash
python3 claim-detective/scripts/detect.py depth \
  --image photo.jpg --points "200,400 600,400" --focal-px 1000 \
  --mode metric --out depth.json --preview depth.png --json
```

### `confirm`
Human-review step that writes zoomed-crop confirmation previews and marks accepted/moved points confirmed.

```bash
python3 claim-detective/scripts/detect.py confirm prop.json \
  --set base=400,680 --out confirmed.json --preview confirm.png --json
```

## Safety rules

- **Confirmation gate:** passing unconfirmed `"source": "auto"` points to `measure.py` or `rectify.py` forces `verdict` to `CANT_TELL` with warning `"unconfirmed points"`.
- **Human-only confirm:** agents must never invoke `detect.py confirm` on the user's behalf.
- **Scope limits:** segment only what the user explicitly clicks — no face recognition, identification, batch processing of people, or body analysis of minors.
