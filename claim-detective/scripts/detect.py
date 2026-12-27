#!/usr/bin/env python3
"""Offline auto-detection helper for claim-detective (assist, never decide).

Privacy rules:
- Segment only what the user explicitly clicks or boxes.
- No face recognition, identification, or batch processing of people.
- No body analysis of minors.

Core rule:
- Every auto-proposed point carries "source": "auto".
- Unconfirmed ("auto") points MUST force verdict to CANT_TELL downstream.
- Only human input marks points confirmed via `detect.py confirm`.
"""

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_MODELS_DIR = BASE_DIR / "models"
DEFAULT_LOCK = BASE_DIR / "models.lock"

SETUP_HINT = (
    "Run `python3 scripts/setup_models.py` (after installing "
    "`pip install -r requirements-ai.txt`) to download verified Apache-2.0 weights."
)


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def parse_point(s):
    parts = s.split(",")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError(f"expected x,y pair, got {s!r}")
    try:
        x, y = float(parts[0]), float(parts[1])
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid coordinates {s!r}") from exc
    if not (math.isfinite(x) and math.isfinite(y)):
        raise argparse.ArgumentTypeError(f"non-finite coordinates {s!r}")
    return (x, y)


def parse_box(s):
    parts = s.split(",")
    if len(parts) != 4:
        raise argparse.ArgumentTypeError(f"expected x1,y1,x2,y2 box, got {s!r}")
    try:
        x1, y1, x2, y2 = (float(v) for v in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid box {s!r}") from exc
    if not all(math.isfinite(v) for v in (x1, y1, x2, y2)) or x2 <= x1 or y2 <= y1:
        raise argparse.ArgumentTypeError(f"box must satisfy x2 > x1 and y2 > y1, got {s!r}")
    return (x1, y1, x2, y2)


def parse_points_list(s):
    pts = []
    for tok in s.strip().split():
        pts.append(parse_point(tok))
    if len(pts) < 2:
        raise argparse.ArgumentTypeError("provide at least two 'x,y' points")
    return pts


def parse_set_arg(s):
    if "=" not in s:
        raise argparse.ArgumentTypeError(f"expected name=x,y, got {s!r}")
    name, coord = s.split("=", 1)
    name = name.strip()
    if not name:
        raise argparse.ArgumentTypeError(f"missing point name in {s!r}")
    return (name, parse_point(coord))


def keep_click_component(mask, click_xy):
    """Return binary uint8 mask containing only the connected component around click_xy."""
    bin_mask = (np.asarray(mask) > 0).astype(np.uint8)
    h, w = bin_mask.shape[:2]
    if not np.any(bin_mask):
        return bin_mask

    import cv2

    num_labels, labels = cv2.connectedComponents(bin_mask, connectivity=8)
    cx = max(0, min(w - 1, int(round(click_xy[0]))))
    cy = max(0, min(h - 1, int(round(click_xy[1]))))
    target_label = int(labels[cy, cx])

    if target_label == 0:
        # Check small 5 px neighborhood if click landed right on mask edge.
        r = 5
        patch = labels[max(0, cy - r) : min(h, cy + r + 1), max(0, cx - r) : min(w, cx + r + 1)]
        nonzero = patch[patch > 0]
        if nonzero.size == 0:
            return np.zeros_like(bin_mask)
        vals, counts = np.unique(nonzero, return_counts=True)
        target_label = int(vals[np.argmax(counts)])

    return (labels == target_label).astype(np.uint8)


def extract_top_base(mask):
    """Extract top/base points using median x of the topmost/lowest 3 occupied rows."""
    ys, xs = np.where(mask > 0)
    if ys.size == 0:
        return None
    h, w = mask.shape[:2]
    y_min = int(ys.min())
    y_max = int(ys.max())
    x_min = int(xs.min())
    x_max = int(xs.max())

    unique_ys = np.unique(ys)
    top_rows = unique_ys[:3]
    base_rows = unique_ys[-3:]

    top_xs = xs[np.isin(ys, top_rows)]
    base_xs = xs[np.isin(ys, base_rows)]
    top_pt = [float(np.median(top_xs)), float(y_min)]
    base_pt = [float(np.median(base_xs)), float(y_max)]

    touches_edge = bool(y_min == 0 or y_max == h - 1 or x_min == 0 or x_max == w - 1)
    height_px = float(y_max - y_min)

    # Heuristic for occluded / flat-cut base: bottom row span >= 92% of overall mask width
    # when height is non-trivial, or touching bottom edge.
    full_width = max(1, x_max - x_min + 1)
    bottom_row_width = int(np.count_nonzero(mask[y_max, :]))
    base_occluded = bool(y_max == h - 1 or (height_px >= 40 and bottom_row_width >= 0.92 * full_width))

    return {
        "top": top_pt,
        "base": base_pt,
        "height_px": height_px,
        "area_px": int(ys.size),
        "bbox": [x_min, y_min, x_max, y_max],
        "touches_edge": touches_edge,
        "base_occluded": base_occluded,
    }


def analyze_candidates(raw_candidates, primary_click):
    """Process up to 3 candidate masks with scores, point extraction, warnings, and spread."""
    if not raw_candidates:
        raise ValueError("segmentation backend returned no candidate masks")

    ordered = sorted(raw_candidates, key=lambda c: float(c["score"]), reverse=True)[:3]
    candidates = []
    warnings = []

    for idx, item in enumerate(ordered):
        comp = keep_click_component(item["mask"], primary_click)
        info = extract_top_base(comp)
        if info is None:
            continue
        cand_warnings = []
        if info["touches_edge"]:
            cand_warnings.append("mask touches frame edge (object may be cut off)")
        if info["base_occluded"]:
            cand_warnings.append("base looks occluded or flat-cut; verify floor contact manually")
        if info["height_px"] < 50.0:
            cand_warnings.append(f"height under 50 px ({info['height_px']:.1f} px); low precision")
        candidates.append(
            {
                "index": idx,
                "score": float(item["score"]),
                "mask": comp,
                **info,
                "warnings": cand_warnings,
            }
        )

    if not candidates:
        raise ValueError("all candidate masks are empty or disconnected from the click point")

    # Compute spread across valid candidates for uncertainty propagation.
    top_xs = [c["top"][0] for c in candidates]
    top_ys = [c["top"][1] for c in candidates]
    base_xs = [c["base"][0] for c in candidates]
    base_ys = [c["base"][1] for c in candidates]
    spread = max(
        max(top_xs) - min(top_xs),
        max(top_ys) - min(top_ys),
        max(base_xs) - min(base_xs),
        max(base_ys) - min(base_ys),
    )
    suggested_err_px = float(max(3.0, spread))

    heights = [c["height_px"] for c in candidates]
    if len(heights) >= 2 and min(heights) > 0:
        disagree_pct = (max(heights) - min(heights)) / float(np.median(heights)) * 100.0
        if disagree_pct > 3.0:
            warnings.append(f"candidates disagree on height by {disagree_pct:.1f}% (> 3%)")

    primary = candidates[0]
    for w in primary["warnings"]:
        if w not in warnings:
            warnings.append(w)

    warnings.append("check top point: hair, hat, or raised arm can bias height")
    warnings.append("mask edge is not a floor contact; confirm base before using depth method")
    return candidates, primary, spread, suggested_err_px, warnings


def estimate_focal_px_from_exif(image_path, img_w, img_h):
    """Derive focal length in pixels from 35mm-equivalent EXIF using actual diagonal."""
    try:
        im = Image.open(image_path)
        exif = im.getexif()
        if not exif:
            return None
        try:
            exif_ifd = exif.get_ifd(0x8769)
        except Exception:
            exif_ifd = {}
        fl_35 = exif_ifd.get(41989) or exif.get(41989)
        if fl_35 is None:
            return None
        f35 = float(fl_35)
        if f35 <= 0:
            return None
        diag_px = math.hypot(img_w, img_h)
        diag_35 = math.hypot(36.0, 24.0)
        return f35 * diag_px / diag_35
    except Exception:
        return None


def sample_patch_median(depth_map, pt, radius=5):
    h, w = depth_map.shape[:2]
    cx = max(0, min(w - 1, int(round(pt[0]))))
    cy = max(0, min(h - 1, int(round(pt[1]))))
    patch = depth_map[max(0, cy - radius) : min(h, cy + radius + 1), max(0, cx - radius) : min(w, cx + radius + 1)]
    finite = patch[np.isfinite(patch)]
    if finite.size == 0:
        raise ValueError(f"depth map has no finite values near ({pt[0]}, {pt[1]})")
    return float(np.median(finite))


def check_local_model_dir(model_key, models_dir, lock_path):
    """Verify local offline weights exist; exit 2 with setup instructions if missing."""
    target = Path(models_dir) / model_key
    if not target.is_dir() or not any(target.iterdir()):
        die(f"Model weights for {model_key!r} not found in {target}.\n{SETUP_HINT}", code=2)
    return target


def load_sam2_backend(models_dir, lock_path):
    model_dir = check_local_model_dir("sam2.1-small", models_dir, lock_path)
    try:
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        import torch
        from transformers import Sam2Model, Sam2Processor
    except ImportError:
        die(f"Optional AI packages are not installed.\n{SETUP_HINT}", code=2)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    processor = Sam2Processor.from_pretrained(str(model_dir), local_files_only=True)
    model = Sam2Model.from_pretrained(str(model_dir), local_files_only=True).to(device)
    model.eval()

    def predict(image_rgb, pos_points, neg_points, box):
        input_points = [[pos_points + neg_points]] if (pos_points or neg_points) else None
        input_labels = [[[1] * len(pos_points) + [0] * len(neg_points)]] if input_points else None
        input_boxes = [[list(box)]] if box else None
        inputs = processor(
            images=image_rgb,
            input_points=input_points,
            input_labels=input_labels,
            input_boxes=input_boxes,
            return_tensors="pt",
        ).to(device)
        with torch.inference_mode():
            outputs = model(**inputs, multimask_output=True)
        masks = processor.post_process_masks(
            outputs.pred_masks.cpu(),
            inputs["original_sizes"],
        )[0]
        scores = outputs.iou_scores.cpu().numpy().reshape(-1)
        out = []
        arr = masks.numpy()
        if arr.ndim == 4:
            arr = arr[0]
        for i in range(min(3, arr.shape[0])):
            out.append({"mask": (arr[i] > 0).astype(np.uint8), "score": float(scores[i])})
        return out

    return predict, "sam2.1-small", device


def load_depth_backend(mode, models_dir, lock_path):
    key = "da3metric-large" if mode == "metric" else "dav2-small"
    model_dir = check_local_model_dir(key, models_dir, lock_path)
    try:
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        import torch
        from transformers import AutoImageProcessor, AutoModelForDepthEstimation
    except ImportError:
        die(f"Optional AI packages are not installed.\n{SETUP_HINT}", code=2)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    processor = AutoImageProcessor.from_pretrained(str(model_dir), local_files_only=True)
    model = AutoModelForDepthEstimation.from_pretrained(str(model_dir), local_files_only=True).to(device)
    model.eval()

    def predict(image_rgb):
        inputs = processor(images=image_rgb, return_tensors="pt").to(device)
        with torch.inference_mode():
            outputs = model(**inputs)
        pred = outputs.predicted_depth
        resized = (
            torch.nn.functional.interpolate(
                pred.unsqueeze(1),
                size=(image_rgb.height, image_rgb.width),
                mode="bicubic",
                align_corners=False,
            )
            .squeeze()
            .cpu()
            .numpy()
            .astype(np.float64)
        )
        return resized

    return predict, key, device


def draw_crosshair(draw, pt, color, inner=4, outer=12, width=2):
    x, y = pt
    for p1, p2 in (
        ((x - outer, y), (x - inner, y)),
        ((x + inner, y), (x + outer, y)),
        ((x, y - outer), (x, y - inner)),
        ((x, y + inner), (x, y + outer)),
    ):
        draw.line([p1, p2], fill=(0, 0, 0), width=width + 2)
    for p1, p2 in (
        ((x - outer, y), (x - inner, y)),
        ((x + inner, y), (x + outer, y)),
        ((x, y - outer), (x, y - inner)),
        ((x, y + inner), (x, y + outer)),
    ):
        draw.line([p1, p2], fill=color, width=width)


def save_segment_preview(image_rgb, candidates, out_path):
    base = np.asarray(image_rgb, dtype=np.float32).copy()
    colors = [(0, 229, 255), (255, 214, 0), (255, 110, 64)]
    for i, c in enumerate(reversed(candidates)):
        col = colors[(len(candidates) - 1 - i) % len(colors)]
        m = c["mask"] > 0
        base[m] = base[m] * 0.65 + np.array(col, dtype=np.float32) * 0.35
    vis = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), mode="RGB")
    draw = ImageDraw.Draw(vis)
    for i, c in enumerate(candidates):
        col = colors[i % len(colors)]
        draw_crosshair(draw, c["top"], col)
        draw_crosshair(draw, c["base"], col)
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    vis.save(out_path, format="PNG")


