# -*- coding: utf-8 -*-
"""
Local event logging - CSV for Excel plus JSONL for machine parsing.
Nothing leaves the machine; this replaces the Firebase path.
"""

import csv
import json
import os
import time
from datetime import datetime

import config

FIELDS = ["timestamp", "date", "time", "event_type", "severity",
          "label", "accuracy_pct", "models", "location", "frame"]


class EventLogger:
    def __init__(self, logs_dir=None, basename="events"):
        self.logs_dir = logs_dir or config.LOGS_DIR
        os.makedirs(self.logs_dir, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d")
        self.csv_path = os.path.join(self.logs_dir, f"{basename}_{stamp}.csv")
        self.jsonl_path = os.path.join(self.logs_dir, f"{basename}_{stamp}.jsonl")
        self.count = 0
        self._is_new = not os.path.exists(self.csv_path)
        self._fh = open(self.csv_path, "a", newline="", encoding="utf-8-sig")
        self._writer = csv.DictWriter(self._fh, fieldnames=FIELDS)
        if self._is_new:
            self._writer.writeheader()
            self._fh.flush()

    # ── writing ──────────────────────────────────────────────
    def _row(self, event_type, severity, label, accuracy, models, frame_no):
        now = datetime.now()
        return {
            "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
            "date": now.strftime("%Y-%m-%d"),
            "time": now.strftime("%H:%M:%S"),
            "event_type": event_type,
            "severity": severity,
            "label": label,
            "accuracy_pct": f"{accuracy:.1f}" if accuracy is not None else "",
            "models": "+".join(models) if models else "",
            "location": config.LOCATION,
            "frame": frame_no,
        }

    def log_detection(self, det, frame_no):
        row = self._row("Alert", det.severity, det.label, det.conf * 100,
                        det.models, frame_no)
        self._write(row, det)
        return row

    def log_safe(self, frame_no, active_models):
        row = self._row("AllClear", config.INFO, "no threats",
                        None, active_models, frame_no)
        self._write(row, None)
        return row

    def log_session(self, note, active_models, extra=None):
        row = self._row("Session", config.INFO, note, None, active_models, -1)
        if extra:
            row.update(extra)
        self._write(row, None)
        return row

    def _write(self, row, det):
        self._writer.writerow(row)
        self._fh.flush()
        payload = dict(row)
        if det is not None:
            payload["box"] = [int(v) for v in det.box]
        with open(self.jsonl_path, "a", encoding="utf-8") as jf:
            jf.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self.count += 1

    # ── reading back ─────────────────────────────────────────
    def summary(self):
        if not os.path.exists(self.jsonl_path):
            return {}
        tally = {}
        with open(self.jsonl_path, encoding="utf-8") as jf:
            for line in jf:
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if item.get("event_type") != "Alert":
                    continue
                key = item["label"]
                tally[key] = tally.get(key, 0) + 1
        return tally

    def close(self):
        try:
            self._fh.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
