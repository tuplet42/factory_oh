"""Jetson service linking realsense pick_target to the supervised Dobot controller.

Place in ~/ssafy_ws/dobot_ws. Default execution is PREVIEW only.
This file is not a second TCP server.
"""
import fcntl
import argparse
from contextlib import redirect_stdout
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time

from dobot_controller import load_config, validate_config, build_pick_place_steps
from dobot_test_common import (
    preview, open_usb, close_usb, check_alarms, check_suction, near, run_steps,
)

ROOT = Path(__file__).resolve().parent
REAL_SENSE = ROOT.parent / "realsense"
CONFIG = ROOT / "magician.json"
COLORS = {"red", "orange", "yellow", "green", "blue", "purple"}
FRAME_MAX_AGE = 3.0


class ServiceError(RuntimeError):
    pass


def live_target(color):
    """Check one exact live snapshot and the candidate used for its XY."""
    import cv2
    import numpy as np

    # Existing modules use sibling (non-package) imports.
    if str(REAL_SENSE) not in sys.path:
        sys.path.insert(0, str(REAL_SENSE))
    from pick_target import get_pick_target, IMAGE_PATH

    try:
        with Path(IMAGE_PATH).open("rb") as f:
            timestamp = os.fstat(f.fileno()).st_mtime
            image_bytes = f.read()
    except OSError as exc:
        raise ServiceError("frame_missing") from exc

    age = time.time() - timestamp
    if not 0 <= age <= FRAME_MAX_AGE:
        raise ServiceError("frame_stale")
    image = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ServiceError("frame_read_error")

    calibration_dir = REAL_SENSE / "calibration"
    try:
        report = json.loads((calibration_dir / "homography_candidate.json").read_text(encoding="utf-8"))
        h = np.load(calibration_dir / "homography_candidate.npy", allow_pickle=False)
    except FileNotFoundError as exc:
        raise ServiceError("homography_missing") from exc

    if (h.shape != (3, 3) or not np.isfinite(h).all()
            or not np.allclose(h, np.asarray(report["matrix"], dtype=float))):
        raise ServiceError("calibration_matrix_mismatch")
    if report.get("image_size") != [image.shape[1], image.shape[0]]:
        raise ServiceError("calibration_image_size_mismatch")
    if report.get("direction") != "pixel_uv_to_robot_xy_mm":
        raise ServiceError("calibration_direction_mismatch")

    # Explicit image_path disables pick_target's own live-age check.
    # We checked the exact source snapshot above, and check its age again below.
    with tempfile.TemporaryDirectory(prefix="dobot_snapshot_") as tmp:
        snapshot = Path(tmp) / "latest.jpg"
        snapshot.write_bytes(image_bytes)
        result = get_pick_target(color, image_path=str(snapshot))

    if result.get("status") != "coordinate_generated":
        return result

    if time.time() - timestamp > FRAME_MAX_AGE:
        raise ServiceError("frame_stale")

    pixel = result.get("pixel") or {}
    u, v = float(pixel["u"]), float(pixel["v"])
    hull = np.asarray(report["pixel_hull"], dtype=np.float32)
    if (hull.ndim != 2 or hull.shape[1] != 2 or len(hull) < 3
            or not np.isfinite(hull).all()):
        raise ServiceError("invalid_calibration_hull")
    if cv2.pointPolygonTest(hull, (u, v), False) < 0:
        raise ServiceError("outside_calibration_area")

    q = h @ np.array([u, v, 1.0])
    if not np.isfinite(q).all() or abs(q[2]) < 1e-10:
        raise ServiceError("invalid_projection")
    expected = q[:2] / q[2]
    xy = result.get("robot_xy") or {}
    actual = np.asarray([xy["x"], xy["y"]], dtype=float)
    # pick_target rounds its result to two decimal places.
    if not np.allclose(actual, expected, rtol=0, atol=.011):
        raise ServiceError("pixel_to_robot_matrix_mismatch")
    return result


