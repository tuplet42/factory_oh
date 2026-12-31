"""Dynamic XY motion planning and supervised test CLI for Dobot Magician.

Supported motion profiles:
- movel: Cartesian linear movement only
- mixed: MOVJ travel + MOVL vertical approach

The XY input must already be converted and verified by camera calibration.
This module does not perform autonomous execution.
"""

import argparse
import json
import math
from pathlib import Path

from dobot_test_common import (
    MOVJ,
    MOVL,
    vector,
    move,
    execute_or_preview,
)

ROOT = Path(__file__).resolve().parent


def finite_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def pair(value):
    return (
        isinstance(value, (tuple, list))
        and len(value) == 2
        and all(finite_number(v) for v in value)
    )


def load_config(path=ROOT / "magician.json"):
    config = json.loads(
        Path(path).read_text(encoding="utf-8-sig")
    )

    if not isinstance(config, dict):
        raise ValueError("invalid config")

    return config


def validate_config(c):

    if c.get("measured") is not True:
        raise ValueError("configuration_not_measured")

    if c.get("calibration_verified") is not True:
        raise ValueError("calibration_not_verified")

    if (
        c.get("tool") != "suction"
        or c.get("motion_profile") not in ("movel", "mixed")
    ):
        raise ValueError("unsupported tool or motion profile")

    if (
        not isinstance(c.get("port"), str)
        or not c["port"].strip()
    ):
        raise ValueError("port_not_configured")

    if (
        type(c.get("ratio")) is not int
        or not 1 <= c["ratio"] <= 10
    ):
        raise ValueError("invalid speed ratio")

    for key in ("low", "high", "park", "above_drop", "drop"):
        if not vector(c.get(key)):
            raise ValueError("invalid vector: " + key)

    for key in ("pick_xy_min", "pick_xy_max"):
        if not pair(c.get(key)):
            raise ValueError("invalid pair: " + key)

    for key in ("pick_z", "pick_r", "above_pick_z"):
        if not finite_number(c.get(key)):
            raise ValueError("invalid value: " + key)

    if not all(
        lo < hi
        for lo, hi in zip(c["low"], c["high"])
    ):
        raise ValueError("invalid workspace bounds")

    if not all(
        lo < hi
        for lo, hi in zip(c["pick_xy_min"], c["pick_xy_max"])
    ):
        raise ValueError("invalid pick bounds")

    if not all(
        c["low"][i]
        <= c["pick_xy_min"][i]
        < c["pick_xy_max"][i]
        <= c["high"][i]
        for i in range(2)
    ):
        raise ValueError("pick bounds outside workspace")

    if c["above_pick_z"] <= c["pick_z"]:
        raise ValueError("above_pick must be higher than pick")

    if not (
        c["low"][2]
        <= c["pick_z"]
        < c["above_pick_z"]
        <= c["high"][2]
        and c["low"][3] <= c["pick_r"] <= c["high"][3]
    ):
        raise ValueError("pick height or rotation outside workspace")

    above = c["above_drop"]
    down = c["drop"]

    if (
        above[:2] != down[:2]
        or above[3] != down[3]
        or above[2] <= down[2]
    ):
        raise ValueError("drop requires a vertical approach")

    for key in ("park", "above_drop", "drop"):
        check_pose(c, key, c[key])


def check_pose(c, label, pose):

    if not vector(pose) or not all(
        lo <= v <= hi
        for lo, v, hi in zip(c["low"], pose, c["high"])
    ):
        raise ValueError("coordinate_out_of_range: " + label)


def build_pick_place_steps(c, x, y, motion_only=False):
    """Return start pose, motion steps and speed ratio."""

    validate_config(c)

    if not finite_number(x) or not finite_number(y):
        raise ValueError("invalid pick coordinates")

    if not all(
        lo <= v <= hi
        for lo, v, hi in zip(
            c["pick_xy_min"],
            (x, y),
            c["pick_xy_max"],
        )
    ):
        raise ValueError("pick_outside_configured_area")

    if (x, y) == tuple(c["drop"][:2]):
        raise ValueError("pick/drop stations overlap")

    # Dynamic pick coordinates
    above_pick = (
        x,
        y,
        c["above_pick_z"],
        c["pick_r"],
    )

    pick = (
        x,
        y,
        c["pick_z"],
        c["pick_r"],
    )

    check_pose(c, "above_pick", above_pick)
    check_pose(c, "pick", pick)

    # Select motion profile
    profile = c["motion_profile"]

    travel = MOVJ if profile == "mixed" else MOVL

    # --------------------------------------
    # 1. Pick
    # --------------------------------------

    steps = [
        # Long-distance travel
        move("above_pick", above_pick, travel),

        # Vertical approach
        move("pick", pick, MOVL),
    ]

    if not motion_only:
        steps.append(("suction", True))

    # Vertical lift
    steps.append(
        move("above_pick", above_pick, MOVL)
    )

    if not motion_only:
        steps.append((
            "verify",
            "Check that the block is held securely."
        ))

    # --------------------------------------
    # 2. Place
    # --------------------------------------

    steps.extend([
        # Long-distance travel
        move("above_drop", c["above_drop"], travel),

        # Vertical approach
        move("drop", c["drop"], MOVL),
    ])

    if not motion_only:
        steps.extend([
            (
                "verify",
                "Check that the block is supported."
            ),
            ("suction", False),
        ])

    # --------------------------------------
    # 3. Return to park
    # --------------------------------------

    steps.extend([
        # Vertical lift
        move("above_drop", c["above_drop"], MOVL),

        # Long-distance return
        move("park", c["park"], travel),
    ])

    return tuple(c["park"]), steps, c["ratio"]


def main():

    parser = argparse.ArgumentParser(
        description="Supervised dynamic XY MOVL/Mixed test"
    )

    parser.add_argument(
        "--config",
        default=str(ROOT / "magician.json")
    )

    parser.add_argument(
        "--x",
        type=float,
        required=True,
        help="calibrated robot X (mm)"
    )

    parser.add_argument(
        "--y",
        type=float,
        required=True,
        help="calibrated robot Y (mm)"
    )

    parser.add_argument(
        "--motion-only",
        action="store_true",
        help="omit suction commands; supervised empty-cup path test"
    )

    parser.add_argument(
        "--execute",
        action="store_true",
        help="enable supervised test, retaining RUN/CONTINUE prompts"
    )

    args = parser.parse_args()

    try:

        c = load_config(args.config)

        start, steps, ratio = build_pick_place_steps(
            c,
            args.x,
            args.y,
            motion_only=args.motion_only
        )

        print("Motion profile:", c["motion_profile"])

        execute_or_preview(
            args,
            steps,
            start,
            ratio,
            c["port"],
            f"Dynamic {c['motion_profile'].upper()} test: "
            "XY is already converted into robot mm. "
            "Configured bounds do not verify IK, collision clearance, "
            "calibration, or actual grasp. "
            "This is not an autonomous Dobot service."
        )

    except (
        OSError,
        ValueError,
        RuntimeError,
        TimeoutError,
    ) as exc:

        parser.exit(1, f"ERROR: {exc}\n")


if __name__ == "__main__":
    main()