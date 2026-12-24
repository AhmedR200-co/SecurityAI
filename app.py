# -*- coding: utf-8 -*-
"""
SecurityAI - unified multi-model monitor
========================================

Runs any combination of the YOLOv8 checkpoints in models/ over a webcam,
video file, image or stream URL, merges their boxes, sounds the alarm and
writes every event to a local log.

Quick start
-----------
    python app.py --list                     show available models
    python app.py                            interactive menu
    python app.py --source 0                 live webcam, default models
    python app.py --models all               every model at once
    python app.py --models weapon --source clip.mp4 --record
    python app.py --image test.jpg           single-shot detection
    python app.py --bench                    measure CPU throughput
"""

import argparse
import os
import sys
import time
from datetime import datetime

import cv2

import config
from engines import AlertManager, EventLogger, MultiModelDetector
from ui import overlay


# ─────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────
def build_parser():
    p = argparse.ArgumentParser(
        prog="app.py",
        description="Multi-model YOLO security monitor",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--models", default=None,
                   help="comma separated: weapon,behavior,knife_handling,security,all")
    p.add_argument("--source", default=None,
                   help="webcam index, video/image path, or stream URL")
    p.add_argument("--conf", type=float, default=config.CONF_THRESHOLD,
                   help=f"confidence floor (default {config.CONF_THRESHOLD})")
    p.add_argument("--imgsz", type=int, default=config.IMGSZ,
                   help=f"inference size, lower is faster (default {config.IMGSZ})")
    p.add_argument("--cooldown", type=float, default=config.COOLDOWN_SEC,
                   help=f"seconds between repeat alerts (default {config.COOLDOWN_SEC})")
    p.add_argument("--record", action="store_true", help="save the annotated video")
    p.add_argument("--frames", type=int, default=None,
                   help="stop after N frames (useful for quick tests)")
    p.add_argument("--no-window", action="store_true", help="headless run, console only")
    p.add_argument("--no-alarm", action="store_true", help="disable the beep")
    p.add_argument("--list", action="store_true", help="print the model registry and exit")
    p.add_argument("--bench", action="store_true", help="benchmark inference speed and exit")
    p.add_argument("--image", default=None, help="run one frame on an image and exit")
    return p


def list_models():
    print("\n=== Model registry ===")
    width = max(len(n) for n in config.MODELS) + 2
    for name, spec in config.MODELS.items():
        path = os.path.join(config.MODELS_DIR, spec["file"])
        state = "present" if os.path.exists(path) else "MISSING"
        print(f"\n{name:<{width}} {spec['title']}  [{state}]")
        print(f"{' ' * width} file: {path}")
        for cls, sev in spec["classes"].items():
            mark = "  (ignored)" if sev == config.IGNORE else ""
            print(f"{' ' * width}   - {cls:<18} {sev}{mark}")
    print(f"\nDefault set when nothing is chosen: {', '.join(config.DEFAULT_MODELS)}")
    print(f"Device: {config.DEVICE} | CUDA available: {_cuda()}\n")


def _cuda():
    try:
        import torch
        return torch.cuda.is_available()
    except Exception:
        return False


def interactive_source():
    print("\nChoose a video source:")
    print("  1 - Webcam 0")
    print("  2 - Webcam 1")
    print("  3 - Video file / stream URL")
    print("  4 - Single image")
    choice = input("Selection [1]: ").strip() or "1"
    if choice == "1":
        return 0
    if choice == "2":
        return 1
    if choice in ("3", "4"):
        return input("Path or URL: ").strip()
    return 0


def open_source(source):
    """Normalise whatever the user typed into something cv2.VideoCapture accepts."""
    if isinstance(source, int):
        return source
    text = str(source).strip().strip('"').strip("'")
    if text.isdigit():
        return int(text)
    if text.lower().endswith((".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif")):
        if not os.path.exists(text):
            raise FileNotFoundError(text)
    return text