def live_target_retry(color, attempts=3, delay=0.5):

    result = None

    for i in range(attempts):

        try:

            result = live_target(color)

        except ServiceError as exc:

            if str(exc) not in (
                "frame_stale",
                "frame_read_error"
            ):
                raise

            result = {
                "status": "rejected",
                "color": color,
                "reason": str(exc)
            }

        if result.get("status") == "coordinate_generated":

            print(
                f"[VISION] Detection success "
                f"({i + 1}/{attempts})",
                flush=True
            )

            return result

        reason = result.get("reason")

        print(
            f"[VISION] Detection failed "
            f"({i + 1}/{attempts}): {reason}",
            flush=True
        )

        # Do not bypass ambiguity or calibration rejection
        if reason not in (
            "not_found",
            "frame_stale",
            "frame_read_error"
        ):
            return result

        if i < attempts - 1:
            time.sleep(delay)

    return result


def prepare_dobot(color, config_path=CONFIG, *, target_provider=live_target_retry):
    """Return a validated plan without opening USB or moving the robot."""
    if color not in COLORS:
        raise ServiceError("unsupported_color")
    config = load_config(config_path)
    validate_config(config)
    target = target_provider(color)
    if not isinstance(target, dict) or target.get("status") != "coordinate_generated":
        reason = target.get("reason") if isinstance(target, dict) else None
        raise ServiceError(str(reason or "coordinate_generation_failed"))
    if target.get("color") != color:
        raise ServiceError("target_color_mismatch")
    xy = target.get("robot_xy") or {}
    if xy.get("unit") != "mm":
        raise ServiceError("invalid_coordinate_unit")
    x, y = xy.get("x"), xy.get("y")
    start, steps, ratio = build_pick_place_steps(config, x, y)
    return config, target, start, steps, ratio


def result_payload(task_id, color, status, reason=None, target=None):
    result = {"type": "dobot_result", "task_id": task_id, "color": color,
              "status": status, "reason": reason}
    if target is not None:
        result["pixel"] = target.get("pixel")
        result["robot_xy"] = target.get("robot_xy")
    return result


def validate_auto_region(config, target):

    xy = target["robot_xy"]

    x = xy["x"]
    y = xy["y"]

    regions = config.get("approved_pick_regions", [])

    for region in regions:

        lo = region["min"]
        hi = region["max"]

        if lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1]:
            return

    raise ServiceError("outside_approved_auto_region")


def target_distance(a, b):

    pa = a["robot_xy"]
    pb = b["robot_xy"]

    return math.hypot(
        pa["x"] - pb["x"],
        pa["y"] - pb["y"]
    )


def make_auto_verifier(config, target):

    xy = target["robot_xy"]

    expected_poses = [
        (
            xy["x"],
            xy["y"],
            config["above_pick_z"],
            config["pick_r"]
        ),
        tuple(config["drop"])
    ]

    verification_index = 0

    def verify(usb, step, deadline):

        nonlocal verification_index

        if time.monotonic() >= deadline:
            raise TimeoutError("verification deadline")

        check_alarms(usb)

        if verification_index >= len(expected_poses):
            raise ServiceError("unexpected verification step")

        expected = expected_poses[verification_index]

        if not near(usb.pose(), expected):
            raise ServiceError("verification_pose_mismatch")

        check_suction(usb, True)

        print(
            f"[AUTO] Check {verification_index + 1}: "
            "pose and suction command state verified",
            flush=True
        )

        verification_index += 1

    return verify