def save_depth_preview(depth_map, points, labels, out_path):
    finite = depth_map[np.isfinite(depth_map)]
    if finite.size == 0:
        norm = np.zeros_like(depth_map, dtype=np.uint8)
    else:
        lo, hi = float(np.percentile(finite, 2)), float(np.percentile(finite, 98))
        span = max(hi - lo, 1e-6)
        norm = np.clip((depth_map - lo) / span * 255.0, 0, 255).astype(np.uint8)
    import cv2

    heat_bgr = cv2.applyColorMap(norm, cv2.COLORMAP_INFERNO)
    heat_rgb = cv2.cvtColor(heat_bgr, cv2.COLOR_BGR2RGB)
    vis = Image.fromarray(heat_rgb, mode="RGB")
    draw = ImageDraw.Draw(vis)
    for pt, lab in zip(points, labels):
        x, y = pt
        draw.rectangle((x - 5, y - 5, x + 5, y + 5), outline=(0, 255, 255), width=2)
        draw.text((x + 8, y - 8), lab, fill=(255, 255, 255))
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    vis.save(out_path, format="PNG")


def save_confirm_preview(image_path, points_dict, out_path, crop_radius=45, zoom=4):
    """Render side-by-side zoomed crops around each point so the user can verify pixels."""
    im = Image.open(image_path).convert("RGB")
    items = list(points_dict.items())
    if not items:
        return
    tile = crop_radius * 2 * zoom
    header = 34
    pad = 12
    canvas_w = len(items) * tile + (len(items) + 1) * pad
    canvas_h = tile + header + 2 * pad
    canvas = Image.new("RGB", (canvas_w, canvas_h), (17, 19, 24))
    draw = ImageDraw.Draw(canvas)

    for idx, (name, info) in enumerate(items):
        px, py = info["xy"]
        src_name = info["source"]
        x0 = max(0, int(round(px)) - crop_radius)
        y0 = max(0, int(round(py)) - crop_radius)
        x1 = min(im.width, int(round(px)) + crop_radius)
        y1 = min(im.height, int(round(py)) + crop_radius)
        patch = Image.new("RGB", (crop_radius * 2, crop_radius * 2), (10, 11, 14))
        crop = im.crop((x0, y0, x1, y1))
        paste_x = x0 - (int(round(px)) - crop_radius)
        paste_y = y0 - (int(round(py)) - crop_radius)
        patch.paste(crop, (paste_x, paste_y))
        zoomed = patch.resize((tile, tile), Image.Resampling.NEAREST)

        tx = pad + idx * (tile + pad)
        ty = pad + header
        canvas.paste(zoomed, (tx, ty))
        col = (255, 214, 0) if src_name == "moved" else (22, 163, 74) if src_name == "confirmed" else (0, 229, 255)
        draw.text((tx, pad), f"{name} [{src_name}] ({px:.1f},{py:.1f})", fill=col)
        draw_crosshair(draw, (tx + tile / 2.0, ty + tile / 2.0), col, inner=6, outer=24, width=2)

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG")


