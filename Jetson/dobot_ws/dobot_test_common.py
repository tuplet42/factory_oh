"""Independent test runner; imports only the team's USB transport at runtime."""
import argparse
import json
import math
from pathlib import Path
import struct
import time

ROOT = Path(__file__).resolve().parent
MOVJ, MOVL = 1, 2
HOME = (150., 0., 100., 0.)
POINTS = ("park", "above_pick", "pick", "above_drop", "drop")


def vector(v):
    return isinstance(v, (list, tuple)) and len(v) == 4 and all(
        type(x) in (int, float) and math.isfinite(x) for x in v)


def near(a, b):
    return vector(a) and vector(b) and all(
        abs(x-y) <= 1 for x,y in zip(a,b)
    )


def load_config(path):
    c = json.loads(Path(path).read_text(encoding="utf-8-sig"))

    if c.get("measured") is not True or c.get("tool") != "suction":
        raise ValueError("Measure and approve configuration first; suction only")

    if not isinstance(c.get("port"), str) or not c["port"]:
        raise ValueError("port")

    if type(c.get("ratio")) is not int or not 1 <= c["ratio"] <= 10:
        raise ValueError("ratio must be integer 1..10")

    for k in ("low", "high", *POINTS):
        if not vector(c.get(k)):
            raise ValueError("invalid vector: " + k)

    if not all(l < h for l,h in zip(c["low"], c["high"])):
        raise ValueError("invalid bounds")

    for k in POINTS:
        if not all(
            l <= p <= h
            for l,p,h in zip(c["low"],c[k],c["high"])
        ):
            raise ValueError("outside bounds: " + k)

    for k in ("pick", "drop"):
        a,b = c["above_"+k],c[k]

        if a[:2] != b[:2] or a[3] != b[3] or a[2] <= b[2]:
            raise ValueError("vertical approach required: " + k)

    if c["pick"][:2] == c["drop"][:2]:
        raise ValueError("duplicate stations")

    return c


def move(label, pose, mode):
    return ("move", label, tuple(pose), mode)


def plan(c, stage, profile):
    if profile not in ("movel", "mixed"):
        raise ValueError("unknown profile")

    travel = MOVJ if profile == "mixed" else MOVL

    def m(k, mode):
        return move(k, c[k], mode)

    pick = [
        m("above_pick", travel),
        m("pick", MOVL),
        ("suction", True),
        m("above_pick", MOVL),
    ]

    place = [
        m("above_drop", travel),
        m("drop", MOVL),
        ("suction", False),
        m("above_drop", MOVL),
        m("park", travel),
    ]

    if stage == "pick":
        return c["park"], pick

    if stage == "place":
        return c["above_pick"], place

    if stage == "cycle":
        return c["park"], pick + place

    raise ValueError("unknown stage")


def open_usb(port):
    from dobot_driver import USB
    return USB(port)


def close_usb(usb):
    usb.port.close()


def read_pose(usb):
    p = struct.unpack("<8f", usb.call(10))

    if not all(math.isfinite(x) for x in p):
        raise ValueError("nonfinite pose")

    return p


def check_alarms(usb):
    data = usb.call(20)

    if len(data) != 16 or any(data):
        raise RuntimeError(
            "alarm or bad alarm reply: " + data.hex()
        )

    return data


def check_suction(usb, expected):

    data = usb.call(62)

    if len(data) != 2:
        raise RuntimeError("invalid suction state reply")

    enabled, suction_on = data

    if enabled not in (0, 1) or suction_on not in (0, 1):
        raise RuntimeError("invalid suction state")

    if bool(suction_on) != expected:
        raise RuntimeError("suction state mismatch")

    if expected and not enabled:
        raise RuntimeError("suction control disabled")

    return bool(suction_on)


def monitor(usb, deadline):
    if time.monotonic() >= deadline:
        raise TimeoutError("command deadline")

    check_alarms(usb)


def queued(usb, cmd, data, deadline, target=None):
    monitor(usb, deadline)

    expected = struct.unpack(
        "<Q",
        usb.call(cmd, 3, data)
    )[0]

    while True:
        monitor(usb, deadline)

        current = struct.unpack(
            "<Q",
            usb.call(246)
        )[0]

        if current == expected:
            if target is None or near(usb.pose(), target):
                return

        time.sleep(.1)


def pause_checked(usb, seconds, deadline):
    end = time.monotonic() + seconds

    while time.monotonic() < end:
        monitor(usb, deadline)
        time.sleep(.1)


