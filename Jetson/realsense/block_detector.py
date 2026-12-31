import argparse
import json
from pathlib import Path

import cv2
import numpy as np
import sys


IMAGE_PATH = (
    Path.home() / "ssafy_ws/vlm_ws/runtime/latest.jpg"
)

# 색상별 HSV 초기 범위
HSV_RANGES = {
    "red": [
        ((170, 90, 180), (179, 255, 255)),
        ((0, 90, 180), (5, 255, 255)),
    ],
    "orange": [
        ((7, 110, 190), (18, 255, 255)),
    ],
    "yellow": [
        ((24, 70, 190), (36, 255, 255)),
    ],
    "green": [
        ((78, 100, 110), (92, 255, 255)),
    ],
    "blue": [
        ((94, 180, 150), (107, 255, 255)),
    ],
    "purple": [
        ((110, 65, 130), (128, 200, 255)),
    ],
}

def is_block(contour):

    area = cv2.contourArea(contour)

    rect = cv2.minAreaRect(contour)
    w, h = rect[1]

    if min(w, h) == 0:
        return False

    aspect_ratio = max(w, h) / min(w, h)

    rectangularity = area / (w * h)

    hull = cv2.convexHull(contour)
    hull_area = cv2.contourArea(hull)

    if hull_area == 0:
        return False

    solidity = area / hull_area

    reasons = []

    if aspect_ratio > 1.4:
        reasons.append("aspect_ratio")

    if rectangularity < 0.75:
        reasons.append("rectangularity")

    if solidity < 0.90:
        reasons.append("solidity")

    print(
        f"[CONTOUR] "
        f"area={area:.1f}, "
        f"aspect={aspect_ratio:.3f}, "
        f"rect={rectangularity:.3f}, "
        f"solidity={solidity:.3f}, "
        f"result={reasons if reasons else 'PASS'}",
        file=sys.stderr,
        flush=True
    )

    return not reasons

def detect_block(image, color, min_area=200):

    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)

    # 1. 색상 마스크 생성
    mask = np.zeros(hsv.shape[:2], dtype=np.uint8)

    for lower, upper in HSV_RANGES[color]:
        color_mask = cv2.inRange(
            hsv,
            np.array(lower),
            np.array(upper)
        )
        mask = cv2.bitwise_or(mask, color_mask)

    # 2. 노이즈 제거
    kernel = np.ones((3, 3), np.uint8)

    mask = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN, kernel
    )
    mask = cv2.morphologyEx(
        mask, cv2.MORPH_CLOSE, kernel
    )

    # 3. Contour 추출
    contours, _ = cv2.findContours(
        mask,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )

    detections = []
    output = image.copy()

    for contour in contours:

        # 4. 면적 필터링
        area = cv2.contourArea(contour)

        if area < min_area:
            continue
        if not is_block(contour):
            continue

        # 5. 중심점 계산
        moments = cv2.moments(contour)

        if moments["m00"] == 0:
            continue

        u = int(moments["m10"] / moments["m00"])
        v = int(moments["m01"] / moments["m00"])

        x, y, w, h = cv2.boundingRect(contour)

        detections.append({
            "color": color,
            "center": [u, v],
            "bbox": [x, y, w, h],
            "area": float(area)
        })

        # 6. 결과 시각화
        cv2.rectangle(
            output,
            (x, y),
            (x + w, y + h),
            (0, 255, 0),
            2
        )

        cv2.circle(output, (u, v), 4, (0, 0, 255), -1)

        cv2.putText(
            output,
            f"{color} ({u}, {v})",
            (x, max(y - 10, 15)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (0, 255, 0),
            2
        )

    return detections, mask, output


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--color",
        required=True,
        choices=HSV_RANGES.keys()
    )

    parser.add_argument(
        "--image",
        default=str(IMAGE_PATH)
    )

    parser.add_argument(
        "--min-area",
        type=float,
        default=200
    )

    args = parser.parse_args()

    image = cv2.imread(args.image)

    if image is None:
        raise RuntimeError(
            f"Cannot read image: {args.image}"
        )

    detections, mask, output = detect_block(
        image,
        args.color,
        args.min_area
    )

    if len(detections) == 0:
        status = "not_found"
    elif len(detections) == 1:
        status = "found"
    else:
        status = "ambiguous"

    result = {
        "status": status,
        "requested_color": args.color,
        "count": len(detections),
        "detections": detections
    }

    print(json.dumps(result, indent=2))

    cv2.imwrite(f"block_mask_{args.color}.png", mask)
    cv2.imwrite(f"block_result_{args.color}.jpg", output)


if __name__ == "__main__":
    main()