def run_segment(image_path, pos_points, neg_points, box, predict_fn, model_name, device, preview_path=None):
    im = Image.open(image_path).convert("RGB")
    t0 = time.perf_counter()
    raw_cands = predict_fn(im, pos_points, neg_points, box)
    runtime_s = time.perf_counter() - t0

    primary_click = pos_points[0] if pos_points else ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)
    candidates, primary, spread, suggested_err, warnings = analyze_candidates(raw_cands, primary_click)

    if preview_path:
        save_segment_preview(im, candidates, preview_path)

    cand_json = [
        {
            "index": c["index"],
            "score": c["score"],
            "top": c["top"],
            "base": c["base"],
            "height_px": c["height_px"],
            "area_px": c["area_px"],
            "bbox": c["bbox"],
            "touches_edge": c["touches_edge"],
            "base_occluded": c["base_occluded"],
            "warnings": c["warnings"],
        }
        for c in candidates
    ]

    return {
        "schema": 1,
        "method": "detect-segment",
        "model": model_name,
        "device": device,
        "runtime_s": round(runtime_s, 4),
        "image": str(image_path),
        "image_size": [im.width, im.height],
        "confirmation_required": True,
        "verdict": "CANT_TELL",
        "estimate": None,
        "low": None,
        "high": None,
        "unit": "px",
        "claim": None,
        "points": {
            "top": {"xy": primary["top"], "source": "auto"},
            "base": {"xy": primary["base"], "source": "auto"},
        },
        "suggested_err_px": suggested_err,
        "candidate_spread_px": float(spread),
        "candidates": cand_json,
        "assumptions": [
            "auto-proposed points are unconfirmed until reviewed with detect.py confirm",
            "only the connected component containing the click point is retained",
        ],
        "warnings": ["unconfirmed points", *warnings],
        "preview": str(preview_path) if preview_path else None,
    }


