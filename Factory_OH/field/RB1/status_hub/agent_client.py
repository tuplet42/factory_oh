# agent_client.py
"""RB1 plan and Dobot request client, UTF-8 JSON Lines over TCP."""
import argparse
import json
import socket
import os
import sys
from pathlib import Path
from uuid import uuid4

HOST = "192.168.55.1"
PORT = 9200
TIMEOUT = 120.0
MAX_RESPONSE = 1024 * 1024
COLORS = {"red", "orange", "yellow", "green", "blue", "purple"}


def exchange(request, host=HOST, port=PORT, timeout=TIMEOUT):
    payload = (json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8")
    expected = {"plan_request": "plan_response", "dobot_request": "dobot_result"}[request["type"]]
    with socket.create_connection((host, port), timeout=5.0) as sock:
        sock.settimeout(timeout)
        sock.sendall(payload)
        with sock.makefile("rb") as reader:
            line = reader.readline(MAX_RESPONSE + 1)
    if not line or len(line) > MAX_RESPONSE or not line.endswith(b"\n"):
        raise ConnectionError("Missing, oversized or incomplete response")
    result = json.loads(line.decode("utf-8"))
    if (not isinstance(result, dict) or result.get("type") != expected
            or result.get("task_id") != request["task_id"]
            or not isinstance(result.get("status"), str)):
        raise ValueError("Unexpected response type/task_id/status")
    return result


def request_plan(command, host=HOST, port=PORT, timeout=TIMEOUT, *, task_id=None):
    if not command.strip():
        raise ValueError("empty_command")
    return exchange({"type": "plan_request", "task_id": task_id or uuid4().hex,
                     "command": command.strip()}, host, port, timeout)

def request_dobot(task_id, color, host=HOST, port=PORT, timeout=TIMEOUT):
    # Call only after RB1 approves the corresponding delivery plan.
    if not task_id or color not in COLORS:
        raise ValueError("Invalid task_id/color")
    return exchange({"type": "dobot_request", "task_id": task_id,
                     "color": color}, host, port, timeout)


def delivery_color(plan):
    if plan.get("intent") != "deliver":
        return None
    steps = plan.get("steps", [])
    if not isinstance(steps, list):
        return None
    picks = [s for s in steps if isinstance(s, dict) and s.get("tool") == "pick_object"]
    if len(picks) != 1 or not isinstance(picks[0].get("arguments"), dict):
        return None
    color = picks[0]["arguments"].get("color")
    return color if isinstance(color, str) and color in COLORS else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--timeout", type=float, default=TIMEOUT)
    parser.add_argument("--direct", action="store_true", help="Jetson 통신 테스트만 수행; 벨트 연동 없음")
    parser.add_argument("--hub-dir", type=Path, default=Path.home()/"factory_oh_field_20261223/status_hub")
    args = parser.parse_args()
    if not args.direct:
        factory=args.hub_dir/"factory.py"
        if not factory.is_file():
            parser.error("RB1 통합 코드 경로를 --hub-dir로 지정해 주세요")
        print("RB1 통합 실행: 두봇 완료 응답 -> 컨베이어 1000펄스/초, 11초",flush=True)
        os.execv(sys.executable,[sys.executable,"-Bu",str(factory),"console","--enable-motion"])

    print(f"Jetson: {args.host}:{args.port}\n종료: exit 또는 Ctrl+C")

    while True:
        dobot_sent = False
        try:
            command = input("\n명령 입력: ").strip()
            if command.lower() in ("exit", "quit"):
                break
            if not command:
                continue
            print("[INFO] plan_request 전송 / 응답 대기")
            plan = request_plan(command, args.host, args.port, args.timeout)
            print(json.dumps(plan, ensure_ascii=False, indent=2))
            color = delivery_color(plan)
            eligible = (plan["status"] == "ready" and plan.get("requires_approval") is True
                        or plan["status"] == "mock")
            if not color or not eligible:
                continue
            print("[INFO] 통신 테스트용 CLI입니다. 실제 실행 승인 및 장비 검증은 RB1 FSM에서 담당합니다.")
            if input(f"Dobot 요청 전송 ({color})? [y/N]: ").strip().lower() != "y":
                continue
            dobot_sent = True
            print("[INFO] dobot_request 전송 / 결과 대기")
            result = request_dobot(plan["task_id"], color, args.host, args.port, args.timeout)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            if result["status"] == "mock":
                print("[INFO] 모의 결과입니다. 후속 장비를 실행하지 않습니다.")
            elif result["status"] != "completed":
                print("[STOP] 작업 미완료. 후속 공정 금지, 상태 확인 필요.")
                break
            else:
                print("[INFO] Dobot 완료 응답 수신. 후속 공정은 RB1 FSM 담당.")
        except (KeyboardInterrupt, EOFError):
            if dobot_sent:
                print("\n[STOP] 작업 상태 불명. 장비 상태 확인 필요.")
            break
        except (OSError, ValueError) as exc:
            print(f"[ERROR] {exc}; 자동 재전송하지 않습니다.")
            if dobot_sent:
                print("[STOP] Dobot 상태 불명. 장비 상태 확인 필요.")
                break


if __name__ == "__main__":
    main()
