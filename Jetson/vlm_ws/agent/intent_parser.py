import re
import json
import time
import readline
from vlm_client import VLMClient
from simple_agent import extract_requested_colors, COLOR_MAP


PROMPT_TEMPLATE = """
You are a command parser for an industrial logistics robot.

The user speaks Korean.

Classify the user's intent into exactly one of:

- query: ask about an object or the visual environment
- pick: pick up an object
- deliver: transport an object from HOME to A, B, P1, or P2
- retrieve: transport an object from P1 or P2 to HOME
- move: move the robot to a destination
- return_home: return the robot to its home position
- unknown: unsupported or unclear intent

Location definitions:
- HOME: factory, home, and retrieval destination
- A: independent delivery area A
- B: independent delivery area B
- P1: workstation 1
- P2: workstation 2

Rules:
- Questions about objects must be classified as query.
- Never interpret a question as a physical action.
- Preserve the target description in Korean.

Query rules:
- Query is read-only and must never trigger physical actions.
- Queries refer to the current camera view.
- Queries may refer to multiple objects.
- For query, classify query_type into exactly one of:
    - scene_summary: list visible block colors or summarize the scene
    - total_count: count all visible supported blocks
    - color_count: count blocks of a specified color
    - color_presence: check whether a specified block color exists
    - object_color: identify the color of a specific object
- Query source and destination must be null.
- Query target may be null for scene_summary and total_count.
- Color_count and color_presence require a specified color.
- Object_color requires a specified object.
- Preserve the requested color or object description in target.
- Do not assume objects outside the current camera view are visible.
- If the user asks about an unobservable remote location, return unknown.

Delivery rules:
- Deliver requires a target and a destination.
- For deliver, use HOME as the default source.
- Deliver source must be HOME.
- Deliver destination must be A, B, P1, or P2.

Retrieval rules:
- Retrieve requires a target and an explicit source.
- Retrieve source must be P1 or P2.
- Retrieve destination must be HOME.

Movement rules:
- Move does not require an object.
- Move destination must be A, B, P1, P2, or HOME.
- Return_home destination must be HOME.

Location constraints:
- A, B, P1, P2, and HOME are distinct locations.
- A is not P1.
- B is not P2.
- Never convert A or B into P1 or P2.
- Workstation 1 refers to P1.
- Workstation 2 refers to P2.
- Factory and home position refer to HOME.
- P0 is not a supported location.
- Transportation between workstations is not supported.
- Source and destination must be different for transport commands.

General constraints:
- Never invent a missing target.
- Never invent a missing destination.
- Never invent a missing retrieve source.
- Do not silently discard additional targets.
- Multiple-object physical action commands are not supported yet.
- Multiple-object queries are supported.
- If the intent is unclear or the requested route is unsupported,
  return unknown.

Examples:

User: "빨간색 블록을 집어줘"
Output:
{{"intent": "pick", "target": "빨간색 블록", "source": null, "destination": null}}

User: "빨간색 블록을 A 구역으로 옮겨줘"
Output:
{{"intent": "deliver", "target": "빨간색 블록", "source": "HOME", "destination": "A"}}

User: "파란색 블록을 B 구역으로 옮겨줘"
Output:
{{"intent": "deliver", "target": "파란색 블록", "source": "HOME", "destination": "B"}}

User: "초록색 블록을 작업대 1로 옮겨줘"
Output:
{{"intent": "deliver", "target": "초록색 블록", "source": "HOME", "destination": "P1"}}

User: "노란색 블록을 작업대 2로 옮겨줘"
Output:
{{"intent": "deliver", "target": "노란색 블록", "source": "HOME", "destination": "P2"}}

User: "작업대 1에서 파란색 블록을 공장으로 가져와"
Output:
{{"intent": "retrieve", "target": "파란색 블록", "source": "P1", "destination": "HOME"}}

User: "작업대 2에서 초록색 블록을 원점으로 가져와"
Output:
{{"intent": "retrieve", "target": "초록색 블록", "source": "P2", "destination": "HOME"}}

User: "작업대 1에서 작업대 2로 블록을 옮겨줘"
Output:
{{"intent": "unknown", "target": null, "source": null, "destination": null}}

User: "지금 어떤 색상의 블록이 있어?"
Output:
{{"intent": "query", "target": null, "source": null, "destination": null, "query_type": "scene_summary"}}

User: "현재 블록 상태를 알려줘"
Output:
{{"intent": "query", "target": null, "source": null, "destination": null, "query_type": "scene_summary"}}

User: "블록이 총 몇 개 있어?"
Output:
{{"intent": "query", "target": null, "source": null, "destination": null, "query_type": "total_count"}}

User: "빨간색 블록이 몇 개 있어?"
Output:
{{"intent": "query", "target": "빨간색 블록", "source": null, "destination": null, "query_type": "color_count"}}

User: "파란색 블록이 있어?"
Output:
{{"intent": "query", "target": "파란색 블록", "source": null, "destination": null, "query_type": "color_presence"}}

User: "가장 왼쪽 블록 색깔이 뭐야?"
Output:
{{"intent": "query", "target": "가장 왼쪽 블록", "source": null, "destination": null, "query_type": "object_color"}}

User: "작업대 2로 이동해"
Output:
{{"intent": "move", "target": null, "source": null, "destination": "P2"}}

User: "원래 위치로 돌아가"
Output:
{{"intent": "return_home", "target": null, "source": null, "destination": "HOME"}}

User: "오늘 날씨 어때?"
Output:
{{"intent": "unknown", "target": null, "source": null, "destination": null}}

Return only JSON with the keys:
intent, target, source, destination.

For query intent, include the additional key query_type.
For all other intents, omit query_type.

User command: "{command}"
"""



