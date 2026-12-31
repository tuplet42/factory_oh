"""Jetson TCP plan server. One JSON-line request and response per connection."""
import argparse
import json
import socket
import subprocess
import sys
from pathlib import Path

HOST = "192.168.55.1"
PORT = 9200
MAX_REQUEST = 64 * 1024
MAX_RESPONSE = 1024 * 1024
SERVICE_TIMEOUT = 100
SERVICE_DIR = Path(__file__).resolve().parent
COLORS = {"red", "orange", "yellow", "green", "blue", "purple"}


def log(message):
    print(message, file=sys.stderr, flush=True)


def rejected(reason):
    return {"status": "rejected", "reason": reason, "requires_approval": False, "steps": []}


def mock_plan(command):
    # Fixed red/A fixture, not an interpretation of the input.
    return {"status": "mock", "intent": "deliver", "requires_approval": False,
            "command": command, "steps": [
                {"step": 1, "tool": "pick_object", "arguments": {"color": "red"}},
                {"step": 2, "tool": "navigate", "arguments": {"destination": "A"}},
                {"step": 3, "tool": "place_object", "arguments": {}},
            ]}


def run_agent(command):
    service = SERVICE_DIR / "agent_service.py"
    if not service.is_file():
        log(f"[ERROR] Service not found: {service}")
        return rejected("agent_service_missing")

    try:
        result = subprocess.run(
            [sys.executable, str(service), "--command", command],
            cwd=SERVICE_DIR, capture_output=True, encoding="utf-8",
            timeout=SERVICE_TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        return rejected("agent_timeout")
    except (OSError, UnicodeError) as exc:
        log(f"[ERROR] {exc}")
        return rejected("agent_error")
    if result.stderr:
        log(result.stderr.rstrip())
    if result.returncode != 0:
        return rejected("agent_error")
    try:
        plan = json.loads(result.stdout)
        if not isinstance(plan, dict) or not isinstance(plan.get("status"), str):
            raise ValueError("Invalid agent result")
        return plan
    except ValueError as exc:
        log(f"[ERROR] Invalid agent JSON: {exc}")
        return rejected("invalid_agent_response")

def allowed_color(plan):
    if plan.get("intent") != "deliver":
        return None
    steps = plan.get("steps")
    if not isinstance(steps, list):
        return None
    picks = [s for s in steps if isinstance(s, dict) and s.get("tool") == "pick_object"]
    if len(picks) != 1 or not isinstance(picks[0].get("arguments"), dict):
        return None
    color = picks[0]["arguments"].get("color")
    return color if isinstance(color, str) and color in COLORS else None


def run_dobot(task_id, color, auto=False):
    """Run Dobot service after delivery approval."""

    if (
        not isinstance(task_id, str)
        or not task_id
        or color not in COLORS
    ):
        return {
            "status": "failed",
            "reason": "invalid_task_or_color"
        }

    folder = SERVICE_DIR.parent / "dobot_ws"

    if not (folder / "dobot_service.py").is_file():
        return {
            "status": "failed",
            "reason": "dobot_service_missing"
        }

    try:

        from contextlib import redirect_stdout

        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))

        from dobot_service import service

        config = folder / (
            "magician.auto.json" if auto else "magician.json"
        )

        if not config.is_file():
            return {
                "status": "failed",
                "reason": "dobot_config_missing"
            }

        log(
            f"[DOBOT] task_id={task_id}, "
            f"color={color}, auto={auto}"
        )

        with redirect_stdout(sys.stderr):

            result = service(
                task_id,
                color,
                config_path=config,
                execute=True,
                auto=auto,
                approved=auto
            )

        if (
            not isinstance(result, dict)
            or result.get("type") != "dobot_result"
            or result.get("task_id") != task_id
            or result.get("color") != color
            or result.get("status") not in (
                "completed",
                "motion_completed",
                "failed"
            )
        ):
            raise ValueError("invalid_dobot_service_result")

        if (
            result["status"] == "completed"
            and result.get("reason") is not None
        ):
            raise ValueError("invalid_completion_result")

        # Preserve coordinates and verification status
        return result

    except Exception as exc:

        log(f"[ERROR] Dobot service: {exc}")

        return {
            "status": "failed",
            "reason": str(exc) or "dobot_error"
        }