# ─────────────────────────────────────────────────────────────
# Single image
# ─────────────────────────────────────────────────────────────
def run_image(detector, alerts, logger, image_path, out_dir=None):
    frame = cv2.imread(image_path)
    if frame is None:
        print(f"[!] Could not read image: {image_path}")
        return
    t0 = time.perf_counter()
    detections = detector.detect(frame)
    ms = (time.perf_counter() - t0) * 1000

    print(f"\nImage : {image_path}")
    print(f"Time  : {ms:.0f} ms")
    print(f"Models: {', '.join(detector.active_names())}")
    if not detections:
        print("Result: nothing detected above the confidence floor")
    for det in detections:
        print(f"  - {det}")
        logger.log_detection(det, 0)

    for det in detections:
        overlay.draw_box(frame, det)
    severity, _ = alerts.worst(detections)
    if severity:
        overlay.banner(frame, f"{severity} - {len(detections)} object(s)", severity)
    overlay.draw_hud(
        frame,
        [f"models={','.join(detector.active_names())}  conf={detector.conf}  {ms:.0f}ms"],
        severity,
    )

    out_dir = out_dir or config.MEDIA_DIR
    out = os.path.join(out_dir,
                       "annotated_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".jpg")
    cv2.imwrite(out, frame)
    print(f"Saved : {out}\n")


# ─────────────────────────────────────────────────────────────
# Live loop
# ─────────────────────────────────────────────────────────────
def run_live(detector, alerts, logger, source, show_window=True, record=False,
             max_frames=None):
    src = open_source(source)
    cap = cv2.VideoCapture(src)
    if not cap.isOpened():
        print(f"[!] Cannot open source: {src}")
        print("    If this is the webcam, close other apps using it and retry.")
        return False

    writer = None
    if record:
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 640
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 480
        fps = cap.get(cv2.CAP_PROP_FPS) or 20
        name = os.path.join(config.MEDIA_DIR,
                            "capture_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".mp4")
        writer = cv2.VideoWriter(name, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
        print(f"[rec] writing {name}")

    logger.log_session("start", detector.active_names())
    print(f"\nMonitoring {src!r} with {', '.join(detector.active_names())}")
    print("Keys: q=quit  s=screenshot  r=record  m=toggle model  +/-=confidence  h=help\n")

    frame_no = 0
    t_last = time.perf_counter()
    fps_smooth = 0.0
    running = True
    help_until = 0.0

    while running:
        ok, frame = cap.read()
        if not ok:
            if isinstance(src, str) and not src.startswith("rtsp") and not src.startswith("http"):
                print("[i] End of file.")
            else:
                print("[!] Frame grab failed - stopping instead of spinning.")
            break

        frame_no += 1
        t0 = time.perf_counter()
        detections = detector.detect(frame)
        infer_ms = (time.perf_counter() - t0) * 1000

        now = time.perf_counter()
        inst = 1.0 / max(1e-6, now - t_last)
        t_last = now
        fps_smooth = inst if fps_smooth == 0 else (fps_smooth * 0.85 + inst * 0.15)

        for det in alerts.evaluate(detections):
            alerts.raise_alarm(det)
            logger.log_detection(det, frame_no)

        severity, hits = alerts.worst(detections)
        if severity is None and logger and alerts.should_log_safe():
            logger.log_safe(frame_no, detector.active_names())

        if show_window:
            for det in detections:
                overlay.draw_box(frame, det)
            if severity == config.DANGER:
                overlay.banner(frame, f"DANGER - {len(hits)} threat(s) detected", severity)

            status = (f"models={len(detector.active_names())} [{','.join(detector.active_names())}]"
                      f"  conf={detector.conf:.2f}  {infer_ms:.0f}ms")
            hud = [status,
                   f"frame {frame_no}  {fps_smooth:4.1f} fps   "
                   f"alerts {alerts.total_alerts}   q=quit  h=help"]
            if severity:
                hud.insert(0, f"{severity}: {', '.join(sorted({d.label for d in hits}))}")
            frame = overlay.draw_hud(frame, hud, severity)

            if time.time() < help_until:
                frame = overlay.draw_text(
                    frame,
                    "q quit | s screenshot | r record | m toggle model | + - conf",
                    (12, 60), size=16, color=(255, 255, 0), bold=True)

            cv2.imshow(config.WINDOW_NAME, frame)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                running = False
            elif key == ord("s"):
                name = os.path.join(config.MEDIA_DIR,
                                    "shot_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".jpg")
                cv2.imwrite(name, frame)
                print(f"[shot] {name}")
            elif key == ord("r"):
                if writer is None:
                    h, w = frame.shape[:2]
                    name = os.path.join(config.MEDIA_DIR, "capture_"
                                        + datetime.now().strftime("%Y%m%d_%H%M%S") + ".mp4")
                    writer = cv2.VideoWriter(name, cv2.VideoWriter_fourcc(*"mp4v"),
                                             20, (w, h))
                    print(f"[rec] -> {name}")
                else:
                    writer.release()
                    writer = None
                    print("[rec] stopped")
            elif key == ord("h"):
                help_until = time.time() + 4
            elif key in (ord("+"), ord("=")):
                detector.conf = min(0.95, detector.conf + 0.05)
                print(f"[conf] {detector.conf:.2f}")
            elif key in (ord("-"), ord("_")):
                detector.conf = max(0.05, detector.conf - 0.05)
                print(f"[conf] {detector.conf:.2f}")
            elif key == ord("m"):
                names = list(config.MODELS.keys())
                active = detector.active_names()
                target = next((n for n in names if n not in active), None)
                if target and detector.toggle(target):
                    print(f"[model] + {target}  -> {', '.join(detector.active_names())}")
                elif len(active) > 1:
                    removed = active[0]
                    detector.toggle(removed)
                    print(f"[model] - {removed}  -> {', '.join(detector.active_names())}")

        if writer is not None:
            writer.write(frame)

        if max_frames and frame_no >= max_frames:
            print(f"[i] Reached {max_frames} frames.")
            running = False

    cap.release()
    if writer is not None:
        writer.release()
    if show_window:
        cv2.destroyAllWindows()
    logger.log_session("stop", detector.active_names())
    print(f"\n[i] {frame_no} frames processed, {alerts.total_alerts} alerts raised.")
    return True


# ─────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────
def main(argv=None):
    args = build_parser().parse_args(argv)

    if args.list:
        list_models()
        return 0

    names = ([m.strip() for m in args.models.split(",") if m.strip()]
             if args.models else list(config.DEFAULT_MODELS))
    if "all" in names:
        names = list(config.MODELS.keys())
    if not args.models and sys.stdin.isatty() and not (args.image or args.bench):
        picked = input(f"Models to run {names} [Enter=keep, or comma list]: ").strip()
        if picked:
            names = [n.strip() for n in picked.split(",") if n.strip()]
            if "all" in names:
                names = list(config.MODELS.keys())

    config.IMGSZ = args.imgsz
    print(f"\nLoading {len(names)} model(s): {', '.join(names)}")
    try:
        detector = MultiModelDetector(names, conf=args.conf)
    except RuntimeError as exc:
        print(f"[!] {exc}")
        return 1

    alerts = AlertManager(cooldown=args.cooldown, alarm=not args.no_alarm)
    logger = EventLogger()

    try:
        if args.bench:
            from engines.detector import benchmark
            dt, fps = benchmark(detector)
            print(f"\nBenchmark on {config.IMGSZ}px blank frame "
                  f"({', '.join(detector.active_names())}):")
            print(f"  {dt*1000:.1f} ms/frame  ->  {fps:.2f} fps")
            print(f"  Live camera will be slower once real pixels are decoded.\n")
            return 0

        if args.image:
            run_image(detector, alerts, logger, args.image)
            return 0

        source = args.source if args.source is not None else interactive_source()
        ok = run_live(detector, alerts, logger, source,
                      show_window=not args.no_window, record=args.record,
                      max_frames=args.frames)
        return 0 if ok else 1
    finally:
        tally = logger.summary()
        if tally:
            print("\n=== Alerts recorded in today's log ===")
            for label, count in sorted(tally.items(), key=lambda kv: -kv[1]):
                print(f"  {label:<20} {count}")
        print(f"Logs: {logger.csv_path}")
        logger.close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n[i] Interrupted.")
        raise SystemExit(130)
