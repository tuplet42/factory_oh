"""Plan from the latest TCP camera frame, without executing robot tools."""
import argparse
from contextlib import redirect_stdout
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "agent"))

from camera.frame_buffer import FrameBuffer


class CameraFrameError(Exception):
    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)

def reject(reason):
    return {"status": "rejected", "reason": reason,
            "requires_approval": False, "steps": []}

def load_latest_frame(max_age=3.0):
    try:
        return FrameBuffer().read_jpeg(max_age=max_age)

    except FileNotFoundError as exc:
        raise CameraFrameError("frame_missing") from exc

    except TimeoutError as exc:
        print(f"[Camera] {exc}", file=sys.stderr)
        raise CameraFrameError("frame_stale") from exc

    except OSError as exc:
        print(f"[Camera] {exc}", file=sys.stderr)
        raise CameraFrameError("frame_read_error") from exc

def process_command(command, max_age=3.0):
    """Load a fresh snapshot only when vision is required."""

    command = command.strip()

    if not command:
        return reject("empty_command")

    try:

        with redirect_stdout(sys.stderr), \
                tempfile.TemporaryDirectory() as tmp:

            from agent.agent_main import RobotAgent

            image_path = Path(tmp) / "snapshot.jpg"

            agent = RobotAgent(
                image_path=str(image_path),
                image_loader=lambda: load_latest_frame(max_age)
            )

            result = agent.process(
                command,
                execute=False
            )

        if not isinstance(result, dict):
            raise TypeError(
                "RobotAgent returned a non-dict result"
            )

        json.dumps(
            result,
            ensure_ascii=False,
            allow_nan=False
        )

        return result

    except CameraFrameError as exc:
        return reject(exc.reason)

    except Exception as exc:

        print(
            f"[Agent] {type(exc).__name__}: {exc}",
            file=sys.stderr
        )

        return reject("agent_error")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--command", help="Run one request and output JSON")
    parser.add_argument("--max-age", type=float, default=3.0,
                        help="Maximum frame age in seconds")
    args = parser.parse_args()
    if not 0 < args.max_age < float("inf"):
        parser.error("--max-age must be finite and positive")

    if args.command is not None:
        print(json.dumps(process_command(args.command, args.max_age),
                         ensure_ascii=False, indent=2))
        return

    print("Agent ready. Enter a command (exit to quit).", file=sys.stderr)
    try:
        while True:
            print("Command> ", end="", flush=True, file=sys.stderr)
            command = input().strip()
            if command.lower() in ("exit", "quit"):
                break
            if not command:
                continue
            print(json.dumps(process_command(command, args.max_age),
                             ensure_ascii=False, indent=2), flush=True)
    except (KeyboardInterrupt, EOFError):
        print("\nAgent stopped.", file=sys.stderr)


if __name__ == "__main__":
    main()