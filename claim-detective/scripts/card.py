#!/usr/bin/env python3
"""Render a shareable evidence card PNG from a photo and a claim-detective result JSON."""

import argparse
import json
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BG = (17, 19, 24)
PHOTO_BG = (10, 11, 14)
WHITE = (245, 247, 250)
MUTED = (175, 182, 194)
CYAN = (0, 229, 255)
YELLOW = (255, 214, 0)
WARN_AMBER = (255, 184, 77)
LABEL_BG = (12, 14, 18)

VERDICT_STYLES = {
    "TRUE": ("TRUE", (22, 163, 74), (255, 255, 255)),
    "FALSE": ("FALSE", (220, 38, 38), (255, 255, 255)),
    "CANT_TELL": ("CAN'T TELL", (217, 119, 6), (255, 255, 255)),
    None: ("ESTIMATE", (71, 85, 105), (255, 255, 255)),
}

FONT_CANDIDATES = {
    "bold": [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ],
    "regular": [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ],
}


def parse_size(s):
    parts = s.lower().split("x")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError(f"expected WxH, got {s!r}")
    try:
        w, h = int(parts[0]), int(parts[1])
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid size {s!r}") from exc
    if w < 100 or h < 100:
        raise argparse.ArgumentTypeError("size must be at least 100x100")
    return (w, h)


def load_font(size, bold=False):
    key = "bold" if bold else "regular"
    for path in FONT_CANDIDATES[key]:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, max(1, int(size)))
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=max(1, int(size)))
    except TypeError:
        return ImageFont.load_default()


def fit_transform(src_w, src_h, box_x, box_y, box_w, box_h):
    """Single transform mapping source image coordinates into a letterboxed box."""
    if src_w <= 0 or src_h <= 0 or box_w <= 0 or box_h <= 0:
        raise ValueError("image and box dimensions must be positive")
    scale = min(box_w / src_w, box_h / src_h)
    draw_w = max(1, int(round(src_w * scale)))
    draw_h = max(1, int(round(src_h * scale)))
    offset_x = box_x + (box_w - draw_w) / 2.0
    offset_y = box_y + (box_h - draw_h) / 2.0
    return {
        "scale": scale,
        "offset_x": offset_x,
        "offset_y": offset_y,
        "draw_w": draw_w,
        "draw_h": draw_h,
        "box_x": box_x,
        "box_y": box_y,
        "box_w": box_w,
        "box_h": box_h,
    }


def map_point(pt, tf):
    """Map a source (x, y) pixel coordinate to card canvas coordinates."""
    return (
        tf["offset_x"] + float(pt[0]) * tf["scale"],
        tf["offset_y"] + float(pt[1]) * tf["scale"],
    )


def text_width(draw, text, font):
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0]


def line_height(draw, font):
    bbox = draw.textbbox((0, 0), "Ag", font=font)
    return max(1, bbox[3] - bbox[1])


def truncate_line(draw, text, font, max_w):
    if text_width(draw, text, font) <= max_w:
        return text
    ellipsis = "\u2026"
    lo, hi = 0, len(text)
    best = ellipsis
    while lo <= hi:
        mid = (lo + hi) // 2
        cand = text[:mid].rstrip() + ellipsis
        if text_width(draw, cand, font) <= max_w:
            best = cand
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def wrap_text(draw, text, font, max_w, max_lines):
    words = text.split()
    if not words:
        return []
    lines = []
    cur = words[0]
    for word in words[1:]:
        cand = f"{cur} {word}"
        if text_width(draw, cand, font) <= max_w:
            cur = cand
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    if len(lines) <= max_lines:
        return [truncate_line(draw, ln, font, max_w) for ln in lines]
    kept = lines[:max_lines]
    kept[-1] = truncate_line(draw, " ".join(lines[max_lines - 1 :]), font, max_w)
    return kept


