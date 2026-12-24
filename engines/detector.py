# -*- coding: utf-8 -*-
"""
Multi-model YOLO detector.

Loads any number of ultralytics checkpoints, runs them over the same frame and
merges overlapping boxes so a knife found by three models is reported once.
"""

import os
import time

import numpy as np
from ultralytics import YOLO

import config


class Detection:
    """A single merged object found in one frame."""

    __slots__ = ("cls", "conf", "box", "severity", "models", "label")

    def __init__(self, cls, conf, box, severity, models, label):
        self.cls = cls
        self.conf = conf
        self.box = box              # x1, y1, x2, y2  (pixels)
        self.severity = severity
        self.models = models         # which model names voted for it
        self.label = label

    @property
    def key(self):
        """Identity used by the alert cooldown."""
        return (self.label, tuple(self.models))

    def __repr__(self):
        x1, y1, x2, y2 = [int(v) for v in self.box]
        return (f"{self.label} {self.conf*100:.0f}% [{x1},{y1}-{x2},{y2}] "
                f"{self.severity} <- {'+'.join(self.models)}")


class ModelBundle:
    """One loaded checkpoint plus its resolved class table."""

    def __init__(self, name, path, yolo, class_map):
        self.name = name
        self.path = path
        self.yolo = yolo
        self.class_map = class_map

    def severity_for(self, class_name):
        return self.class_map.get(class_name, config.IGNORE)

    def summary(self):
        known = [c for c, s in self.class_map.items() if s != config.IGNORE]
        ignored = [c for c, s in self.class_map.items() if s == config.IGNORE]
        return known, ignored


def _iou(a, b):
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


class MultiModelDetector:
    """Load N models and run them as one pipeline."""

    def __init__(self, model_names=None, conf=None):
        self.conf = config.CONF_THRESHOLD if conf is None else conf
        names = model_names or list(config.DEFAULT_MODELS)
        if "all" in names:
            names = list(config.MODELS.keys())

        self.bundles = []
        self.errors = {}
        for name in names:
            if name not in config.MODELS:
                self.errors[name] = "unknown model name"
                continue
            spec = config.MODELS[name]
            path = os.path.join(config.MODELS_DIR, spec["file"])
            if not os.path.exists(path):
                self.errors[name] = f"missing file {path}"
                continue
            t0 = time.time()
            yolo = YOLO(path)
            bundle = ModelBundle(name, path, yolo, dict(spec["classes"]))
            self.bundles.append(bundle)
            print(f"[ok] {name:15s} loaded in {time.time()-t0:.1f}s "
                  f"({len(bundle.summary()[0])} usable classes)")

        if not self.bundles:
            raise RuntimeError(
                "No model could be loaded. Check models/ and config.MODELS. "
                f"Errors: {self.errors}"
            )

    # ── introspection ────────────────────────────────────────
    def active_names(self):
        return [b.name for b in self.bundles]

    def toggle(self, name):
        """Enable/disable a model at runtime; returns True on success."""
        spec = config.MODELS.get(name)
        if spec is None:
            return False
        existing = next((b for b in self.bundles if b.name == name), None)
        if existing:
            self.bundles.remove(existing)
            return True
        path = os.path.join(config.MODELS_DIR, spec["file"])
        if not os.path.exists(path):
            return False
        try:
            self.bundles.append(
                ModelBundle(name, path, YOLO(path), dict(spec["classes"]))
            )
            return True
        except Exception:
            return False

    # ── inference ────────────────────────────────────────────
    def detect(self, frame_bgr):
        """Run every active model on the frame and return merged Detection list."""
        raw = []
        for bundle in self.bundles:
            results = bundle.yolo.predict(
                source=frame_bgr,
                conf=self.conf,
                iou=config.IOU_THRESHOLD,
                imgsz=config.IMGSZ,
                device=config.DEVICE,
                verbose=False,
            )
            for res in results:
                if res.boxes is None:
                    continue
                for box in res.boxes:
                    cls_id = int(box.cls[0])
                    cls_name = bundle.yolo.names.get(cls_id, str(cls_id))
                    severity = bundle.severity_for(cls_name)
                    if severity == config.IGNORE:
                        continue
                    x1, y1, x2, y2 = [float(v) for v in box.xyxy[0].tolist()]
                    raw.append({
                        "cls": cls_id,
                        "conf": float(box.conf[0]),
                        "box": (x1, y1, x2, y2),
                        "severity": severity,
                        "model": bundle.name,
                        "label": cls_name,
                    })

        return self._merge(raw)

    def _merge(self, raw):
        """Collapse same-class boxes that overlap across models."""
        raw.sort(key=lambda d: -d["conf"])
        merged = []
        for det in raw:
            target = None
            for cand in merged:
                if cand.label != det["label"]:
                    continue
                if _iou(cand.box, det["box"]) >= config.CROSS_IOU:
                    target = cand
                    break
            if target is None:
                merged.append(Detection(
                    cls=det["cls"],
                    conf=det["conf"],
                    box=det["box"],
                    severity=det["severity"],
                    models=[det["model"]],
                    label=det["label"],
                ))
            else:
                target.models.append(det["model"])
                # agreement between models raises trust, capped at 0.99
                target.conf = min(0.99, target.conf + det["conf"] * 0.1)
                if _SEV_RANK[det["severity"]] > _SEV_RANK[target.severity]:
                    target.severity = det["severity"]
        merged.sort(key=lambda d: (-_SEV_RANK[d.severity], -d.conf))
        return merged


_SEV_RANK = {config.INFO: 0, config.WARNING: 1, config.DANGER: 2}


def benchmark(detector, frames=20, size=(640, 480)):
    """Measure real throughput on synthetic frames."""
    blank = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    detector.detect(blank)                      # warm up
    t0 = time.perf_counter()
    for _ in range(frames):
        detector.detect(blank)
    dt = (time.perf_counter() - t0) / frames
    return dt, 1.0 / dt if dt > 0 else 0.0