VALID_INTENTS = {
    "query",
    "pick",
    "deliver",
    "retrieve",
    "move",
    "return_home",
    "unknown"
}

VALID_QUERY_TYPES = {
    "scene_summary",
    "total_count",
    "color_count",
    "color_presence",
    "object_color"
}

VALID_DESTINATIONS = {
    "A",
    "B",
    "HOME",
    "P1",
    "P2",
}

DELIVERY_DESTINATIONS = {
    "A",
    "B",
    "P1",
    "P2"
}

WORKSTATIONS = {"P1", "P2"}

def strip_code_fence(text):
    text = text.strip()

    if text.startswith("```") and text.endswith("```"):
        return "\n".join(
            text.splitlines()[1:-1]
        ).strip()

    return text

def normalize_location(location):
    if location is None:
        return None

    if not isinstance(location, str):
        raise ValueError("잘못된 위치 형식입니다.")

    location = location.strip().upper()
    
    if location not in VALID_DESTINATIONS:
        raise ValueError("지원하지 않는 위치입니다.")

    return location

def correct_locations(command, parsed):

    if not isinstance(parsed, dict):
        raise ValueError("JSON 객체가 아닙니다.")

    parsed = parsed.copy()
    intent = parsed.get("intent")

    # 지원 위치 표현
    location_pattern = (
        r"(?:작업대\s*([12])(?!\d)\s*(?:번\s*)?"
        r"|([AB])(?![A-Za-z0-9])\s*(?:구역|지역)?"
        r"|(공장|원점|HOME))"
    )

    def extract_locations(suffix):

        matches = re.findall(
            location_pattern + r"\s*" + suffix,
            command,
            flags=re.IGNORECASE
        )

        locations = set()

        for number, area, home in matches:
            if number:
                locations.add(f"P{number}")

            elif area:
                locations.add(area.upper())

            elif home:
                locations.add("HOME")

        return locations

    sources = extract_locations(
        r"(?:에서|부터)"
    )

    destinations = extract_locations(
        r"(?:으로|로|에(?!서))"
    )

    if len(sources) > 1:
        raise ValueError("출발지가 모호합니다.")

    if len(destinations) > 1:
        raise ValueError("목적지가 모호합니다.")

    # 명시적 출발지 보정
    if intent in {"deliver", "retrieve"} and sources:
        parsed["source"] = next(iter(sources))

    # 명시적 목적지 보정
    if intent in {"deliver", "move", "retrieve"} and destinations:
        parsed["destination"] = next(iter(destinations))

    return parsed    


def correct_query_target(command, parsed):

    if not isinstance(parsed, dict):
        raise ValueError("JSON 객체가 아닙니다.")

    parsed = parsed.copy()

    if parsed.get("intent") != "query":
        return parsed

    query_type = parsed.get("query_type")

    if query_type not in {
        "color_count",
        "color_presence"
    }:
        return parsed

    requested_colors = extract_requested_colors(command)

    # 단일 색상만 요청한 경우
    if len(requested_colors) == 1:

        if parsed.get("target") is None:

            keywords = sorted(
                COLOR_MAP.keys(),
                key=len,
                reverse=True
            )

            pattern = "|".join(
                re.escape(keyword)
                for keyword in keywords
            )

            match = re.search(
                rf"(?:{pattern})(?:색)?",
                command
            )

            if match:
                parsed["target"] = (
                    f"{match.group()} 블록"
                )

    return parsed


