#!/usr/bin/env python3
"""Video inspection, frame extraction, optical-flow tracking, and motion fitting for claim-detective."""

import argparse
import csv
import json
import math
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

G = 9.80665
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
try:
    from measure import verdict as compute_verdict
except ImportError:

    def compute_verdict(low, mid, high, claim):
        if claim is None:
            return None
        if not (low <= claim <= high):
            return "FALSE"
        if (high - low) <= 0.1 * mid:
            return "TRUE"
        return "CANT_TELL"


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


def parse_fraction(val):
    if not val or val in ("0/0", "N/A"):
        return None
    try:
        f = Fraction(str(val))
        return float(f) if f.denominator != 0 else None
    except (ValueError, ZeroDivisionError):
        return None


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def run_ffprobe_json(clip, args):
    cmd = ["ffprobe", "-v", "error", *args, "-of", "json", str(clip)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        die("ffprobe not found on PATH; install ffmpeg")
    except Exception as exc:
        die(f"ffprobe failed: {exc}")
    if proc.returncode != 0:
        die(f"ffprobe error: {(proc.stderr or proc.stdout).strip()}")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        die(f"invalid ffprobe JSON: {exc}")


def probe_video_info(clip):
    data = run_ffprobe_json(
        clip,
        ["-select_streams", "v:0", "-show_streams", "-show_format"],
    )
    streams = data.get("streams") or []
    if not streams:
        die(f"No video stream found in {clip}")
    st = streams[0]
    fmt = data.get("format") or {}

    rotation = 0
    tags = st.get("tags") or {}
    if "rotate" in tags:
        try:
            rotation = int(float(tags["rotate"]))
        except ValueError:
            rotation = 0
    for sd in st.get("side_data_list") or []:
        if "rotation" in sd:
            try:
                rotation = int(float(sd["rotation"]))
            except ValueError:
                pass

    duration = None
    for raw in (st.get("duration"), fmt.get("duration")):
        if raw is not None:
            try:
                duration = float(raw)
                break
            except ValueError:
                pass

    avg_fps = parse_fraction(st.get("avg_frame_rate"))
    nom_fps = parse_fraction(st.get("r_frame_rate"))
    return {
        "width": int(st.get("width", 0)),
        "height": int(st.get("height", 0)),
        "duration": duration,
        "rotation": rotation,
        "avg_fps": avg_fps,
        "nominal_fps": nom_fps,
        "codec": st.get("codec_name"),
    }


def probe_timestamps(clip):
    data = run_ffprobe_json(
        clip,
        [
            "-select_streams",
            "v:0",
            "-show_entries",
            "frame=best_effort_timestamp_time,pts_time,pkt_dts_time",
        ],
    )
    ts = []
    for fr in data.get("frames") or []:
        val = None
        for key in ("best_effort_timestamp_time", "pts_time", "pkt_dts_time"):
            raw = fr.get(key)
            if raw is not None and raw != "N/A":
                try:
                    val = float(raw)
                    break
                except ValueError:
                    pass
        if val is not None:
            ts.append(val)
    return ts


def count_duplicates_and_fallback_ts(clip):
    cap = cv2.VideoCapture(str(clip))
    if not cap.isOpened():
        die(f"Cannot open video: {clip}")
    prev_gray = None
    dups = 0
    decoded = 0
    fallback_ts = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        decoded += 1
        fallback_ts.append(cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        if prev_gray is not None and prev_gray.shape == gray.shape:
            diff = cv2.absdiff(gray, prev_gray)
            # Count pixels that changed visibly so small moving objects are not mistaken for duplicates.
            if int(np.count_nonzero(diff > 12)) < 5:
                dups += 1
        prev_gray = gray
    cap.release()
    return decoded, dups, fallback_ts


def summarize_timestamps(ts, avg_fps, nom_fps):
    if len(ts) < 2:
        return {
            "count": len(ts),
            "first": ts[0] if ts else None,
            "last": ts[-1] if ts else None,
            "dt_min": None,
            "dt_median": None,
            "dt_max": None,
            "dt_std": None,
            "variable_frame_rate": False,
        }
    dts = np.diff(np.asarray(ts, dtype=np.float64))
    pos_dts = dts[dts > 0]
    if len(pos_dts) == 0:
        return {
            "count": len(ts),
            "first": float(ts[0]),
            "last": float(ts[-1]),
            "dt_min": 0.0,
            "dt_median": 0.0,
            "dt_max": 0.0,
            "dt_std": 0.0,
            "variable_frame_rate": False,
        }
    dt_min = float(np.min(pos_dts))
    dt_med = float(np.median(pos_dts))
    dt_max = float(np.max(pos_dts))
    dt_std = float(np.std(pos_dts))
    fps_mismatch = False
    if avg_fps and nom_fps and nom_fps > 0:
        fps_mismatch = abs(avg_fps - nom_fps) / nom_fps > 0.01
    dt_varies = (dt_max - dt_min) > max(0.002, 0.10 * dt_med) or dt_std > 0.05 * dt_med
    return {
        "count": len(ts),
        "first": float(ts[0]),
        "last": float(ts[-1]),
        "dt_min": dt_min,
        "dt_median": dt_med,
        "dt_max": dt_max,
        "dt_std": dt_std,
        "variable_frame_rate": bool(fps_mismatch or dt_varies),
    }


def get_frame_timestamps(clip):
    warnings = []
    ts = probe_timestamps(clip)
    if not ts:
        warnings.append("ffprobe returned no per-frame timestamps; falling back to OpenCV POS_MSEC")
    return ts, warnings


def cmd_info(a):
    clip = Path(a.clip)
    if not clip.is_file():
        die(f"Video not found: {clip}")
    meta = probe_video_info(clip)
    ts, warnings = get_frame_timestamps(clip)
    decoded, dups, fb_ts = count_duplicates_and_fallback_ts(clip)
    if not ts:
        ts = fb_ts
    if meta["duration"] is None and len(ts) >= 2:
        dt_med = float(np.median(np.diff(ts))) if len(ts) > 1 else 0.0
        meta["duration"] = float(ts[-1] - ts[0] + max(dt_med, 0.0))
    ts_sum = summarize_timestamps(ts, meta["avg_fps"], meta["nominal_fps"])
    if ts_sum["variable_frame_rate"]:
        warnings.append("variable frame rate detected; always use per-frame timestamps")
    if dups > 0:
        warnings.append(f"{dups} duplicate frame(s) detected")
    if meta["rotation"] != 0:
        warnings.append(f"video has rotation metadata ({meta['rotation']} deg); verify frame orientation")

    result = {
        "schema": 1,
        "method": "video-info",
        "clip": str(clip),
        "resolution": [meta["width"], meta["height"]],
        "duration": meta["duration"],
        "rotation": meta["rotation"],
        "avg_fps": meta["avg_fps"],
        "nominal_fps": meta["nominal_fps"],
        "frame_count": decoded,
        "timestamps": ts_sum,
        "variable_frame_rate": ts_sum["variable_frame_rate"],
        "duplicate_frame_count": dups,
        "assumptions": ["real-time footage (playback speed often cannot be detected from file metadata)"],
        "warnings": warnings,
    }
    if a.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"clip: {clip}")
        print(f"resolution: {meta['width']}x{meta['height']}  rotation: {meta['rotation']} deg")
        dur_str = f"{meta['duration']:.3f} s" if meta["duration"] is not None else "n/a"
        print(f"duration: {dur_str}  frames: {decoded}  duplicates: {dups}")
        print(f"fps: avg={meta['avg_fps']}  nominal={meta['nominal_fps']}  vfr={ts_sum['variable_frame_rate']}")
        if ts_sum["dt_median"] is not None:
            print(
                f"timestamps: {ts_sum['first']:.4f}s..{ts_sum['last']:.4f}s  "
                f"dt min/med/max={ts_sum['dt_min']:.5f}/{ts_sum['dt_median']:.5f}/{ts_sum['dt_max']:.5f}s"
            )
        for w in warnings:
            print(f"warning: {w}")


def cmd_sharp(a):
    clip = Path(a.clip)
    if not clip.is_file():
        die(f"Video not found: {clip}")
    if a.top <= 0:
        die("--top must be > 0")
    if a.start is not None and a.end is not None and a.end < a.start:
        die("--end must be >= --start")

    ts, warnings = get_frame_timestamps(clip)
    cap = cv2.VideoCapture(str(clip))
    if not cap.isOpened():
        die(f"Cannot open video: {clip}")

    scored = []
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        t = ts[idx] if idx < len(ts) else (cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0)
        if (a.start is None or t >= a.start - 1e-9) and (a.end is None or t <= a.end + 1e-9):
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            sharp = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            scored.append((sharp, idx, t))
        idx += 1
    cap.release()

    if not scored:
        die("No frames found in the requested time range")

    scored.sort(key=lambda x: x[0], reverse=True)
    chosen = scored[: a.top]
    chosen_indices = {i: (s, t) for s, i, t in chosen}

    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    saved = {}

    cap = cv2.VideoCapture(str(clip))
    cur = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if cur in chosen_indices:
            s, t = chosen_indices[cur]
            fname = f"frame_{cur:05d}_{t:.3f}s.png"
            fpath = out_dir / fname
            cv2.imwrite(str(fpath), frame)
            saved[cur] = str(fpath)
        cur += 1
    cap.release()

    frames_out = [{"frame": i, "timestamp": t, "sharpness": s, "path": saved[i]} for s, i, t in chosen if i in saved]
    res = {
        "schema": 1,
        "method": "video-sharp",
        "clip": str(clip),
        "out_dir": str(out_dir),
        "frames": frames_out,
        "assumptions": ["real-time footage"],
        "warnings": warnings,
    }
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        for f in frames_out:
            print(f"frame {f['frame']:05d}  t={f['timestamp']:.3f}s  var={f['sharpness']:.2f}  -> {f['path']}")


def cmd_extract(a):
    clip = Path(a.clip)
    if not clip.is_file():
        die(f"Video not found: {clip}")
    if a.frame < 0:
        die("--frame must be >= 0")

    ts, warnings = get_frame_timestamps(clip)
    cap = cv2.VideoCapture(str(clip))
    if not cap.isOpened():
        die(f"Cannot open video: {clip}")

    target = None
    target_ts = None
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if idx == a.frame:
            target = frame
            target_ts = ts[idx] if idx < len(ts) else (cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0)
            break
        idx += 1
    cap.release()

    if target is None:
        die(f"Frame {a.frame} out of range (video has {idx} frame(s))")

    out_path = Path(a.out) if a.out else Path(f"frame_{a.frame:05d}_{target_ts:.3f}s.png")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), target)

    res = {
        "schema": 1,
        "method": "video-extract",
        "clip": str(clip),
        "frame": a.frame,
        "timestamp": target_ts,
        "out": str(out_path),
        "resolution": [int(target.shape[1]), int(target.shape[0])],
        "assumptions": ["real-time footage"],
        "warnings": warnings,
    }
    if a.json:
        print(json.dumps(res))
    else:
        print(f"frame {a.frame}  t={target_ts:.4f}s  -> {out_path}")


