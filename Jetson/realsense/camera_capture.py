import os
import time
from pathlib import Path

import cv2

DEVICE = "/dev/video4"

WIDTH = 640
HEIGHT = 480
CAPTURE_FPS = 15
SAVE_FPS = 5
JPEG_QUALITY = 85

OUTPUT = Path.home() / "ssafy_ws/vlm_ws/runtime/latest.jpg"
TEMP = OUTPUT.with_suffix(".tmp.jpg")

OUTPUT.parent.mkdir(parents=True, exist_ok=True)

cap = cv2.VideoCapture(DEVICE, cv2.CAP_V4L2)

try:
    if not cap.isOpened():
        raise RuntimeError("Failed to open camera")

    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"YUYV"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)
    cap.set(cv2.CAP_PROP_FPS, CAPTURE_FPS)

    print(f"[CAMERA] {DEVICE}")
    print(
        f"[CAMERA] "
        f"{cap.get(cv2.CAP_PROP_FRAME_WIDTH):.0f}x"
        f"{cap.get(cv2.CAP_PROP_FRAME_HEIGHT):.0f} "
        f"@ {cap.get(cv2.CAP_PROP_FPS):.1f} FPS"
    )
    print(f"[OUTPUT] {OUTPUT}")

    # Warm-up
    for _ in range(30):
        cap.read()

    interval = 1.0 / SAVE_FPS
    last_save = 0.0
    last_log = time.monotonic()
    count = 0
    failures = 0

    while True:
        ret, frame = cap.read()

        if not ret:
            failures += 1
            if failures >= 10:
                raise RuntimeError("Camera capture failed repeatedly")
            time.sleep(0.1)
            continue

        failures = 0
        now = time.monotonic()

        if now - last_save < interval:
            continue

        success = cv2.imwrite(
            str(TEMP),
            frame,
            [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY]
        )

        if not success:
            raise RuntimeError("Failed to encode JPEG")

        # 완성된 JPEG로 원자적 교체
        os.replace(TEMP, OUTPUT)

        last_save = now
        count += 1

        elapsed = now - last_log

        if elapsed >= 2.0:
            fps = count / elapsed
            size = OUTPUT.stat().st_size / 1024

            print(f"[JPEG] {fps:.1f} FPS | {size:.1f} KiB")

            count = 0
            last_log = now

except KeyboardInterrupt:
    print("\n[STOP] Camera capture stopped")

finally:
    cap.release()
    TEMP.unlink(missing_ok=True)
