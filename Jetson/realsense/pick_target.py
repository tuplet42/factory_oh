import argparse
import json
import os
import time
from pathlib import Path

import cv2
import numpy as np

from block_detector import detect_block, HSV_RANGES
from pixel_to_robot import PixelToRobot


IMAGE_PATH = (
    Path.home() / "ssafy_ws/vlm_ws/runtime/latest.jpg"
)


def get_pick_target(color, image_path=None):

    live = image_path is None
    path = Path(image_path) if image_path else IMAGE_PATH

    result = {
        "status": "rejected",
        "color": color,
        "pixel": None,
        "robot_xy": None,
        "execution_allowed": False,
        "reason": None
    }

    # 1. 이미지 및 최신성 확인
    try:

        with path.open("rb") as f:
            modified_time = os.fstat(f.fileno()).st_mtime
            image_bytes = f.read()

    except OSError:
        result["reason"] = "frame_missing"
        return result

    if live and time.time() - modified_time > 3.0:
        result["reason"] = "frame_stale"
        return result

    if not image_bytes:
        result["reason"] = "frame_read_error"
        return result

    try:
        image = cv2.imdecode(
            np.frombuffer(image_bytes, dtype=np.uint8),
            cv2.IMREAD_COLOR
        )
    except cv2.error:
        image = None

    if image is None:
        result["reason"] = "frame_read_error"
        return result

    # 2. 블록 검출
    detections, _, _ = detect_block(image, color)

    if len(detections) == 0:
        result["reason"] = "not_found"
        return result

    if len(detections) > 1:
        result["reason"] = "ambiguous"
        return result

    # 3. 픽셀 중심 좌표 확보
    u, v = detections[0]["center"]

    result["pixel"] = {
        "u": u,
        "v": v
    }

    # 4. Dobot 좌표 변환
    try:

        converter = PixelToRobot()
        x, y = converter.transform(u, v)

    except FileNotFoundError:

        result["status"] = "calibration_required"
        result["reason"] = "homography_missing"

        return result

    except (ValueError, OSError, cv2.error) as e:

        result["reason"] = str(e)
        return result

    # 5. 변환 결과 반환
    result["status"] = "coordinate_generated"

    result["robot_xy"] = {
        "x": round(x, 2),
        "y": round(y, 2),
        "unit": "mm"
    }

    return result


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--color",
        required=True,
        choices=HSV_RANGES.keys()
    )

    parser.add_argument(
        "--image",
        default=None
    )

    args = parser.parse_args()

    result = get_pick_target(
        args.color,
        args.image
    )

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()