def draw_track_marker(img, trail, pt, frame_idx, ts, lost=False):
    vis = img.copy()
    if len(trail) >= 2:
        pts_arr = np.array(trail, dtype=np.int32).reshape((-1, 1, 2))
        cv2.polylines(vis, [pts_arr], False, (0, 255, 255), 2)
    x, y = int(round(pt[0])), int(round(pt[1]))
    color = (0, 0, 255) if lost else (0, 255, 0)
    cv2.line(vis, (x - 12, y), (x - 4, y), color, 2)
    cv2.line(vis, (x + 4, y), (x + 12, y), color, 2)
    cv2.line(vis, (x, y - 12), (x, y - 4), color, 2)
    cv2.line(vis, (x, y + 4), (x, y + 12), color, 2)
    label = f"f={frame_idx} t={ts:.3f}s" + (" LOST" if lost else "")
    cv2.putText(vis, label, (10, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 4)
    cv2.putText(vis, label, (10, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    return vis


def save_contact_sheet(tiles, out_path, cols=4):
    if not tiles:
        return
    max_tiles = 12
    if len(tiles) > max_tiles:
        idxs = np.linspace(0, len(tiles) - 1, max_tiles).round().astype(int)
        tiles = [tiles[i] for i in idxs]
    th, tw = tiles[0].shape[:2]
    scale = min(1.0, 320.0 / max(tw, 1))
    sw, sh = max(1, int(round(tw * scale))), max(1, int(round(th * scale)))
    resized = [cv2.resize(t, (sw, sh)) for t in tiles]
    n = len(resized)
    cols = min(cols, n)
    rows = math.ceil(n / cols)
    sheet = np.zeros((rows * sh, cols * sw, 3), dtype=np.uint8)
    for idx, tile in enumerate(resized):
        r, c = divmod(idx, cols)
        sheet[r * sh : (r + 1) * sh, c * sw : (c + 1) * sw] = tile
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), sheet)


def cmd_track(a):
    clip = Path(a.clip)
    if not clip.is_file():
        die(f"Video not found: {clip}")
    if a.start_frame < 0 or a.end_frame <= a.start_frame:
        die("--start-frame must be >= 0 and --end-frame must be > --start-frame")

    ts, warnings = get_frame_timestamps(clip)
    cap = cv2.VideoCapture(str(clip))
    if not cap.isOpened():
        die(f"Cannot open video: {clip}")

    lk_params = dict(
        winSize=(31, 31),
        maxLevel=3,
        criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01),
    )

    rows = []
    tiles = []
    trail = []
    writer = None
    out_csv = Path(a.out)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    overlay_path = Path(a.overlay) if a.overlay else out_csv.with_name(f"{out_csv.stem}_overlay.png")
    write_video = overlay_path.suffix.lower() in (".mp4", ".avi", ".mov", ".mkv")

    prev_gray = None
    curr_pt = None
    bg_init_pts = None
    bg_curr_pts = None
    bg_ref_idx = None
    lost_frame = None
    lost_ts = None
    lost_reason = None
    max_bg_shift = 0.0
    stabilized = False
    stabilize_failed = False

    idx = 0
    w = h = 0
    try:
        while idx <= a.end_frame:
            ok, frame = cap.read()
            if not ok:
                if idx <= a.start_frame:
                    die(f"start-frame {a.start_frame} out of range (video has {idx} frame(s))")
                break
            t = ts[idx] if idx < len(ts) else (cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0)
            if idx < a.start_frame:
                idx += 1
                continue

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            h, w = gray.shape[:2]

            if idx == a.start_frame:
                x0, y0 = a.point
                if not (0 <= x0 < w and 0 <= y0 < h):
                    die(f"Starting point ({x0}, {y0}) is outside frame {w}x{h}")
                curr_pt = np.array([[[x0, y0]]], dtype=np.float32)

                # Detect background points outside a mask around the tracked target.
                mask = np.full((h, w), 255, dtype=np.uint8)
                cv2.circle(mask, (int(round(x0)), int(round(y0))), 50, 0, -1)
                feats = cv2.goodFeaturesToTrack(gray, maxCorners=80, qualityLevel=0.01, minDistance=12, mask=mask)
                if feats is not None and len(feats) > 0:
                    bg_init_pts = feats.astype(np.float32)
                    bg_curr_pts = feats.astype(np.float32)
                    bg_ref_idx = np.arange(len(feats))

                rows.append(
                    {
                        "frame": idx,
                        "timestamp": t,
                        "x": float(x0),
                        "y": float(y0),
                        "raw_x": float(x0),
                        "raw_y": float(y0),
                        "bg_dx": 0.0,
                        "bg_dy": 0.0,
                        "bg_shift_px": 0.0,
                        "fb_err": 0.0,
                        "status": "ok",
                        "stabilized": 0,
                    }
                )
                trail.append((float(x0), float(y0)))
                vis = draw_track_marker(frame, trail, (x0, y0), idx, t)
                if write_video:
                    overlay_path.parent.mkdir(parents=True, exist_ok=True)
                    fps_est = 30.0
                    if len(ts) >= 2:
                        dt_m = float(np.median(np.diff(ts)))
                        if dt_m > 0:
                            fps_est = 1.0 / dt_m
                    writer = cv2.VideoWriter(str(overlay_path), cv2.VideoWriter_fourcc(*"mp4v"), fps_est, (w, h))
                    writer.write(vis)
                else:
                    tiles.append(vis)
                prev_gray = gray
                idx += 1
                continue

            # Forward-backward LK optical flow for target point.
            next_pt, st_fwd, _ = cv2.calcOpticalFlowPyrLK(prev_gray, gray, curr_pt, None, **lk_params)
            back_pt, st_bwd, _ = cv2.calcOpticalFlowPyrLK(gray, prev_gray, next_pt, None, **lk_params)
            if st_fwd[0, 0] != 1 or st_bwd[0, 0] != 1:
                lost_frame, lost_ts, lost_reason = idx, t, "optical flow status lost"
                vis = draw_track_marker(frame, trail, curr_pt[0, 0], idx, t, lost=True)
                if write_video and writer:
                    writer.write(vis)
                else:
                    tiles.append(vis)
                break

            fb_err = float(np.linalg.norm(curr_pt[0, 0] - back_pt[0, 0]))
            nx, ny = float(next_pt[0, 0, 0]), float(next_pt[0, 0, 1])
            margin = 2.0
            if not (margin <= nx < w - margin and margin <= ny < h - margin):
                lost_frame, lost_ts, lost_reason = idx, t, f"target left frame at ({nx:.1f}, {ny:.1f})"
                vis = draw_track_marker(
                    frame, trail, (max(0, min(w - 1, nx)), max(0, min(h - 1, ny))), idx, t, lost=True
                )
                if write_video and writer:
                    writer.write(vis)
                else:
                    tiles.append(vis)
                break
            if fb_err > a.fb_thresh:
                lost_frame, lost_ts, lost_reason = (
                    idx,
                    t,
                    f"forward-backward error {fb_err:.2f} px > {a.fb_thresh:.2f} px",
                )
                vis = draw_track_marker(frame, trail, (nx, ny), idx, t, lost=True)
                if write_video and writer:
                    writer.write(vis)
                else:
                    tiles.append(vis)
                break

            # Track static background points for camera-shake detection / stabilization.
            bg_dx = bg_dy = bg_shift = 0.0
            if bg_curr_pts is not None and len(bg_curr_pts) >= 4:
                bg_next, b_st1, _ = cv2.calcOpticalFlowPyrLK(prev_gray, gray, bg_curr_pts, None, **lk_params)
                bg_back, b_st2, _ = cv2.calcOpticalFlowPyrLK(gray, prev_gray, bg_next, None, **lk_params)
                fb_bg = np.linalg.norm(bg_curr_pts[:, 0, :] - bg_back[:, 0, :], axis=1)
                good = (b_st1[:, 0] == 1) & (b_st2[:, 0] == 1) & (fb_bg <= 2.0)
                if int(np.count_nonzero(good)) >= 4:
                    bg_curr_pts = bg_next[good]
                    bg_ref_idx = bg_ref_idx[good]
                    shifts = bg_curr_pts[:, 0, :] - bg_init_pts[bg_ref_idx, 0, :]
                    bg_dx = float(np.median(shifts[:, 0]))
                    bg_dy = float(np.median(shifts[:, 1]))
                    bg_shift = float(math.hypot(bg_dx, bg_dy))
                    max_bg_shift = max(max_bg_shift, bg_shift)
                else:
                    bg_curr_pts = None
                    if a.stabilize:
                        stabilize_failed = True

            raw_x, raw_y = nx, ny
            adj_x, adj_y = raw_x, raw_y
            stab_flag = 0
            if a.stabilize:
                if bg_curr_pts is not None and len(bg_curr_pts) >= 4 and not stabilize_failed:
                    adj_x = raw_x - bg_dx
                    adj_y = raw_y - bg_dy
                    stab_flag = 1
                    stabilized = True
                else:
                    stabilize_failed = True

            curr_pt = next_pt
            prev_gray = gray
            trail.append((raw_x, raw_y))
            rows.append(
                {
                    "frame": idx,
                    "timestamp": t,
                    "x": adj_x,
                    "y": adj_y,
                    "raw_x": raw_x,
                    "raw_y": raw_y,
                    "bg_dx": bg_dx,
                    "bg_dy": bg_dy,
                    "bg_shift_px": bg_shift,
                    "fb_err": fb_err,
                    "status": "ok",
                    "stabilized": stab_flag,
                }
            )
            vis = draw_track_marker(frame, trail, (raw_x, raw_y), idx, t)
            if write_video and writer:
                writer.write(vis)
            else:
                tiles.append(vis)
            idx += 1
    finally:
        cap.release()
        if writer is not None:
            writer.release()

    if not write_video:
        save_contact_sheet(tiles, overlay_path)

    camera_shake = max_bg_shift > 3.0
    if camera_shake:
        if stabilized and not stabilize_failed:
            warnings.append(
                f"camera movement detected ({max_bg_shift:.1f} px > 3 px); background stabilization applied"
            )
        else:
            warnings.append(
                f"camera movement detected ({max_bg_shift:.1f} px > 3 px); re-run with --stabilize or use a steady clip"
            )
    if lost_frame is not None:
        warnings.append(f"tracking lost at frame {lost_frame} (t={lost_ts:.3f}s): {lost_reason}")

    # Update row 0 stabilized flag if whole sequence was stabilized.
    if stabilized and not stabilize_failed and rows:
        rows[0]["stabilized"] = 1

    fieldnames = [
        "frame",
        "timestamp",
        "x",
        "y",
        "raw_x",
        "raw_y",
        "bg_dx",
        "bg_dy",
        "bg_shift_px",
        "fb_err",
        "status",
        "stabilized",
    ]
    with out_csv.open("w", newline="", encoding="utf-8") as fh:
        dw = csv.DictWriter(fh, fieldnames=fieldnames)
        dw.writeheader()
        dw.writerows(rows)

    res = {
        "schema": 1,
        "method": "video-track",
        "clip": str(clip),
        "out_csv": str(out_csv),
        "overlay": str(overlay_path),
        "tracked_frames": len(rows),
        "lost": lost_frame is not None,
        "lost_frame": lost_frame,
        "lost_timestamp": lost_ts,
        "lost_reason": lost_reason,
        "camera_shake": camera_shake,
        "max_bg_shift_px": max_bg_shift,
        "stabilized": bool(stabilized and not stabilize_failed),
        "assumptions": ["real-time footage", "tracked point stays visible without occlusion"],
        "warnings": warnings,
    }
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"tracked {len(rows)} frame(s) -> {out_csv}")
        print(f"overlay -> {overlay_path}")
        if lost_frame is not None:
            print(f"LOST at frame {lost_frame} (t={lost_ts:.3f}s): {lost_reason}")
        print(f"camera max bg shift: {max_bg_shift:.2f} px  stabilized={res['stabilized']}")
        for w_msg in warnings:
            print(f"warning: {w_msg}")