def run_depth_check(image_path, points, mode, focal_px, predict_fn, model_name, device, preview_path=None):
    im = Image.open(image_path).convert("RGB")
    t0 = time.perf_counter()
    depth_map = predict_fn(im)
    runtime_s = time.perf_counter() - t0

    raw_vals = [sample_patch_median(depth_map, pt) for pt in points]
    warnings = []
    assumptions = [
        "monocular depth is for distance-difference warning only; it never produces the target height",
        "a small depth difference does not prove objects are at the same distance",
        "depth is sampled as the median over an 11x11 interior patch, not a single pixel",
    ]

    effective_mode = mode
    resolved_focal = focal_px
    if mode == "metric":
        if resolved_focal is None:
            resolved_focal = estimate_focal_px_from_exif(image_path, im.width, im.height)
        if resolved_focal is None or resolved_focal <= 0:
            effective_mode = "relative-fallback"
            warnings.append(
                "no focal length provided or found in EXIF; metric metres withheld (reporting ordering only)"
            )

    distances_m = None
    ordering = []
    if effective_mode == "metric":
        # Verified against ByteDance-Seed Depth Anything 3 README: metres = focal_px * net_output / 300.
        distances_m = [resolved_focal * v / 300.0 for v in raw_vals]
        p0, p1 = distances_m[0], distances_m[1]
        max_d = max(abs(p0), abs(p1), 1e-9)
        diff_pct = abs(p1 - p0) / max_d * 100.0
        if diff_pct > 10.0:
            warnings.append(
                f"metric distances differ by {diff_pct:.1f}% (> 10%); plane method is unreliable — use depth or rectify"
            )
        labels = [f"{d:.2f}m" for d in distances_m]
        for i, d in enumerate(distances_m):
            ordering.append({"point": list(points[i]), "distance_m": d})
    else:
        assumptions.append(
            "relative outputs may be disparity and are not ratio-safe; use only for nearer/farther ordering"
        )
        # For DA V2 disparity (larger = nearer), report qualitative ordering without ratios or metres.
        min_v, max_v = min(raw_vals), max(raw_vals)
        for i, v in enumerate(raw_vals):
            if max_v - min_v < 1e-6:
                rel = "similar"
            elif v == max_v:
                rel = "higher_raw (check model sign: disparity=nearer)"
            elif v == min_v:
                rel = "lower_raw (check model sign: disparity=farther)"
            else:
                rel = "middle"
            ordering.append({"point": list(points[i]), "raw": v, "order": rel})
        labels = [f"p{i}: {o['order'].split()[0]}" for i, o in enumerate(ordering)]

    if preview_path:
        save_depth_preview(depth_map, points, labels, preview_path)

    return {
        "schema": 1,
        "method": "detect-depth",
        "model": model_name,
        "device": device,
        "runtime_s": round(runtime_s, 4),
        "mode": effective_mode,
        "focal_px": resolved_focal,
        "image": str(image_path),
        "estimate": None,
        "low": None,
        "high": None,
        "unit": "m" if effective_mode == "metric" else "relative",
        "claim": None,
        "verdict": None,
        "distances_m": distances_m,
        "points_depth": ordering,
        "assumptions": assumptions,
        "warnings": warnings,
        "preview": str(preview_path) if preview_path else None,
    }


