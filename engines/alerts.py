# -*- coding: utf-8 -*-
"""
Alert layer: decides when a detection is worth reporting and how loud to be.

Rules
-----
* Every (label, models) pair has its own cooldown so the same knife does not
  spam the log 30 times a second.
* A new, more severe label always fires immediately.
* Beeping runs on a daemon thread so the video loop never stalls.
"""

import threading
import time

import config

try:                        # Windows only - silently absent elsewhere
    import winsound
except ImportError:
    winsound = None


class AlertManager:
    def __init__(self, cooldown=None, safe_interval=None, alarm=None):
        self.cooldown = config.COOLDOWN_SEC if cooldown is None else cooldown
        self.safe_interval = (config.SAFE_REPORT_SEC
                              if safe_interval is None else safe_interval)
        self.alarm = config.ALARM_ENABLED if alarm is None else alarm
        self._last_fire = {}
        self._last_safe = time.time()
        self._beeping = False
        self.total_alerts = 0

    # ── core ─────────────────────────────────────────────────
    def evaluate(self, detections):
        """Return the detections that should produce a fresh alert right now."""
        now = time.time()
        fresh = []
        for det in detections:
            last = self._last_fire.get(det.key, 0.0)
            if now - last >= self.cooldown:
                self._last_fire[det.key] = now
                fresh.append(det)
        return fresh

    def worst(self, detections):
        """Highest severity present in the frame, or None."""
        order = [config.DANGER, config.WARNING, config.INFO]
        for sev in order:
            hit = [d for d in detections if d.severity == sev]
            if hit:
                return sev, hit
        return None, []

    def should_log_safe(self):
        """True when the scene has been quiet long enough to write an 'all clear'."""
        now = time.time()
        if now - self._last_safe >= self.safe_interval:
            self._last_safe = now
            return True
        return False

    # ── output ───────────────────────────────────────────────
    def raise_alarm(self, det):
        self.total_alerts += 1
        print(f"  !! [{config.SEVERITY_AR.get(det.severity, det.severity)}] "
              f"{det.label}  {det.conf*100:.1f}%  "
              f"({' + '.join(det.models)})")
        if self.alarm and det.severity == config.DANGER:
            self._beep()

    def _beep(self):
        if winsound is None or self._beeping:
            return
        self._beeping = True

        def play():
            try:
                for _ in range(3):
                    winsound.Beep(config.ALARM_HZ, config.ALARM_MS)
                    time.sleep(0.08)
            finally:
                self._beeping = False

        threading.Thread(target=play, daemon=True).start()