def run_steps(usb, steps, ratio, *, timeout=120, verify_callback=None):
    """Only call after operator's approval and preflight."""

    deadline = time.monotonic() + timeout
    active = False

    try:
        check_alarms(usb)
        active = True

        usb.call(241, 1)  # stop
        usb.call(245, 1)  # clear
        usb.call(240, 1)  # start

        if any(s[0] == "move" for s in steps):
            queued(
                usb,
                83,
                struct.pack("<ff", ratio, ratio),
                min(deadline, time.monotonic()+15),
            )

        for s in steps:
            print("Executing:", s, flush=True)

            step_deadline = min(
                deadline,
                time.monotonic()+30
            )

            if s[0] == "move":
                _, label, target, mode = s

                queued(
                    usb,
                    84,
                    struct.pack("<B4f", mode, *target),
                    step_deadline,
                    target,
                )

            elif s[0] == "suction":
                queued(
                    usb,
                    62,
                    bytes([1, int(s[1])]),
                    step_deadline,
                )

                pause_checked(usb, 1, step_deadline)

            elif s[0] == "wait":
                pause_checked(usb, s[1], step_deadline)

            elif s[0] == "verify":

                monitor(usb, deadline)

                if verify_callback is not None:

                    verify_callback(
                        usb, s, step_deadline
                    )

                else:

                    if input(
                        s[1] + " Type CONTINUE: "
                    ).strip() != "CONTINUE":

                        raise RuntimeError(
                            "operator declined to continue"
                        )

                monitor(usb, deadline)

            else:
                raise ValueError("unknown step")

        check_alarms(usb)
        usb.call(241, 1)
        active = False

    finally:
        if active:
            print(
                "Interrupted: requesting software force-stop; verify physically.",
                flush=True,
            )

            for cmd in (242, 245):
                try:
                    usb.call(cmd, 1)

                except Exception as e:
                    print(
                        "Stop/clear request failed:",
                        e,
                        flush=True,
                    )

            # No automatic suction release or return move.


def preview(steps, start, ratio):
    print(
        "Start pose:",
        start if start is not None else "current stationary pose",
    )

    print("Speed ratio:", ratio, "%")

    for i,s in enumerate(steps, 1):

        if s[0] == "move":
            print(
                f"{i:02d} "
                f"{'MOVJ' if s[3] == MOVJ else 'MOVL'} "
                f"{s[1]} {s[2]}"
            )

        elif s[0] == "suction":
            print(
                f"{i:02d} suction "
                f"{'ON' if s[1] else 'OFF'}"
            )

        else:
            print(f"{i:02d} {s[0]} {s[1]}")


def execute_or_preview(args, steps, start, ratio, port, note):
    preview(steps, start, ratio)
    print(note)

    if not args.execute:
        print("PREVIEW only: no USB opened.")
        return

    usb = open_usb(port)

    try:
        actual = usb.pose()
        check_alarms(usb)

        print("Actual pose:", actual)

        if start is not None and not near(actual, start):
            raise RuntimeError(
                "not at expected starting pose; no motion sent"
            )

        print(
            "Confirm supervised, unobstructed entire path, exclusive USB access, "
            "stationary equipment and physical stop provision."
        )

        if input("Type RUN to execute: ").strip() != "RUN":
            print("Cancelled.")
            return

        check_alarms(usb)

        if not near(usb.pose(), actual):
            raise RuntimeError("pose changed during approval")

        run_steps(usb, steps, ratio)

        print("Command sequence complete. Verify actual result.")
        print("Final pose:", usb.pose())

    finally:
        close_usb(usb)


def basic_parser(description):
    p = argparse.ArgumentParser(description=description)

    p.add_argument(
        "--port",
        default="/dev/ttyACM0",
    )

    p.add_argument(
        "--execute",
        action="store_true",
        help="enable supervised motion",
    )

    return p


def station_cli(stage):
    p = argparse.ArgumentParser(
        description="Measured station test: " + stage
    )

    p.add_argument(
        "--config",
        default=str(ROOT/"magician.test.json"),
    )

    p.add_argument(
        "--mode",
        choices=("movel","mixed"),
        default="movel",
    )

    p.add_argument(
        "--execute",
        action="store_true",
    )

    args = p.parse_args()

    c = load_config(args.config)
    start, steps = plan(c, stage, args.mode)

    if stage == "cycle":
        steps.insert(
            4,
            ("verify", "Check block is held securely after lift."),
        )

    note = {
        "pick":
            "Start with empty suction cup. Ends at above_pick with suction ON. "
            "Verify the block and do not leave it unattended.",

        "place":
            "Start only with verified held block at above_pick, suction ON. "
            "Verify drop station and post-release clearance.",

        "cycle":
            "Start with empty cup. Confirm actual grip at the pause before transfer.",
    }[stage]

    execute_or_preview(
        args,
        steps,
        start,
        c["ratio"],
        c["port"],
        note,
    )