def cmd_segment(a):
    img_path = Path(a.image)
    if not img_path.is_file():
        die(f"Image not found: {img_path}")
    if not a.point and not a.box:
        die("Provide at least one --point or a --box")
    predict_fn, model_name, device = load_sam2_backend(a.models_dir, a.lock)
    res = run_segment(
        img_path,
        pos_points=a.point or [],
        neg_points=a.neg or [],
        box=a.box,
        predict_fn=predict_fn,
        model_name=model_name,
        device=device,
        preview_path=a.preview,
    )
    out_path = Path(a.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(res, indent=2)
        if a.json
        else f"Proposed points saved to {out_path} (unconfirmed; runtime {res['runtime_s']}s on {device})"
    )


def cmd_depth(a):
    img_path = Path(a.image)
    if not img_path.is_file():
        die(f"Image not found: {img_path}")
    predict_fn, model_name, device = load_depth_backend(a.mode, a.models_dir, a.lock)
    res = run_depth_check(
        img_path,
        points=a.points,
        mode=a.mode,
        focal_px=a.focal_px,
        predict_fn=predict_fn,
        model_name=model_name,
        device=device,
        preview_path=a.preview,
    )
    out_path = Path(a.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(res, indent=2)
        if a.json
        else f"Depth check saved to {out_path} (mode={res['mode']}, runtime {res['runtime_s']}s on {device})"
    )


