#!/usr/bin/env python3
"""Multi-frame selection, tracking, confirmation, and shared-error aggregation (Packs 13a & 13b)."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np

POSE_LABELS = ("standing", "mid-stride", "bent", "turning", "unknown")


def _parse_pt(s: str | None) -> tuple[float, float] | None:
    if s is None:
        return None
    parts = s.split(",")
    if len(parts) != 2:
        raise ValueError(f"Expected 'x,y', got {s!r}")
    x, y = float(parts[0]), float(parts[1])
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError(f"Non-finite coordinates: {s!r}")
    return (x, y)


def _laplacian_var(gray: np.ndarray) -> float:
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def _lk_track_point(
    prev_gray: np.ndarray,
    cur_gray: np.ndarray,
    pt: tuple[float, float],
    *,
    fb_thresh: float = 2.0,
) -> tuple[tuple[float, float] | None, float, str | None]:
    """Forward-backward Lucas-Kanade step for one 2D point. Returns (next_pt, fb_err, status_err)."""
    p0 = np.array([[[pt[0], pt[1]]]], dtype=np.float32)
    lk_params = dict(winSize=(15, 15), maxLevel=2, criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03))
    p1, st1, _ = cv2.calcOpticalFlowPyrLK(prev_gray, cur_gray, p0, None, **lk_params)
    if st1 is None or int(st1[0][0]) != 1:
        return None, float("inf"), "lost tracking (forward flow failed)"
    p0r, st2, _ = cv2.calcOpticalFlowPyrLK(cur_gray, prev_gray, p1, None, **lk_params)
    if st2 is None or int(st2[0][0]) != 1:
        return None, float("inf"), "lost tracking (backward flow failed)"
    fb_err = float(np.linalg.norm(p0[0, 0] - p0r[0, 0]))
    nx, ny = float(p1[0, 0, 0]), float(p1[0, 0, 1])
    if fb_err > fb_thresh:
        return None, fb_err, f"lost tracking (fb_err={fb_err:.2f}px > {fb_thresh:.2f}px)"
    return (nx, ny), fb_err, None


def _is_occluded_patch(
    prev_gray: np.ndarray, cur_gray: np.ndarray, pt: tuple[float, float], *, diff_thresh: float = 45.0, radius: int = 8
) -> bool:
    """Detect sudden local appearance change around a tracked point consistent with occlusion."""
    h, w = cur_gray.shape[:2]
    x, y = int(round(pt[0])), int(round(pt[1]))
    if x < 0 or y < 0 or x >= w or y >= h:
        return False
    x0, x1 = max(0, x - radius), min(w, x + radius + 1)
    y0, y1 = max(0, y - radius), min(h, y + radius + 1)
    if x1 <= x0 or y1 <= y0:
        return False
    # Compare mean brightness jump inside the patch
    p_mean = float(np.mean(prev_gray[y0:y1, x0:x1]))
    c_mean = float(np.mean(cur_gray[y0:y1, x0:x1]))
    return abs(c_mean - p_mean) > diff_thresh


def _make_contact_sheet(kept_images: list[tuple[dict, np.ndarray]], out_path: Path) -> Path:
    from PIL import Image, ImageDraw

    if not kept_images:
        im = Image.new("RGB", (480, 120), (17, 19, 24))
        ImageDraw.Draw(im).text((16, 48), "No usable frames selected.", fill=(248, 250, 252))
        im.save(out_path, format="PNG")
        return out_path

    cols = min(4, len(kept_images))
    rows = int(math.ceil(len(kept_images) / cols))
    tw, th = 260, 200
    sheet = Image.new("RGB", (cols * tw, rows * th), (17, 19, 24))
    draw = ImageDraw.Draw(sheet)

    for idx, (meta, bgr) in enumerate(kept_images):
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        src = Image.fromarray(rgb)
        scale = min((tw - 16) / max(1, src.width), (th - 36) / max(1, src.height))
        nw, nh = max(1, int(round(src.width * scale))), max(1, int(round(src.height * scale)))
        thumb = src.resize((nw, nh))
        r, c = divmod(idx, cols)
        ox = c * tw + (tw - nw) // 2
        oy = r * th + 24 + (th - 36 - nh) // 2
        sheet.paste(thumb, (ox, oy))
        draw.text(
            (c * tw + 8, r * th + 6),
            f"f{meta['frame']} t={meta['timestamp']:.2f}s [{meta['pose']}]",
            fill=(241, 245, 249),
        )
        for key, color in (
            ("top", (255, 214, 0)),
            ("base", (255, 214, 0)),
            ("ref_top", (0, 229, 255)),
            ("ref_base", (0, 229, 255)),
        ):
            p = meta.get("points", {}).get(key)
            if p is not None:
                px = ox + p[0] * scale
                py = oy + p[1] * scale
                draw.ellipse([(px - 4, py - 4), (px + 4, py + 4)], outline=color, width=2)

    sheet.save(out_path, format="PNG")
    return out_path


def select_frames(
    clip_path: Path,
    out_dir: Path,
    *,
    every_s: float = 0.2,
    initial_points: dict[str, tuple[float, float]] | None = None,
    blur_thresh: float = 15.0,
    dup_thresh: float = 1.0,
    border_margin_px: float = 12.0,
    fb_thresh: float = 2.0,
    occlusion_diff_thresh: float = 45.0,
) -> dict:
    """Sample clip frames, reject blur/duplicate/cut-off/occluded, track points, and save contact sheet."""
    if not clip_path.is_file():
        raise ValueError(f"Clip not found: {clip_path}")
    if every_s <= 0:
        raise ValueError("--every must be > 0")

    cap = cv2.VideoCapture(str(clip_path))
    if not cap.isOpened():
        raise ValueError(f"Cannot open clip: {clip_path}")

    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    if fps <= 0:
        fps = 30.0
    step_frames = max(1, int(round(every_s * fps)))

    out_dir.mkdir(parents=True, exist_ok=True)
    kept: list[dict] = []
    rejected: list[dict] = []
    kept_imgs: list[tuple[dict, np.ndarray]] = []
    tracking_lost: list[dict] = []

    prev_kept_gray: np.ndarray | None = None
    prev_track_gray: np.ndarray | None = None
    cur_points = dict(initial_points or {})
    # Keep track of which keys are currently alive
    active_keys = set(cur_points.keys())

    frame_idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        t_s = frame_idx / fps
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape[:2]

        # Advance optical flow every decoded frame for accuracy
        step_err: dict[str, str] = {}
        occluded = False
        if prev_track_gray is not None and active_keys:
            for k in list(active_keys):
                nxt, fb_err, err = _lk_track_point(prev_track_gray, gray, cur_points[k], fb_thresh=fb_thresh)
                if err is not None or nxt is None:
                    # Check if patch brightness jumped (occlusion)
                    if _is_occluded_patch(prev_track_gray, gray, cur_points[k], diff_thresh=occlusion_diff_thresh):
                        occluded = True
                        step_err[k] = f"occluded ({err})"
                    else:
                        step_err[k] = err or "lost tracking"
                    tracking_lost.append(
                        {
                            "frame": frame_idx,
                            "timestamp": round(t_s, 4),
                            "point": k,
                            "reason": step_err[k],
                            "fb_err": fb_err if math.isfinite(fb_err) else None,
                        }
                    )
                else:
                    if _is_occluded_patch(prev_track_gray, gray, nxt, diff_thresh=occlusion_diff_thresh):
                        occluded = True
                        step_err[k] = "occluded (sudden local appearance change)"
                    cur_points[k] = nxt
        prev_track_gray = gray

        if frame_idx % step_frames != 0:
            frame_idx += 1
            continue

        reasons: list[str] = []
        sharpness = _laplacian_var(gray)
        if sharpness < blur_thresh:
            reasons.append(f"blurred (laplacian={sharpness:.1f} < {blur_thresh:.1f})")

        if prev_kept_gray is not None:
            mad = float(np.mean(cv2.absdiff(gray, prev_kept_gray)))
            if mad < dup_thresh:
                reasons.append(f"duplicate (mad={mad:.2f} < {dup_thresh:.2f})")

        if occluded:
            reasons.append("occluded")

        # Cut-off check on tracked points
        for k, p in cur_points.items():
            if (
                p[0] < border_margin_px
                or p[0] >= w - border_margin_px
                or p[1] < border_margin_px
                or p[1] >= h - border_margin_px
            ):
                reasons.append(f"cut-off ({k} near or outside frame border)")
        if step_err and not occluded:
            for k, msg in step_err.items():
                reasons.append(f"tracking lost on {k}: {msg}")

        if reasons:
            rejected.append(
                {
                    "frame": frame_idx,
                    "timestamp": round(t_s, 4),
                    "reasons": reasons,
                    "sharpness": round(sharpness, 2),
                }
            )
            frame_idx += 1
            continue

        fname = f"frame_{frame_idx:05d}.png"
        cv2.imwrite(str(out_dir / fname), frame)
        rec = {
            "frame": frame_idx,
            "timestamp": round(t_s, 4),
            "image": fname,
            "sharpness": round(sharpness, 2),
            "points": {k: [round(v[0], 2), round(v[1], 2)] for k, v in cur_points.items()},
            "point_sources": {k: "auto" for k in cur_points},
            "confirmed": False,
            "pose": "unknown",
            "dropped": False,
        }
        kept.append(rec)
        kept_imgs.append((rec, frame))
        prev_kept_gray = gray
        frame_idx += 1

    cap.release()

    sheet_path = out_dir / "contact_sheet.png"
    _make_contact_sheet(kept_imgs, sheet_path)

    manifest = {
        "schema": 1,
        "method": "multiframe-select",
        "clip": str(clip_path),
        "every_s": every_s,
        "fps": fps,
        "frame_count_decoded": frame_idx,
        "kept_count": len(kept),
        "rejected_count": len(rejected),
        "contact_sheet": str(sheet_path),
        "frames": kept,
        "rejected": rejected,
        "tracking_lost": tracking_lost,
        "warnings": (
            ["all tracked points start as 'auto' (unconfirmed) and cannot yield TRUE or FALSE until confirmed"]
            if kept and initial_points
            else []
        ),
    }
    manifest_path = out_dir / "frames.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def cmd_select(a: argparse.Namespace) -> None:
    try:
        init_pts = {}
        for key, attr in (("top", a.top), ("base", a.base), ("ref_top", a.ref_top), ("ref_base", a.ref_base)):
            p = _parse_pt(attr)
            if p is not None:
                init_pts[key] = p
        res = select_frames(
            Path(a.clip),
            Path(a.out),
            every_s=a.every,
            initial_points=init_pts,
            blur_thresh=a.blur_thresh,
            dup_thresh=a.dup_thresh,
            border_margin_px=a.border_margin,
            fb_thresh=a.fb_thresh,
            occlusion_diff_thresh=a.occlusion_diff,
        )
    except (ValueError, OSError) as exc:
        print(f"Multiframe select failed: {exc}", file=sys.stderr)
        raise SystemExit(2)

    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print(
            f"Selected {res['kept_count']} frame(s), rejected {res['rejected_count']} frame(s). Contact sheet: {res['contact_sheet']}"
        )


def cmd_confirm(a: argparse.Namespace) -> None:
    p = Path(a.frames_json)
    if not p.is_file():
        print(f"frames.json not found: {p}", file=sys.stderr)
        raise SystemExit(2)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        drop_set = {int(x) for x in (a.drop or [])}
        pose_map = {}
        for item in a.pose or []:
            fid, label = item.split("=", 1)
            label = label.strip().lower()
            if label not in POSE_LABELS:
                raise ValueError(f"Invalid pose label {label!r}; expected one of {POSE_LABELS}")
            pose_map[int(fid)] = label
        for fr in data.get("frames", []):
            fid = int(fr["frame"])
            if fid in drop_set:
                fr["dropped"] = True
            if fid in pose_map:
                fr["pose"] = pose_map[fid]
            if a.confirm_all or (a.frame is not None and fid == a.frame):
                fr["confirmed"] = True
                fr["point_sources"] = {k: "confirmed" for k in fr.get("points", {})}
        out_path = Path(a.out) if a.out else p
        out_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"Multiframe confirm failed: {exc}", file=sys.stderr)
        raise SystemExit(2)
    if a.json:
        print(json.dumps({"out": str(out_path), "frames": len(data.get("frames", []))}))
    else:
        print(f"Updated {out_path}")


def main() -> None:
    p = argparse.ArgumentParser(description="Multi-frame selection, tracking, and aggregation.")
    s = p.add_subparsers(dest="cmd", required=True)

    sl = s.add_parser("select", help="Select sharp, unique, unoccluded frames and track points.")
    sl.add_argument("clip", help="Input video clip.")
    sl.add_argument("--every", type=float, default=0.2, help="Sampling interval in seconds.")
    sl.add_argument(
        "--out", required=True, help="Output directory for selected frames, contact sheet, and frames.json."
    )
    sl.add_argument("--top", help="Initial head/top point 'x,y'.")
    sl.add_argument("--base", help="Initial base/feet point 'x,y'.")
    sl.add_argument("--ref-top", help="Initial reference top point 'x,y'.")
    sl.add_argument("--ref-base", help="Initial reference base point 'x,y'.")
    sl.add_argument("--blur-thresh", type=float, default=15.0)
    sl.add_argument("--dup-thresh", type=float, default=1.0)
    sl.add_argument("--border-margin", type=float, default=12.0)
    sl.add_argument("--fb-thresh", type=float, default=2.0)
    sl.add_argument("--occlusion-diff", type=float, default=45.0)
    sl.add_argument("--json", action="store_true")

    cf = s.add_parser("confirm", help="Human confirmation/pose labeling/dropping of selected frames.")
    cf.add_argument("frames_json")
    cf.add_argument("--confirm-all", action="store_true")
    cf.add_argument("--frame", type=int)
    cf.add_argument("--drop", type=int, action="append")
    cf.add_argument(
        "--pose", action="append", help="Override pose label as FRAME=standing|mid-stride|bent|turning|unknown."
    )
    cf.add_argument("--out")
    cf.add_argument("--json", action="store_true")

    a = p.parse_args()
    if a.cmd == "select":
        cmd_select(a)
    else:
        cmd_confirm(a)


if __name__ == "__main__":
    main()