def validate_intent(parsed):
    if not isinstance(parsed, dict):
        raise ValueError("JSON 객체가 아닙니다.")

    required = {
        "intent",
        "target",
        "source",
        "destination"
    }

    if not required.issubset(parsed):
        raise ValueError("필수 필드가 누락됐습니다.")

    intent = parsed["intent"]
    target = parsed["target"]

    if not isinstance(intent, str):
        raise ValueError("잘못된 intent 형식입니다.")

    if intent not in VALID_INTENTS:
        raise ValueError("지원하지 않는 intent입니다.")

    if target is not None:
        if not isinstance(target, str) or not target.strip():
            raise ValueError("잘못된 target 형식입니다.")

        target = target.strip()

    source = normalize_location(parsed["source"])
    destination = normalize_location(parsed["destination"])

    # 대상 물체가 필요한 명령
    if intent in {"pick", "deliver", "retrieve"}:
        if target is None:
            raise ValueError("대상이 지정되지 않았습니다.")

    # 목적지가 필요한 명령
    if intent in {
        "deliver",
        "retrieve",
        "move",
        "return_home"
    }:
        if destination is None:
            raise ValueError("목적지가 지정되지 않았습니다.")

    # 배송: HOME -> A/B/P1/P2
    if intent == "deliver":

        if source is None:
            source = "HOME"

        if source != "HOME":
            raise ValueError("잘못된 배송 출발지입니다.")

        if destination not in DELIVERY_DESTINATIONS:
            raise ValueError("잘못된 배송 목적지입니다.")

    # 회수: P1/P2 -> HOME
    elif intent == "retrieve":

        if source is None:
            raise ValueError("출발지가 지정되지 않았습니다.")

        if source not in WORKSTATIONS:
            raise ValueError("잘못된 회수 출발지입니다.")

        if destination != "HOME":
            raise ValueError("잘못된 회수 목적지입니다.")

    # 이동 또는 복귀
    elif intent in {"move", "return_home"}:

        if target is not None:
            raise ValueError("이동 명령의 target이 잘못됐습니다.")

        if source is not None:
            raise ValueError("불필요한 출발지가 지정됐습니다.")

        if intent == "return_home" and destination != "HOME":
            raise ValueError("복귀 목적지가 잘못됐습니다.")

    # 조회, 집기, 미지원 명령
    elif intent in {"query", "pick", "unknown"}:

        if source is not None:
            raise ValueError("불필요한 출발지가 지정됐습니다.")

        if destination is not None:
            raise ValueError("불필요한 목적지가 지정됐습니다.")

    result =  {
        "intent": intent,
        "target": target,
        "source": source,
        "destination": destination
    }

    # 조회 유형 검증
    if intent == "query":

        query_type = parsed.get("query_type")

        if not isinstance(query_type, str):
            raise ValueError("조회 유형이 누락됐습니다.")

        if query_type not in VALID_QUERY_TYPES:
            raise ValueError("지원하지 않는 조회 유형입니다.")

        # 조회 대상이 필요한 질의
        if query_type in {
            "color_count",
            "color_presence",
            "object_color"
        }:
            if target is None:
                raise ValueError("조회 대상이 지정되지 않았습니다.")

        result["query_type"] = query_type

    return result


class IntentParser:

    def __init__(self, client):
        self.client = client

    def parse(self, command):
        prompt = PROMPT_TEMPLATE.format(
            command=command
        )

        response = self.client.chat_text(
            prompt,
            max_tokens=192
        )

        content = response[
            "choices"
        ][0]["message"]["content"]

        parsed = json.loads(
            strip_code_fence(content)
        )

        parsed = correct_locations(command, parsed)

        parsed = correct_query_target(command, parsed)

        return validate_intent(parsed)


def main():
    client = VLMClient()
    parser = IntentParser(client)

    print("===== Intent Parser Test =====")
    print("종료하려면 exit 또는 종료를 입력하세요.")

    while True:
        try:
            command = input(
                "\n작업 명령을 입력하세요: "
            ).strip()

            if command.lower() in {
                "exit", "quit", "종료"
            }:
                break

            if not command:
                continue

            start = time.perf_counter()

            result = parser.parse(command)

            elapsed = time.perf_counter() - start

            print("\n=== Intent Result ===")

            print(
                json.dumps(
                    result,
                    indent=2,
                    ensure_ascii=False
                )
            )

            print(f"Request time: {elapsed:.3f}s")

        except UnicodeDecodeError:
            print("입력 오류입니다. 다시 입력해 주세요.")

        except (KeyboardInterrupt, EOFError):
            print("\n프로그램을 종료합니다.")
            break

        except Exception as e:
            print(f"명령 해석 실패: {e}")


if __name__ == "__main__":
    main()