def envelope(kind, task_id, result):
    return {**result, "type": kind, "task_id": task_id}


class Subsystem:

    def __init__(
        self,
        real=False,
        mock_dobot=False,
        mock_failure=False,
        auto_dobot=False
    ):

        self.real = real
        self.mock_dobot = not real or mock_dobot
        self.mock_failure = mock_failure
        self.auto_dobot = auto_dobot

        self.plans = {}
        self.results = {}

        self.pending_task = None
        self.hardware_fault = False

    def dispatch(self, request):

        if not isinstance(request, dict):
            return envelope(
                "error",
                None,
                rejected("invalid_request")
            )

        kind = request.get("type")
        task_id = request.get("task_id")

        response_kind = {
            "plan_request": "plan_response",
            "dobot_request": "dobot_result",
            "dobot_confirm": "dobot_result",
        }.get(kind) if isinstance(kind, str) else None

        if not response_kind:
            return envelope(
                "error",
                task_id,
                rejected("unknown_message_type")
            )

        if (
            not isinstance(task_id, str)
            or not task_id.strip()
            or len(task_id) > 128
        ):
            return envelope(
                response_kind,
                task_id,
                rejected("invalid_task_id")
            )

        def failure(reason):
            return envelope(
                response_kind,
                task_id,
                {
                    "status": "failed",
                    "reason": reason
                }
            )

        # ==================================
        # 1. Agent plan request
        # ==================================

        if kind == "plan_request":

            command = request.get("command")

            if (
                not isinstance(command, str)
                or not command.strip()
            ):
                return envelope(
                    response_kind,
                    task_id,
                    rejected("empty_command")
                )

            command = command.strip()

            if task_id in self.plans:

                old_command, plan = self.plans[task_id]

                if old_command == command:
                    return plan

                return envelope(
                    response_kind,
                    task_id,
                    rejected("task_id_conflict")
                )

            plan = (
                run_agent(command)
                if self.real
                else mock_plan(command)
            )

            plan = envelope(
                response_kind,
                task_id,
                plan
            )

            self.plans[task_id] = (command, plan)

            return plan

        # ==================================
        # 2. Physical completion confirmation
        # ==================================

        if kind == "dobot_confirm":

            if request.get("confirmed") is not True:
                return failure("physical_completion_unconfirmed")

            result = self.results.get(task_id)

            if result is None:
                return failure("unknown_task_id")

            # Idempotent confirmation
            if (
                result.get("status") == "completed"
                and result.get("physical_completion_verified") is True
            ):
                return result

            if (
                self.pending_task != task_id
                or result.get("status") != "motion_completed"
            ):
                return failure("task_not_pending_confirmation")

            result = {
                **result,
                "status": "completed",
                "reason": None,
                "physical_completion_verified": True,
                "confirmation_source": "rb1_confirmation"
            }

            self.results[task_id] = result
            self.pending_task = None

            return result

        # ==================================
        # 3. Dobot execution request
        # ==================================

        color = request.get("color")

        if not isinstance(color, str) or color not in COLORS:
            return failure("invalid_color")

        if task_id not in self.plans:
            return failure("unknown_task_id")

        _, plan = self.plans[task_id]

        eligible = (
            (
                plan["status"] == "ready"
                and plan.get("requires_approval") is True
            )
            or (
                plan["status"] == "mock"
                and self.mock_dobot
            )
        )

        if not eligible or plan.get("intent") != "deliver":
            return failure("plan_not_eligible")

        if color != allowed_color(plan):
            return failure("color_mismatch")

        # Prevent duplicate execution
        if task_id in self.results:
            return self.results[task_id]

        # Hardware state checks
        if not self.mock_dobot:

            if self.hardware_fault:
                return failure("dobot_recovery_required")

            if self.pending_task is not None:
                return failure("physical_confirmation_pending")

        # Mark before actual hardware execution
        self.results[task_id] = failure(
            "execution_state_unknown"
        )

        try:

            if self.mock_dobot:

                result = {
                    "status": "mock",
                    "simulated_status": (
                        "failed"
                        if self.mock_failure
                        else "completed"
                    ),
                    "reason": (
                        "not_found"
                        if self.mock_failure
                        else None
                    )
                }

            else:

                result = run_dobot(
                    task_id,
                    color,
                    auto=self.auto_dobot
                )

        except Exception as exc:

            log(f"[ERROR] Dobot adapter: {exc}")

            result = {
                "status": "failed",
                "reason": "dobot_error"
            }

        # Store execution result
        response = envelope(
            response_kind,
            task_id,
            result
        )

        self.results[task_id] = response

        if not self.mock_dobot:

            if result.get("status") == "motion_completed":
                self.pending_task = task_id

            elif result.get("status") == "failed":
                recoverable_errors = {
                    "not_found",
                    "ambiguous",
                    "frame_stale",
                    "frame_missing",
                    "frame_read_error",
                    "outside_calibration_area",
                    "outside_approved_auto_region",
                    "pick_outside_configured_area",
                    "target_moved_before_execution"
                }

                if (
                    result.get("motion_started") is False
                    and result.get("reason") in recoverable_errors
                ):

                    log("[DOBOT] Recoverable vision failure")

                else:
                    self.hardware_fault = True
                    log("[DOBOT] Hardware recovery required")

        return response