def fit_wrapped_text(draw, text, max_w, max_h, max_lines, start_size, min_size, bold=False, spacing=1.22):
    size = int(start_size)
    while size >= int(min_size):
        font = load_font(size, bold=bold)
        lh = int(round(line_height(draw, font) * spacing))
        words = text.split()
        # Check natural wrap without truncation first.
        natural = []
        if words:
            cur = words[0]
            for w in words[1:]:
                cand = f"{cur} {w}"
                if text_width(draw, cand, font) <= max_w:
                    cur = cand
                else:
                    natural.append(cur)
                    cur = w
            natural.append(cur)
        fits_lines = len(natural) <= max_lines
        fits_height = len(natural) * lh <= max_h
        fits_width = all(text_width(draw, ln, font) <= max_w for ln in natural)
        if fits_lines and fits_height and fits_width:
            return font, natural, lh
        size -= 2 if size > 24 else 1
    font = load_font(min_size, bold=bold)
    lh = int(round(line_height(draw, font) * spacing))
    max_lines_fit = max(1, min(max_lines, int(max_h // max(1, lh))))
    return font, wrap_text(draw, text, font, max_w, max_lines_fit), lh


def fit_single_line(draw, text, max_w, start_size, min_size=10, bold=True):
    """Shrink font to fit text on one line without ever truncating."""
    size = int(start_size)
    while size >= min_size:
        font = load_font(size, bold=bold)
        if text_width(draw, text, font) <= max_w:
            return font
        size -= 1
    return load_font(min_size, bold=bold)


def fmt_num(val):
    if val is None:
        return "n/a"
    v = float(val)
    if abs(v) >= 100:
        return f"{v:.1f}"
    if abs(v) >= 1:
        return f"{v:.1f}" if abs(v - round(v, 1)) < 0.05 else f"{v:.2f}"
    return f"{v:.3f}"


def draw_crosshair(draw, pt, color, inner=4, outer=12, width=2):
    x, y = pt
    segments = [
        ((x - outer, y), (x - inner, y)),
        ((x + inner, y), (x + outer, y)),
        ((x, y - outer), (x, y - inner)),
        ((x, y + inner), (x, y + outer)),
    ]
    for p1, p2 in segments:
        draw.line([p1, p2], fill=LABEL_BG, width=width + 2)
    for p1, p2 in segments:
        draw.line([p1, p2], fill=color, width=width)


def draw_dashed_line(draw, x1, y1, x2, y2, color, dash=14, gap=10, width=2):
    dist = math.hypot(x2 - x1, y2 - y1)
    if dist == 0:
        return
    ux, uy = (x2 - x1) / dist, (y2 - y1) / dist
    pos = 0.0
    while pos < dist:
        end = min(pos + dash, dist)
        sx, sy = x1 + ux * pos, y1 + uy * pos
        ex, ey = x1 + ux * end, y1 + uy * end
        draw.line([(sx, sy), (ex, ey)], fill=color, width=width)
        pos += dash + gap


def draw_tag(draw, text, x, y, font, fg, bounds):
    pad_x, pad_y = 6, 4
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    bw, bh = tw + 2 * pad_x, th + 2 * pad_y
    bx0 = max(bounds[0] + 4, min(x, bounds[2] - bw - 4))
    by0 = max(bounds[1] + 4, min(y, bounds[3] - bh - 4))
    rect = (bx0, by0, bx0 + bw, by0 + bh)
    draw.rectangle(rect, fill=LABEL_BG, outline=fg, width=1)
    draw.text((bx0 + pad_x, by0 + pad_y - bbox[1]), text, font=font, fill=fg)
    return rect


def draw_overlays(draw, result, tf, w):
    warnings = []
    pts = result.get("points") or {}
    method = result.get("method")
    unit = result.get("unit") or ""
    img_x0 = tf["offset_x"]
    img_y0 = tf["offset_y"]
    img_x1 = tf["offset_x"] + tf["draw_w"]
    img_y1 = tf["offset_y"] + tf["draw_h"]
    bounds = (img_x0, img_y0, img_x1, img_y1)
    label_font = load_font(max(12, int(w * 0.022)), bold=True)
    line_w = max(2, int(round(w * 0.0035)))
    inner = max(3, int(round(w * 0.004)))
    outer = max(9, int(round(w * 0.013)))

    placed_rects = []
    # Horizon (depth only)
    horizon_y = result.get("horizon")
    if horizon_y is None and isinstance(pts, dict) and "horizon" in pts:
        horizon_y = pts["horizon"]
    if method == "depth":
        if horizon_y is None:
            warnings.append("horizon y missing from result JSON; line not drawn")
        else:
            _, hy = map_point((0.0, horizon_y), tf)
            if img_y0 <= hy <= img_y1:
                draw_dashed_line(
                    draw,
                    img_x0,
                    hy,
                    img_x1,
                    hy,
                    WHITE,
                    dash=max(8, int(w * 0.014)),
                    gap=max(6, int(w * 0.01)),
                    width=max(1, line_w - 1),
                )
                h_rect = draw_tag(
                    draw, "horizon", img_x0 + 8, hy - line_height(draw, label_font) - 12, label_font, WHITE, bounds
                )
                placed_rects.append(h_rect)
            else:
                warnings.append("horizon lies outside the photo frame")

    # Fitted vanishing-point lines and tilted horizon (tilted)
    if method == "tilted":
        for key, color in (("x_lines", (255, 140, 0)), ("y_lines", (56, 189, 248))):
            for seg in result.get(key) or []:
                if isinstance(seg, (list, tuple)) and len(seg) == 2:
                    p1 = map_point(seg[0], tf)
                    p2 = map_point(seg[1], tf)
                    draw.line([p1, p2], fill=color, width=max(1, line_w - 1))
        hl = result.get("horizon_line")
        if isinstance(hl, (list, tuple)) and len(hl) == 3:
            la, lb, lc = float(hl[0]), float(hl[1]), float(hl[2])
            if abs(lb) > 1e-9:
                x0_img, x1_img = 0.0, float(tf["draw_w"]) / float(tf["scale"])
                y0_img = -(la * x0_img + lc) / lb
                y1_img = -(la * x1_img + lc) / lb
                hp1 = map_point((x0_img, y0_img), tf)
                hp2 = map_point((x1_img, y1_img), tf)
                draw_dashed_line(
                    draw,
                    hp1[0],
                    hp1[1],
                    hp2[0],
                    hp2[1],
                    WHITE,
                    dash=max(8, int(w * 0.014)),
                    gap=max(6, int(w * 0.01)),
                    width=max(1, line_w - 1),
                )
                h_rect = draw_tag(
                    draw,
                    "fitted horizon",
                    img_x0 + 8,
                    max(img_y0 + 8, min(img_y1 - 30, (hp1[1] + hp2[1]) / 2.0 - line_height(draw, label_font) - 10)),
                    label_font,
                    WHITE,
                    bounds,
                )
                placed_rects.append(h_rect)

    # Reference quad (homography)
    corners = result.get("corners")
    if isinstance(corners, list) and len(corners) == 4:
        mapped_c = [map_point(c, tf) for c in corners]
        for i in range(4):
            p1, p2 = mapped_c[i], mapped_c[(i + 1) % 4]
            draw.line([p1, p2], fill=LABEL_BG, width=line_w + 2)
            draw.line([p1, p2], fill=CYAN, width=line_w)
        for pt_c in mapped_c:
            draw_crosshair(draw, pt_c, CYAN, inner=inner, outer=outer, width=max(2, line_w - 1))
        if result.get("width") is not None and result.get("height") is not None:
            q_label = f"{result['width']:g}x{result['height']:g} {unit}".strip()
        else:
            q_label = "plane"
        cx_q = sum(p[0] for p in mapped_c) / 4.0
        cy_q = min(p[1] for p in mapped_c) - line_height(draw, label_font) - 14
        q_rect = draw_tag(
            draw, q_label, cx_q - text_width(draw, q_label, label_font) / 2.0, cy_q, label_font, CYAN, bounds
        )
        placed_rects.append(q_rect)

    # Reference and target lines
    ref_pair = ("ref_top", "ref_base")
    tgt_pair = ("top", "base")
    ref_px_text = None
    if "ref" in result and result["ref"] is not None:
        ref_px_text = f"{result['ref']:g} {unit}".strip()
    elif all(k in pts for k in ref_pair):
        ref_px_text = f"ref {math.dist(pts['ref_top'], pts['ref_base']):.0f} px"

    tgt_text = f"{fmt_num(result.get('estimate'))} {unit}".strip()

    specs = [
        (ref_pair, CYAN, ref_px_text or "ref", "left"),
        (tgt_pair, YELLOW, tgt_text, "right"),
    ]
    for (k1, k2), color, label, prefer in specs:
        if k1 not in pts or k2 not in pts:
            continue
        p1 = map_point(pts[k1], tf)
        p2 = map_point(pts[k2], tf)
        draw.line([p1, p2], fill=LABEL_BG, width=line_w + 2)
        draw.line([p1, p2], fill=color, width=line_w)
        draw_crosshair(draw, p1, color, inner=inner, outer=outer, width=max(2, line_w - 1))
        draw_crosshair(draw, p2, color, inner=inner, outer=outer, width=max(2, line_w - 1))

        mx, my = (p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0
        tw = text_width(draw, label, label_font) + 12
        th = line_height(draw, label_font) + 8
        lx = mx + 12 if prefer == "right" else mx - tw - 12
        if lx < img_x0 + 4:
            lx = mx + 12
        elif lx + tw > img_x1 - 4:
            lx = mx - tw - 12
        ly = my - th / 2.0
        # Avoid overlapping a previously placed line label.
        for pr in placed_rects:
            if not (lx + tw < pr[0] or lx > pr[2] or ly + th < pr[1] or ly > pr[3]):
                ly = pr[3] + 6
        rect = draw_tag(draw, label, lx, ly, label_font, color, bounds)
        placed_rects.append(rect)

    return warnings


def render_card(image_path, result, claim_text=None, size=(1080, 1920)):
    w, h = size
    # Intentionally apply NO EXIF rotation so pixel coords match measure.py grid.
    src = Image.open(image_path).convert("RGB")
    canvas = Image.new("RGB", (w, h), BG)
    draw = ImageDraw.Draw(canvas)

    pad = max(16, int(round(w * 0.045)))
    inner_w = w - 2 * pad
    gap = max(12, int(round(h * 0.018)))

    unit = result.get("unit") or ""
    if claim_text is None:
        if result.get("claim") is not None:
            claim_text = f"Claim: {result['claim']:g} {unit}".strip()
        else:
            claim_text = "Measurement"

    # 1. Header: claim text (max 3 lines, shrink then ellipsis)
    header_max_h = max(48, int(round(h * 0.14)))
    header_font, header_lines, header_lh = fit_wrapped_text(
        draw,
        claim_text,
        inner_w,
        header_max_h,
        max_lines=3,
        start_size=max(20, int(round(w * 0.056))),
        min_size=max(14, int(round(w * 0.024))),
        bold=True,
        spacing=1.2,
    )
    y = pad
    for line in header_lines:
        draw.text((pad, y), line, font=header_font, fill=WHITE)
        y += header_lh

    # 2. Photo box (aspect kept, letterboxed, never cropped)
    photo_top = y + gap
    footer_reserve = max(160, int(round(h * 0.23)))
    photo_h = max(100, h - photo_top - footer_reserve - gap)
    draw.rectangle((pad, photo_top, pad + inner_w, photo_top + photo_h), fill=PHOTO_BG)

    tf = fit_transform(src.width, src.height, pad, photo_top, inner_w, photo_h)
    resized = src.resize((tf["draw_w"], tf["draw_h"]), Image.Resampling.LANCZOS)
    canvas.paste(resized, (int(round(tf["offset_x"])), int(round(tf["offset_y"]))))

    # 3. Overlays
    overlay_warnings = draw_overlays(draw, result, tf, w)

    # 4. Verdict stamp (word + color, never truncated)
    fy = photo_top + photo_h + gap
    raw_verdict = result.get("verdict")
    v_label, v_bg, v_fg = VERDICT_STYLES.get(raw_verdict, VERDICT_STYLES[None])
    v_font = fit_single_line(
        draw, v_label, inner_w - 32, start_size=max(22, int(round(w * 0.052))), min_size=14, bold=True
    )
    vb = draw.textbbox((0, 0), v_label, font=v_font)
    vw, vh = vb[2] - vb[0], vb[3] - vb[1]
    stamp_px = max(16, int(round(w * 0.032)))
    stamp_py = max(8, int(round(h * 0.008)))
    stamp_rect = (pad, fy, pad + vw + 2 * stamp_px, fy + vh + 2 * stamp_py)
    draw.rounded_rectangle(stamp_rect, radius=max(8, int(w * 0.012)), fill=v_bg)
    draw.text((pad + stamp_px, fy + stamp_py - vb[1]), v_label, font=v_font, fill=v_fg)

    # Optional POST-REVEAL and BLIND / NOT BLIND badges beside verdict stamp
    right_anchor = stamp_rect[2]
    extra_pills = []
    if result.get("post_reveal"):
        extra_pills.append(("POST-REVEAL", WARN_AMBER, LABEL_BG))
    b_status = result.get("blind_status")
    if b_status == "blind":
        extra_pills.append(("BLIND", (14, 116, 144), WHITE))
    elif b_status == "not_blind":
        extra_pills.append(("NOT BLIND", (71, 85, 105), WHITE))
    rob = result.get("robustness")
    if rob == "ROBUST":
        extra_pills.append(("ROBUST", (21, 128, 61), WHITE))
    elif rob == "FRAGILE":
        extra_pills.append(("FRAGILE", (180, 83, 9), WHITE))

    for p_label, p_bg, p_fg in extra_pills:
        p_font = load_font(max(11, int(round(w * 0.022))), bold=True)
        pb = draw.textbbox((0, 0), p_label, font=p_font)
        pw, ph = pb[2] - pb[0], pb[3] - pb[1]
        px0 = right_anchor + 12
        if px0 + pw + 22 < w - pad:
            py0 = fy + (stamp_rect[3] - stamp_rect[1] - (ph + 14)) // 2
            p_rect = (px0, py0, px0 + pw + 22, py0 + ph + 14)
            draw.rounded_rectangle(p_rect, radius=max(6, int(w * 0.009)), fill=p_bg)
            draw.text((px0 + 11, py0 + 7 - pb[1]), p_label, font=p_font, fill=p_fg)
            right_anchor = p_rect[2]

    # Method tag beside stamp if space allows
    method_label = str(result.get("method") or "").upper()
    if method_label:
        m_font = load_font(max(12, int(round(w * 0.024))), bold=True)
        mw = text_width(draw, method_label, m_font)
        mx = w - pad - mw
        if mx > right_anchor + 16:
            mh = line_height(draw, m_font)
            my = fy + (stamp_rect[3] - stamp_rect[1] - mh) // 2
            draw.text((mx, my), method_label, font=m_font, fill=MUTED)

    fy = stamp_rect[3] + max(10, int(round(h * 0.014)))

    # 5. Estimate and range (never truncated)
    est_str = fmt_num(result.get("estimate"))
    lo_str = fmt_num(result.get("low"))
    hi_str = fmt_num(result.get("high"))
    unit_suffix = f" {unit}" if unit else ""
    as_seen = result.get("as_seen")
    corrected = result.get("corrected")
    if isinstance(as_seen, dict) and isinstance(corrected, dict):
        s_unit = as_seen.get("unit") or unit
        c_unit = corrected.get("unit") or unit
        line1 = f"As seen: {fmt_num(as_seen.get('mid'))} {s_unit} ({fmt_num(as_seen.get('low'))} to {fmt_num(as_seen.get('high'))})"
        c_label = "Barefoot estimate" if "barefoot" in str(result.get("quantity", "")).lower() else "Corrected estimate"
        line2 = f"{c_label}: {fmt_num(corrected.get('mid'))} {c_unit} ({fmt_num(corrected.get('low'))} to {fmt_num(corrected.get('high'))})"
        f1 = fit_single_line(draw, line1, inner_w, start_size=max(16, int(round(w * 0.034))), min_size=12, bold=True)
        draw.text((pad, fy), line1, font=f1, fill=MUTED)
        fy += int(round(line_height(draw, f1) * 1.28))
        f2 = fit_single_line(draw, line2, inner_w, start_size=max(18, int(round(w * 0.038))), min_size=12, bold=True)
        draw.text((pad, fy), line2, font=f2, fill=WHITE)
        fy += int(round(line_height(draw, f2) * 1.32))
    else:
        range_text = f"{est_str}{unit_suffix} ({lo_str} to {hi_str})"
        r_font = fit_single_line(
            draw, range_text, inner_w, start_size=max(18, int(round(w * 0.044))), min_size=12, bold=True
        )
        draw.text((pad, fy), range_text, font=r_font, fill=WHITE)
        fy += int(round(line_height(draw, r_font) * 1.35))

    orig = result.get("original_result")
    if result.get("post_reveal") and isinstance(orig, dict):
        o_unit = orig.get("unit") or unit
        o_suffix = f" {o_unit}" if o_unit else ""
        o_v = VERDICT_STYLES.get(orig.get("verdict"), VERDICT_STYLES[None])[0]
        orig_text = f"Original: {fmt_num(orig.get('estimate'))}{o_suffix} ({fmt_num(orig.get('low'))} to {fmt_num(orig.get('high'))}) — {o_v}"
        o_font = fit_single_line(
            draw, orig_text, inner_w, start_size=max(14, int(round(w * 0.028))), min_size=11, bold=True
        )
        draw.text((pad, fy), orig_text, font=o_font, fill=WARN_AMBER)
        fy += int(round(line_height(draw, o_font) * 1.3))

    # 6. Assumes (up to 3 lines), then warnings
    remaining_h = max(24, h - pad - fy)
    assumptions = [str(a) for a in (result.get("assumptions") or []) if str(a).strip()]
    all_warnings = [str(x) for x in (result.get("warnings") or []) if str(x).strip()] + overlay_warnings

    assumes_text = "Assumes: " + ("; ".join(assumptions) if assumptions else "none listed")
    assumes_max_h = int(remaining_h * (0.62 if all_warnings else 1.0))
    a_font, a_lines, a_lh = fit_wrapped_text(
        draw,
        assumes_text,
        inner_w,
        max(18, assumes_max_h),
        max_lines=3,
        start_size=max(14, int(round(w * 0.025))),
        min_size=max(10, int(round(w * 0.016))),
        bold=False,
        spacing=1.22,
    )
    for line in a_lines:
        if fy + a_lh > h - pad:
            break
        draw.text((pad, fy), line, font=a_font, fill=MUTED)
        fy += a_lh

    if all_warnings and fy + 14 < h - pad:
        fy += max(4, int(round(h * 0.005)))
        warn_text = "Warning: " + "; ".join(all_warnings)
        w_font, w_lines, w_lh = fit_wrapped_text(
            draw,
            warn_text,
            inner_w,
            max(16, h - pad - fy),
            max_lines=2,
            start_size=max(13, int(round(w * 0.023))),
            min_size=max(10, int(round(w * 0.015))),
            bold=False,
            spacing=1.2,
        )
        for line in w_lines:
            if fy + w_lh > h - pad:
                break
            draw.text((pad, fy), line, font=w_font, fill=WARN_AMBER)
            fy += w_lh

    return canvas, tf, overlay_warnings


def main():
    p = argparse.ArgumentParser(description="Render an evidence card PNG from a photo and result JSON.")
    p.add_argument("--image", required=True)
    p.add_argument("--result", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--claim-text")
    p.add_argument("--size", type=parse_size, default=(1080, 1920))
    p.add_argument("--json", action="store_true", help="Print output metadata as JSON.")
    a = p.parse_args()

    img_path = Path(a.image)
    res_path = Path(a.result)
    if not img_path.is_file():
        print(f"Image not found: {img_path}", file=sys.stderr)
        raise SystemExit(2)
    if not res_path.is_file():
        print(f"Result JSON not found: {res_path}", file=sys.stderr)
        raise SystemExit(2)

    try:
        result = json.loads(res_path.read_text(encoding="utf-8"))
        if not isinstance(result, dict):
            raise ValueError("result JSON must be an object")
        for req in ("method", "estimate", "low", "high", "unit", "assumptions", "warnings"):
            if req not in result:
                raise ValueError(f"missing required field {req!r}")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Invalid result JSON: {exc}", file=sys.stderr)
        raise SystemExit(2)

    try:
        card, tf, overlay_warnings = render_card(img_path, result, claim_text=a.claim_text, size=a.size)
        out_path = Path(a.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        # Fresh RGB Image saved without exif/pnginfo strips all metadata.
        card.save(out_path, format="PNG")
    except Exception as exc:
        print(f"Failed to render card: {exc}", file=sys.stderr)
        raise SystemExit(2)

    if a.json:
        print(
            json.dumps(
                {
                    "schema": 1,
                    "method": result["method"],
                    "estimate": result["estimate"],
                    "low": result["low"],
                    "high": result["high"],
                    "unit": result["unit"],
                    "out": str(out_path),
                    "size": list(a.size),
                    "verdict": result.get("verdict"),
                    "assumptions": result.get("assumptions", []),
                    "warnings": list(result.get("warnings", [])) + overlay_warnings,
                    "transform": tf,
                }
            )
        )


if __name__ == "__main__":
    main()