def service(
    task_id,
    color,
    config_path=CONFIG,
    *,
    execute=False,
    auto=False,
    approved=False,
    target_provider=live_target_retry
):

    target = None
    usb = None
    lock_file = None
    motion_started = False

    try:

        config, target, start, steps, ratio = prepare_dobot(
            color,
            config_path,
            target_provider=target_provider
        )

        if auto:
            if execute and config.get("auto_enabled") is not True:
                raise ServiceError("automatic_execution_disabled")
            validate_auto_region(config, target)

        preview(steps, start, ratio)

        if not execute:
            return result_payload(
                task_id, color, "prepared", None, target
            )

        if auto and not approved:
            raise ServiceError("automatic_execution_not_approved")

        # Prevent concurrent service execution
        lock_file = (ROOT / ".dobot.lock").open("a")

        try:
            fcntl.flock(
                lock_file,
                fcntl.LOCK_EX | fcntl.LOCK_NB
            )
        except BlockingIOError as exc:
            raise ServiceError("dobot_busy") from exc

        usb = open_usb(config["port"])

        actual = usb.pose()

        check_alarms(usb)

        if not near(actual, start):
            raise ServiceError("not_at_park")

        if not auto:

            print(
                "Confirm measured path, exclusive USB access, "
                "physical stop provision, stationary equipment."
            )

            if input(
                "Type RUN to execute: "
            ).strip() != "RUN":
                raise ServiceError("operator_cancelled")

        else:

            check_suction(usb, False)

            print("[AUTO] Execution approved")

        # Re-acquire the latest target before motion
        config2, target2, start2, steps2, ratio2 = prepare_dobot(
            color,
            config_path,
            target_provider=target_provider
        )

        if (
            config2 != config
            or start2 != start
            or ratio2 != ratio
        ):
            raise ServiceError("configuration_changed")

        if auto:

            validate_auto_region(config2, target2)

            # Reject excessive target movement
            if target_distance(target, target2) > 2.0:
                raise ServiceError("target_moved_before_execution")

        elif steps2 != steps:

            raise ServiceError(
                "target_or_config_changed_after_approval"
            )

        check_alarms(usb)

        if not near(usb.pose(), actual):
            raise ServiceError("pose_changed_after_approval")

        target = target2

        motion_started = True

        if auto:
            verifier = make_auto_verifier(config2, target2)

            run_steps(
                usb,
                steps2,
                ratio2,
                verify_callback=verifier
            )

        else:
            run_steps(usb, steps2, ratio2)

        check_alarms(usb)

        if not near(usb.pose(), start2):
            raise ServiceError("park_not_reached")

        if auto:

            check_suction(usb, False)

            result = result_payload(
                task_id,
                color,
                "motion_completed",
                None,
                target2
            )

            result["physical_completion_verified"] = False

            return result

        if input(
            "Confirm block deposited and Dobot safely clear. "
            "Type CONFIRM: "
        ).strip() != "CONFIRM":

            raise ServiceError("physical_completion_unconfirmed")

        return result_payload(
            task_id,
            color,
            "completed",
            None,
            target2
        )

    except (KeyboardInterrupt, EOFError):

        result = result_payload(
            task_id,
            color,
            "failed",
            "operator_interrupted",
            target
        )

        result["motion_started"] = motion_started

        return result

    except Exception as exc:

        print(f"[ERROR] {exc}", file=sys.stderr)

        result = result_payload(
            task_id,
            color,
            "failed",
            str(exc),
            target
        )

        result["motion_started"] = motion_started

        return result

    finally:

        try:
            if usb is not None:
                close_usb(usb)
        finally:
            if lock_file is not None:
                lock_file.close()


def main():

    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument(
        "--color",
        required=True,
        choices=sorted(COLORS)
    )

    parser.add_argument(
        "--task-id",
        default="local-test"
    )

    parser.add_argument(
        "--config",
        type=Path,
        default=CONFIG
    )

    parser.add_argument(
        "--execute",
        action="store_true"
    )

    parser.add_argument(
        "--auto",
        action="store_true",
        help="Enable supervised automatic cycle without keyboard prompts"
    )

    args = parser.parse_args()

    with redirect_stdout(sys.stderr):

        result = service(
            args.task_id,
            args.color,
            args.config,
            execute=args.execute,
            auto=args.auto,
            approved=args.auto and args.execute
        )

    print(json.dumps(result, ensure_ascii=False, indent=2))

    return 1 if result["status"] == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())