def handle_client(conn, address, subsystem):
    conn.settimeout(10.0)
    try:
        with conn.makefile("rb") as reader:
            line = reader.readline(MAX_REQUEST + 1)
        if not line:
            return
        if len(line) > MAX_REQUEST or not line.endswith(b"\n"):
            raise ValueError("Invalid message boundary")
        request = json.loads(line.decode("utf-8"))
    except (OSError, ValueError) as exc:
        log(f"[ERROR] Invalid request from {address}: {exc}")
        response = envelope("error", None, rejected("invalid_request"))
    else:
        log(f"[INFO] Request from {address}: {request!r}")
        response = subsystem.dispatch(request)
    payload = (json.dumps(response, ensure_ascii=False) + "\n").encode("utf-8")
    if len(payload) > MAX_RESPONSE:
        payload = (json.dumps(envelope(response["type"], response["task_id"], rejected("response_too_large"))) + "\n").encode("utf-8")
    try:
        conn.sendall(payload)
        log(f"[INFO] {json.dumps(response, ensure_ascii=False)}")
    except OSError as exc:
        log(f"[ERROR] Response failed: {exc}")


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--host",
        default=HOST
    )

    parser.add_argument(
        "--port",
        type=int,
        default=PORT
    )

    parser.add_argument(
        "--real",
        action="store_true",
        help="Use existing agent_service.py"
    )

    parser.add_argument(
        "--mock-dobot",
        action="store_true",
        help="Return simulated Dobot result"
    )

    parser.add_argument(
        "--mock-failure",
        action="store_true",
        help="Simulate failed Dobot result"
    )

    parser.add_argument(
        "--auto-dobot",
        action="store_true",
        help="Run automatic Dobot execution"
    )

    args = parser.parse_args()

    if args.auto_dobot and (
        not args.real or args.mock_dobot
    ):
        parser.error(
            "--auto-dobot requires --real without --mock-dobot"
        )

    subsystem = Subsystem(
        real=args.real,
        mock_dobot=args.mock_dobot,
        mock_failure=args.mock_failure,
        auto_dobot=args.auto_dobot
    )

    dobot_mode = (
        "MOCK"
        if subsystem.mock_dobot
        else "AUTO"
        if subsystem.auto_dobot
        else "SUPERVISED"
    )

    with socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM
    ) as server:

        server.setsockopt(
            socket.SOL_SOCKET,
            socket.SO_REUSEADDR,
            1
        )

        server.bind((args.host, args.port))
        server.listen(5)

        log(
            f"[INFO] Listening on "
            f"{args.host}:{args.port}"
        )

        log(
            f"[INFO] Agent: "
            f"{'REAL' if args.real else 'MOCK'} "
            f"/ Dobot: {dobot_mode}"
        )

        try:

            while True:

                conn, address = server.accept()

                with conn:

                    handle_client(
                        conn,
                        address,
                        subsystem
                    )

        except KeyboardInterrupt:

            log("[INFO] Server stopped")


if __name__ == "__main__":
    main()