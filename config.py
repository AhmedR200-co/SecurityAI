# -*- coding: utf-8 -*-
"""
SecurityAI - Central configuration
All model definitions, thresholds, paths and severity rules live here.
"""

import os

# ─────────────────────────────────────────────────────────────
# PATHS
# ─────────────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(BASE_DIR, "models")
LOGS_DIR = os.path.join(BASE_DIR, "logs")
MEDIA_DIR = os.path.join(BASE_DIR, "media")

for _d in (LOGS_DIR, MEDIA_DIR):
    os.makedirs(_d, exist_ok=True)

# ─────────────────────────────────────────────────────────────
# SEVERITY LEVELS
# ─────────────────────────────────────────────────────────────
DANGER = "DANGER"      # weapon / violence  -> red + alarm
WARNING = "WARNING"    # suspicious         -> orange
INFO = "INFO"          # informational      -> green
IGNORE = "IGNORE"      # junk classes, never drawn

# BGR colours used by OpenCV
SEVERITY_COLOR = {
    DANGER: (0, 0, 255),
    WARNING: (0, 140, 255),
    INFO: (0, 200, 0),
}

SEVERITY_AR = {
    DANGER: "خطر",
    WARNING: "تحذير",
    INFO: "معلومة",
}

# ─────────────────────────────────────────────────────────────
# MODEL REGISTRY
# key = short name used on the command line
# ─────────────────────────────────────────────────────────────
MODELS = {
    "weapon": {
        "file": "weapon.pt",
        "title": "Weapon Detector",
        "classes": {
            "knife": DANGER,
            "pistol": DANGER,
        },
    },
    "behavior": {
        "file": "behavior.pt",
        "title": "Behavior / Security",
        "classes": {
            "firearm": DANGER,
            "knife": DANGER,
            "violence": DANGER,
            "masked_face": WARNING,
        },
    },
    "knife_handling": {
        "file": "knife_handling.pt",
        "title": "Knife Handling",
        "classes": {
            "knife_weapon": DANGER,
            "holding-knife": DANGER,
            "knife_original": DANGER,
            "object_violence": DANGER,
            # numeric ids came from the raw dataset export and carry no meaning
            "80": IGNORE,
            "81": IGNORE,
            "82": IGNORE,
            "83": IGNORE,
            "1": IGNORE,
        },
    },
    "security": {
        "file": "security.pt",
        "title": "General Security",
        "classes": {
            "weapon": DANGER,
            "masked_face": WARNING,
            "safe_money": INFO,
        },
    },
}

# Models enabled when the user does not choose explicitly
DEFAULT_MODELS = ("weapon", "behavior")

# ─────────────────────────────────────────────────────────────
# DETECTION TUNING
# ─────────────────────────────────────────────────────────────
CONF_THRESHOLD = 0.45        # default confidence floor
IOU_THRESHOLD = 0.45         # NMS inside a single model
CROSS_IOU = 0.35             # merge boxes coming from different models
DEVICE = "cpu"               # this machine has no CUDA

# Inference resolution is the single biggest speed lever on a CPU-only box.
# Measured on this laptop (i5-3437U, no GPU):
#   weapon,behavior @640 -> 1.4 fps     weapon,behavior @416 -> 2.7 fps
#   all four       @640 -> 0.7 fps      all four       @320 -> 2.1 fps
def _default_imgsz():
    try:
        import torch
        return 640 if torch.cuda.is_available() else 416
    except Exception:
        return 416

IMGSZ = _default_imgsz()     # override per run with --imgsz
WORKERS = 0                  # 0 keeps everything in-process (safer on Windows)

# ─────────────────────────────────────────────────────────────
# ALERTING
# ─────────────────────────────────────────────────────────────
COOLDOWN_SEC = 5.0           # per (model, class) repeat suppression
SAFE_REPORT_SEC = 30.0       # write an "all clear" row when nothing fires
ALARM_ENABLED = True         # beep through the PC speaker (winsound)
ALARM_HZ = 1200
ALARM_MS = 350

# ─────────────────────────────────────────────────────────────
# VIDEO SOURCE
# ─────────────────────────────────────────────────────────────
DEFAULT_SOURCE = 0           # first webcam
WINDOW_NAME = "SecurityAI - Multi Model Monitor"
LOCATION = "New Assiut Technological University"

# ─────────────────────────────────────────────────────────────
# DISPLAY
# ─────────────────────────────────────────────────────────────
SHOW_ARABIC_ALERT = True     # render the Arabic status line on the frame
HUD_ALPHA = 180              # 0-255, opacity of the bottom HUD bar