def fit_quadratic(t_rel, pos):
    """Fit pos(t) = c0 + v0*t + 0.5*a*t^2 using least squares; return params, cov, r2."""
    X = np.column_stack([np.ones_like(t_rel), t_rel, 0.5 * t_rel**2])
    beta, _, _, _ = np.linalg.lstsq(X, pos, rcond=None)
    resid = pos - X @ beta
    dof = max(1, len(t_rel) - 3)
    s2 = float(np.sum(resid**2) / dof)
    ss_tot = float(np.sum((pos - np.mean(pos)) ** 2))
    r2 = 1.0 - float(np.sum(resid**2)) / ss_tot if ss_tot > 0 else 1.0
    xtx_inv = np.linalg.pinv(X.T @ X)
    cov = s2 * xtx_inv
    return beta, cov, math.sqrt(s2), r2, xtx_inv


def cmd_motion(a):
    csv_path = Path(a.track_csv)
    if not csv_path.is_file():
        die(f"Track CSV not found: {csv_path}")
    if a.scale_ref_px <= 0 or a.scale_ref_len <= 0:
        die("--scale-ref-px and --scale-ref-len must be > 0")
    if a.err_px < 0 or a.tol < 0:
        die("--err-px and --tol must be >= 0")

    t_list, x_list, y_list, bg_shifts, stab_flags = [], [], [], [], []
    with csv_path.open("r", newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            if row.get("status", "ok") != "ok":
                continue
            try:
                t_list.append(float(row["timestamp"]))
                x_list.append(float(row["x"]))
                y_list.append(float(row["y"]))
                bg_shifts.append(float(row.get("bg_shift_px", 0.0)))
                stab_flags.append(str(row.get("stabilized", "0")).lower() in ("1", "true", "yes"))
            except (KeyError, ValueError) as exc:
                die(f"Invalid row in {csv_path}: {exc}")

    if len(t_list) < 4:
        die(f"Need at least 4 tracked frames for a quadratic fit, got {len(t_list)}")

    t = np.asarray(t_list, dtype=np.float64)
    if np.any(np.diff(t) <= 0):
        die("Timestamps in track CSV must be strictly increasing")
    max_bg_shift = max(bg_shifts) if bg_shifts else 0.0
    is_stabilized = bool(all(stab_flags)) if stab_flags else False

    if max_bg_shift > 3.0 and not is_stabilized:
        die(
            f"Camera movement detected ({max_bg_shift:.1f} px > 3.0 px) without stabilization; "
            "refusing to report speed/acceleration. Re-run `track --stabilize` or use a steady clip."
        )

    scale = a.scale_ref_len / a.scale_ref_px
    t_rel = t - t[0]
    t_mid = 0.5 * float(t_rel[-1])
    x_m = np.asarray(x_list, dtype=np.float64) * scale
    y_m = np.asarray(y_list, dtype=np.float64) * scale

    bx, cov_x, res_x, r2_x, xtx_inv = fit_quadratic(t_rel, x_m)
    by, cov_y, res_y, r2_y, _ = fit_quadratic(t_rel, y_m)

    # Combine fit residual variance with pixel click uncertainty.
    click_sigma_m = a.err_px * scale
    var_x_click = (click_sigma_m**2) * xtx_inv
    var_y_click = (click_sigma_m**2) * xtx_inv
    cx = np.maximum(cov_x, var_x_click)
    cy = np.maximum(cov_y, var_y_click)

    vx_mid = float(bx[1] + bx[2] * t_mid)
    vy_mid = float(by[1] + by[2] * t_mid)
    ax, ay = float(bx[2]), float(by[2])
    speed_mid = math.hypot(vx_mid, vy_mid)
    accel_mag = math.hypot(ax, ay)

    # Uncertainty of velocity at midpoint: [0, 1, t_mid] @ beta
    g_v = np.array([0.0, 1.0, t_mid])
    svx = math.sqrt(max(0.0, float(g_v @ cx @ g_v)))
    svy = math.sqrt(max(0.0, float(g_v @ cy @ g_v)))
    if speed_mid > 0:
        sig_speed_fit = math.hypot(vx_mid * svx, vy_mid * svy) / speed_mid
    else:
        sig_speed_fit = math.hypot(svx, svy)

    say = math.sqrt(max(0.0, float(cy[2, 2])))

    assumptions = [
        "real-time footage",
        "scale is valid only for motion in the reference's plane",
        "constant acceleration over tracked segment",
        "camera motion stabilized" if is_stabilized else "camera stationary",
    ]
    warnings = []
    if max_bg_shift > 3.0 and is_stabilized:
        warnings.append(f"camera moved {max_bg_shift:.1f} px; result uses background stabilization")

    if a.fit == "fall":
        # Vertical downward acceleration (image y increases downward).
        est = ay
        sig_fit = say
        half = math.hypot(1.96 * sig_fit, a.tol * abs(est))
        lo, hi = est - half, est + half
        method = "motion-fall"
        unit = f"{a.unit}/s^2"
        gap_frac = abs(est - G) / G
        if not (lo <= G <= hi) or gap_frac > 0.10:
            warnings.append(
                f"fitted acceleration {est:.2f} {unit} differs from {G:.2f} m/s^2 "
                f"({gap_frac * 100:.1f}% gap); possible causes: playback speed, scale, drag, perspective, or editing"
            )
    else:
        est = speed_mid
        half = math.hypot(1.96 * sig_speed_fit, a.tol * abs(est))
        lo, hi = max(0.0, est - half), est + half
        method = "motion"
        unit = f"{a.unit}/s"

    res = {
        "schema": 1,
        "method": method,
        "estimate": float(est),
        "low": float(lo),
        "high": float(hi),
        "unit": unit,
        "claim": a.claim,
        "verdict": compute_verdict(lo, est, hi, a.claim),
        "assumptions": assumptions,
        "warnings": warnings,
        "samples": len(t_list),
        "duration": float(t_rel[-1]),
        "scale_m_per_px": float(scale),
        "speed_mid": float(speed_mid),
        "vx_mid": float(vx_mid),
        "vy_mid": float(vy_mid),
        "accel_x": float(ax),
        "accel_y": float(ay),
        "accel_mag": float(accel_mag),
        "residual_std_x": float(res_x),
        "residual_std_y": float(res_y),
        "r_squared_x": float(r2_x),
        "r_squared_y": float(r2_y),
        "max_bg_shift_px": float(max_bg_shift),
        "stabilized": is_stabilized,
    }
    if a.fit == "fall":
        res["gravity_ref"] = G

    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"estimate {est:.3f} {unit}   95% range {lo:.3f} to {hi:.3f} {unit}")
        print(f"speed_mid {speed_mid:.3f} {a.unit}/s  accel=({ax:.3f}, {ay:.3f}) {a.unit}/s^2  n={len(t_list)}")
        if a.fit == "fall":
            print(f"compare to gravity: fitted={est:.3f} vs ref={G:.2f} m/s^2")
        if a.claim is not None:
            print(f"claim {a.claim:g}: {res['verdict']}")
        print("assumes: " + "; ".join(assumptions))
        for w_msg in warnings:
            print(f"warning: {w_msg}")


