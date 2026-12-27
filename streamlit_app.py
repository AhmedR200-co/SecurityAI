# -*- coding: utf-8 -*-
"""
Streamlit demo for SecurityAI — unified multi-model YOLOv8 security monitor.

Run locally:   streamlit run streamlit_app.py
The app uses the real project modules (config / engines / ui). Because the
`.pt` weights are git-ignored, live detection only turns on when the weight
files are present under models/ — otherwise it shows the real configuration.
"""
import os

import cv2
import numpy as np
import streamlit as st

import config

st.set_page_config(page_title="SecurityAI — Demo", page_icon="🛡️", layout="wide")

st.title("🛡️ SecurityAI — Multi-Model Security Monitor")
st.caption("YOLOv8 weapon / behavior / knife detection · runs offline on CPU · no cloud")

# ── sidebar settings ──────────────────────────────────────────────────────────
st.sidebar.header("Settings")
names = list(config.MODELS.keys())
picked = st.sidebar.multiselect("Models to run", names, default=list(config.DEFAULT_MODELS))
conf = st.sidebar.slider("Confidence floor", 0.05, 0.95, float(config.CONF_THRESHOLD), 0.05)

weights_present = {
    n: os.path.exists(os.path.join(config.MODELS_DIR, spec["file"]))
    for n, spec in config.MODELS.items()
}
if not any(weights_present.values()):
    st.info(
        "⚠️ Model weights (`*.pt`) are git-ignored and not in this repository, so live "
        "detection is disabled in this demo. Drop the `.pt` files into `models/` to run "
        "real inference. Everything below is the project's actual configuration."
    )

# ── model registry (real data from config.py) ─────────────────────────────────
with st.expander("Model registry & severity rules", expanded=not any(weights_present.values())):
    for n, spec in config.MODELS.items():
        state = "weights ✓" if weights_present[n] else "weights ✗"
        st.markdown(f"**`{n}`** — {spec['title']}  ·  {state}")
        rows = [{"class": c, "severity": s} for c, s in spec["classes"].items()]
        st.dataframe(rows, use_container_width=True, hide_index=True)

# ── image test ────────────────────────────────────────────────────────────────
st.subheader("Test a frame")
img_file = st.file_uploader("Upload an image (jpg / png / bmp / webp)",
                            type=["jpg", "jpeg", "png", "bmp", "webp"])
if img_file is not None:
    data = np.frombuffer(img_file.read(), np.uint8)
    frame = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if frame is None:
        st.error("Could not decode that image.")
    else:
        want_run = bool(picked) and all(weights_present.get(n, False) for n in picked)
        if not want_run:
            st.warning("Selected model weights are missing — showing the original image only.")
            st.image(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), caption="Original")
        else:
            try:
                from engines import MultiModelDetector
                from ui import overlay

                det = MultiModelDetector(picked, conf=conf)
                dets = det.detect(frame.copy())
                for d in dets:
                    overlay.draw_box(frame, d)
                st.image(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), caption="Annotated")
                if dets:
                    st.success(f"{len(dets)} detection(s) above confidence {conf:.2f}")
                    st.dataframe(
                        [{"label": getattr(d, "label", "?"),
                          "conf": round(float(getattr(d, "conf", 0.0)), 3)} for d in dets],
                        use_container_width=True, hide_index=True,
                    )
                else:
                    st.write("Nothing detected above the confidence floor.")
            except Exception as exc:  # surface real errors instead of faking output
                st.error(f"Detection failed: {exc}")

st.caption("SecurityAI · New Assiut Technological University · graduation project")
