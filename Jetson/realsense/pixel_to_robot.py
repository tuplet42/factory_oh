"""Coordinate-only converter for homography_calibration.py candidates."""
import argparse
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent


class PixelToRobot:
    def __init__(self, calibration_dir=None):
        directory = Path(calibration_dir) if calibration_dir else ROOT / "calibration"
        self.h = np.load(directory / "homography_candidate.npy", allow_pickle=False)
        with (directory / "homography_candidate.json").open(encoding="utf-8") as file:
            self.metadata = json.load(file)

        if (self.h.shape != (3, 3) or not np.isfinite(self.h).all()
                or np.linalg.matrix_rank(self.h) != 3):
            raise ValueError("invalid_homography")
        if self.metadata.get("direction") != "pixel_uv_to_robot_xy_mm":
            raise ValueError("invalid_calibration_direction")

        matrix = np.asarray(self.metadata.get("matrix"), dtype=float)
        if matrix.shape != (3, 3) or not np.allclose(matrix, self.h, rtol=1e-9, atol=1e-12):
            raise ValueError("calibration_matrix_mismatch")

        size = self.metadata.get("image_size")
        if (not isinstance(size, list) or len(size) != 2
                or any(type(v) is not int or v <= 0 for v in size)):
            raise ValueError("invalid_calibration_image_size")
        self.width, self.height = size

        self.hull = np.asarray(self.metadata.get("pixel_hull"), dtype=float)
        if (self.hull.ndim != 2 or self.hull.shape[1] != 2 or len(self.hull) < 3
                or not np.isfinite(self.hull).all()):
            raise ValueError("invalid_calibration_hull")
        if (np.any(self.hull < 0) or np.any(self.hull[:, 0] >= self.width)
                or np.any(self.hull[:, 1] >= self.height)):
            raise ValueError("invalid_calibration_hull")
        self.edges = np.roll(self.hull, -1, axis=0) - self.hull
        following = np.roll(self.edges, -1, axis=0)
        turns = self.edges[:, 0] * following[:, 1] - self.edges[:, 1] * following[:, 0]
        if not (np.all(turns > 0) or np.all(turns < 0)):
            raise ValueError("invalid_calibration_hull")
        self.orientation = 1 if np.all(turns > 0) else -1

    def transform(self, u, v):
        point = np.asarray([u, v], dtype=float)
        if point.shape != (2,) or not np.isfinite(point).all():
            raise ValueError("invalid_pixel")
        u, v = point
        if not (0 <= u < self.width and 0 <= v < self.height):
            raise ValueError("pixel_outside_image")

        delta = point - self.hull
        cross = self.edges[:, 0] * delta[:, 1] - self.edges[:, 1] * delta[:, 0]
        if np.any(self.orientation * cross < -1e-7):
            raise ValueError("outside_calibration_area")

        q = self.h @ np.array([u, v, 1.0])
        if not np.isfinite(q).all() or abs(q[2]) < 1e-10:
            raise ValueError("invalid_projection")
        xy = q[:2] / q[2]
        if not np.isfinite(xy).all():
            raise ValueError("invalid_projection")
        # Coordinate generation only; does not approve or execute a motion.
        return float(xy[0]), float(xy[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--u", type=float, required=True)
    parser.add_argument("--v", type=float, required=True)
    parser.add_argument("--calibration-dir", type=Path)
    args = parser.parse_args()
    try:
        x, y = PixelToRobot(args.calibration_dir).transform(args.u, args.v)
        result = {"status": "coordinate_generated", "execution_allowed": False,
                  "pixel": {"u": args.u, "v": args.v},
                  "robot_xy": {"x": round(x, 2), "y": round(y, 2), "unit": "mm"},
                  "reason": None}
    except (OSError, ValueError, TypeError, np.linalg.LinAlgError) as exc:
        print(json.dumps({"status": "rejected", "execution_allowed": False,
                          "reason": str(exc)}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())