def main():
    p = argparse.ArgumentParser(description="Video toolkit for claim-detective.")
    s = p.add_subparsers(dest="cmd", required=True)

    pi = s.add_parser("info", help="Inspect resolution, timing, VFR, rotation, and duplicate frames.")
    pi.add_argument("clip")
    pi.add_argument("--json", action="store_true")

    ps = s.add_parser("sharp", help="Rank and export sharpest frames by variance of Laplacian.")
    ps.add_argument("clip")
    ps.add_argument("--start", type=float)
    ps.add_argument("--end", type=float)
    ps.add_argument("--top", type=int, default=5)
    ps.add_argument("--out", required=True)
    ps.add_argument("--json", action="store_true")

    pe = s.add_parser("extract", help="Extract an exact frame by sequential decoding.")
    pe.add_argument("clip")
    pe.add_argument("--frame", type=int, required=True)
    pe.add_argument("--out")
    pe.add_argument("--json", action="store_true")

    pt = s.add_parser("track", help="Track a point via Lucas-Kanade optical flow with forward-backward check.")
    pt.add_argument("clip")
    pt.add_argument("--start-frame", type=int, required=True)
    pt.add_argument("--end-frame", type=int, required=True)
    pt.add_argument("--point", type=parse_point, required=True)
    pt.add_argument("--out", required=True)
    pt.add_argument("--overlay")
    pt.add_argument("--fb-thresh", type=float, default=2.0)
    pt.add_argument("--stabilize", action="store_true")
    pt.add_argument("--json", action="store_true")

    pm = s.add_parser("motion", help="Fit speed and acceleration on real timestamps via quadratic least squares.")
    pm.add_argument("track_csv")
    pm.add_argument("--scale-ref-px", type=float, required=True)
    pm.add_argument("--scale-ref-len", type=float, required=True)
    pm.add_argument("--fit", choices=("fall",))
    pm.add_argument("--unit", default="m")
    pm.add_argument("--err-px", type=float, default=1.0)
    pm.add_argument("--tol", type=float, default=0.02)
    pm.add_argument("--claim", type=float)
    pm.add_argument("--json", action="store_true")

    a = p.parse_args()
    dispatch = {
        "info": cmd_info,
        "sharp": cmd_sharp,
        "extract": cmd_extract,
        "track": cmd_track,
        "motion": cmd_motion,
    }
    dispatch[a.cmd](a)


if __name__ == "__main__":
    main()