def cmd_confirm(a):
    prop_path = Path(a.proposal)
    if not prop_path.is_file():
        die(f"Proposal JSON not found: {prop_path}")
    try:
        prop = json.loads(prop_path.read_text(encoding="utf-8"))
        pts = dict(prop["points"])
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        die(f"Invalid proposal JSON: {exc}")

    overrides = dict(a.set or [])
    confirmed_pts = {}
    for name, info in pts.items():
        if name in overrides:
            confirmed_pts[name] = {"xy": list(overrides[name]), "source": "moved"}
        else:
            xy = info["xy"] if isinstance(info, dict) else list(info)
            confirmed_pts[name] = {"xy": list(xy), "source": "confirmed"}
    for name, xy in overrides.items():
        if name not in confirmed_pts:
            confirmed_pts[name] = {"xy": list(xy), "source": "moved"}

    out_path = Path(a.out)
    preview_path = Path(a.preview) if a.preview else out_path.with_name(f"{out_path.stem}_confirm.png")
    img_path = Path(prop.get("image", ""))
    if img_path.is_file():
        save_confirm_preview(img_path, confirmed_pts, preview_path)
    else:
        preview_path = None

    out = {
        **prop,
        "method": "detect-confirmed",
        "confirmation_required": False,
        "points": confirmed_pts,
        "point_sources": {k: v["source"] for k, v in confirmed_pts.items()},
        "warnings": [w for w in prop.get("warnings", []) if w != "unconfirmed points"],
        "confirm_preview": str(preview_path) if preview_path else None,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2) if a.json else f"Confirmed points saved to {out_path}")


def main():
    p = argparse.ArgumentParser(description="Offline auto-detection helper (assist, never decide).")
    s = p.add_subparsers(dest="cmd", required=True)

    ps = s.add_parser("segment", help="Propose top/base points from click or box prompt.")
    ps.add_argument("--image", required=True)
    ps.add_argument("--point", type=parse_point, action="append", help="Positive click x,y (repeatable).")
    ps.add_argument("--neg", type=parse_point, action="append", help="Negative click x,y (repeatable).")
    ps.add_argument("--box", type=parse_box, help="Bounding box x1,y1,x2,y2.")
    ps.add_argument("--out", required=True)
    ps.add_argument("--preview", help="Write overlay preview PNG.")
    ps.add_argument("--models-dir", default=str(DEFAULT_MODELS_DIR))
    ps.add_argument("--lock", default=str(DEFAULT_LOCK))
    ps.add_argument("--json", action="store_true")

    pd = s.add_parser("depth", help="Check relative/metric distance difference to warn against plane method.")
    pd.add_argument("--image", required=True)
    pd.add_argument("--points", type=parse_points_list, required=True, help="Space-separated 'x,y x,y' points.")
    pd.add_argument("--focal-px", type=float)
    pd.add_argument("--mode", choices=("metric", "relative"), default="metric")
    pd.add_argument("--out", required=True)
    pd.add_argument("--preview", help="Write depth preview PNG.")
    pd.add_argument("--models-dir", default=str(DEFAULT_MODELS_DIR))
    pd.add_argument("--lock", default=str(DEFAULT_LOCK))
    pd.add_argument("--json", action="store_true")

    pc = s.add_parser("confirm", help="Mark proposed points confirmed/moved (human input only).")
    pc.add_argument("proposal")
    pc.add_argument("--set", type=parse_set_arg, action="append", help="Override point, e.g. --set top=100,50.")
    pc.add_argument("--out", required=True)
    pc.add_argument("--preview", help="Write zoomed-crop confirmation preview PNG.")
    pc.add_argument("--json", action="store_true")

    a = p.parse_args()
    if a.cmd == "segment":
        cmd_segment(a)
    elif a.cmd == "depth":
        cmd_depth(a)
    else:
        cmd_confirm(a)


if __name__ == "__main__":
    main()
