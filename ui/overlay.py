# -*- coding: utf-8 -*-
"""
Drawing helpers: detection boxes, HUD bar, Arabic-capable text.

cv2.putText cannot shape Arabic, so Arabic strings go through PIL with
arabic_reshaper + python-bidi; everything else stays on the fast cv2 path.
"""

import os

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import config

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
    _ARABIC_OK = True
except ImportError:
    _ARABIC_OK = False

_FONT_CACHE = {}

_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\tahoma.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "arial.ttf",
]


def _font(size):
    key = int(size)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    font = None
    for path in _FONT_CANDIDATES:
        try:
            font = ImageFont.truetype(path, key)
            break
        except Exception:
            continue
    if font is None:
        font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


def _has_arabic(text):
    return any("\u0600" <= ch <= "\u06FF" for ch in text)


def shape_arabic(text):
    """Return a visually-ordered string ready for rendering."""
    if not _ARABIC_OK or not _has_arabic(text):
        return text
    try:
        return get_display(arabic_reshaper.reshape(text))
    except Exception:
        return text


def draw_text(img, text, org, size=18, color=(255, 255, 255), bold=False):
    """Draw LTR or Arabic text at (x, y) using PIL for full Unicode coverage."""
    if not text:
        return img
    x, y = int(org[0]), int(org[1])
    if not _has_arabic(text) and size <= 20 and _ARABIC_OK is False:
        cv2.putText(img, text, (x, y + size), cv2.FONT_HERSHEY_SIMPLEX,
                    size / 60.0, color, 2 if bold else 1, cv2.LINE_AA)
        return img

    pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil)
    font = _font(size)
    rendered = shape_arabic(text)
    if bold:
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                draw.text((x + dx, y + dy), rendered, font=font, fill=color)
    else:
        draw.text((x, y), rendered, font=font, fill=color)
    return cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)


def put_ltr(img, text, org, scale=0.6, color=(255, 255, 255), thick=1):
    """Fast ASCII-only path for the HUD counters."""
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0),
                thick + 2, cv2.LINE_AA)
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color,
                thick, cv2.LINE_AA)
    return img


def draw_box(img, det, show_models=True):
    """Draw one detection with colour driven by severity."""
    x1, y1, x2, y2 = [int(v) for v in det.box]
    color = config.SEVERITY_COLOR.get(det.severity, (255, 255, 255))

    # corner brackets read better than a full rectangle on a busy scene
    ln = max(8, int(min(x2 - x1, y2 - y1) * 0.22))
    for t in range(2):
        cv2.rectangle(img, (x1 + t, y1 + t), (x1 + ln, y1 + ln), color, 2)
        cv2.rectangle(img, (x2 - ln, y1 + t), (x2 - t, y1 + ln), color, 2)
        cv2.rectangle(img, (x1 + t, y2 - ln), (x1 + ln, y2 - t), color, 2)
        cv2.rectangle(img, (x2 - ln, y2 - ln), (x2 - t, y2 - t), color, 2)
    cv2.rectangle(img, (x1, y1), (x2, y2), color, 1)

    tag = f"{det.label} {det.conf*100:.0f}%"
    if show_models and len(det.models) > 1:
        tag += f" [{len(det.models)}]"
    (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
    ty = max(0, y1 - th - 6)
    cv2.rectangle(img, (x1, ty), (x1 + tw + 8, ty + th + 8), color, -1)
    cv2.putText(img, tag, (x1 + 4, ty + th + 2), cv2.FONT_HERSHEY_SIMPLEX,
                0.55, (0, 0, 0), 2, cv2.LINE_AA)
    return img


def draw_hud(img, lines, severity=None):
    """Semi-transparent bar across the bottom holding status strings."""
    h, w = img.shape[:2]
    bar_h = 26 * max(1, len(lines)) + 12
    y0 = max(0, h - bar_h)
    overlay = img.copy()
    cv2.rectangle(overlay, (0, y0), (w, h), (0, 0, 0), -1)
    cv2.addWeighted(overlay, config.HUD_ALPHA / 255.0, img,
                    1 - config.HUD_ALPHA / 255.0, 0, img)

    if severity:
        color = config.SEVERITY_COLOR.get(severity, (255, 255, 255))
        cv2.rectangle(img, (0, y0 - 4), (w, y0), color, -1)

    y = y0 + 6
    for line in lines:
        put_ltr(img, line, (10, y + 16), scale=0.55, color=(230, 230, 230))
        y += 26
    return img


def banner(img, text, severity):
    """Big top strip used while a DANGER alert is live."""
    h, w = img.shape[:2]
    color = config.SEVERITY_COLOR.get(severity, (255, 255, 255))
    cv2.rectangle(img, (0, 0), (w, 46), color, -1)
    cv2.putText(img, text, (12, 32), cv2.FONT_HERSHEY_DUPLEX, 0.9, (0, 0, 0),
                2, cv2.LINE_AA)
    return img
