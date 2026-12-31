
import json
import time
import re
import readline
from pathlib import Path
from vlm_client import VLMClient


# ==================================================
# 1. Prompt Template
# ==================================================

PROMPT_TEMPLATE = """
You are a vision module for an industrial logistics robot.

The user's command is written in Korean.

Your task is to identify the exact target specified
by the user, not to choose a target yourself.

Color classification rules:
- The supported block colors are red, blue, yellow,
  green, orange, and purple.
- Classify the color of the block itself, not its
  shadow, reflection, or surrounding objects.
- Distinguish red from orange.
- Distinguish yellow from orange.
- Distinguish blue from purple.
- Yellow blocks may appear golden under different
  lighting conditions.
- Never substitute a similar color for the requested color.
- The requested color and detected color must match exactly.
- If the requested color is not supported,
  return "not_found".
- If the requested color is absent from the image,
  return "not_found".
- Do not select the closest matching color.

Strict decision rules:
1. If exactly one object matches the user's description,
   return "found".
2. If no object matches the description,
   return "not_found".
3. If multiple objects match the description,
   return "ambiguous".
4. If the user does not specify a distinguishing
   attribute such as color or position, and multiple
   objects exist, return "ambiguous".
5. Never select an arbitrary object.
6. Never guess the user's intention.

Examples:
- "빨간색 블록을 집어" with one red block:
  {{"status": "found", "color": "red"}}

- "주황색 블록을 집어" with one orange block:
  {{"status": "found", "color": "orange"}}

- "보라색 블록을 집어" with one purple block:
  {{"status": "found", "color": "purple"}}

- "주황색 블록을 집어" when only yellow blocks exist:
  {{"status": "not_found", "color": null}}

- "보라색 블록을 집어" when only blue blocks exist:
  {{"status": "not_found", "color": null}}

- "빨간색 블록을 집어" when only orange blocks exist:
  {{"status": "not_found", "color": null}}

- "검은색 블록을 집어" with an unsupported color:
  {{"status": "not_found", "color": null}}

- "블록을 집어" with multiple blocks:
  {{"status": "ambiguous", "color": null}}

- "아무 블록이나 집어" with multiple blocks:
  {{"status": "ambiguous", "color": null}}

Return only JSON with keys "status" and "color".
Return color names in English.
Return null for color when the status is not "found".

User command: "{command}"
"""


INVENTORY_PROMPT = """
You are a visual inventory module for an industrial
logistics robot.

Analyze the provided camera image and count all
visible supported blocks by their colors.

Supported block colors:
- red
- blue
- yellow
- green
- orange
- purple

Rules:
- Count each visible block only once.
- Multiple blocks of the same color are allowed.
- Count the color of the block itself, not its
  shadow, reflection, or surrounding objects.
- Distinguish red from orange.
- Distinguish yellow from orange.
- Distinguish blue from purple.
- Yellow blocks may appear golden under different
  lighting conditions.
- Ignore background objects.
- Never guess hidden objects.
- Never substitute a similar color.
- Return zero for absent supported colors.
- Always include all six supported colors.
- If reliable analysis is impossible, return uncertain.
- An empty scene is a valid result with all counts zero.

Example of a scene containing two red blocks
and one blue block:

{
    "status": "ok",
    "color_counts": {
        "red": 2,
        "blue": 1,
        "yellow": 0,
        "green": 0,
        "orange": 0,
        "purple": 0
    }
}

If reliable analysis is impossible:

{
    "status": "uncertain",
    "color_counts": null
}

Return only JSON.
Analyze the actual image instead of copying
the example values.
"""


# ==================================================
# 2. Color Configuration
# ==================================================

SUPPORTED_COLORS = {
    "red",
    "blue",
    "yellow",
    "green",
    "orange",
    "purple"
}

COLOR_MAP = {
    "빨강": "red",
    "빨간": "red",
    "빨갛": "red",
    "적색": "red",

    "파랑": "blue",
    "파란": "blue",
    "파랗": "blue",
    "청색": "blue",

    "노랑": "yellow",
    "노란": "yellow",
    "노랗": "yellow",
    "황색": "yellow",

    "초록": "green",
    "녹색": "green",

    "주황": "orange",
    "오렌지": "orange",

    "보라": "purple",
    "자주": "purple",

    "검정": "black",
    "검은": "black",
    "까만": "black",
    "흑색": "black",

    "흰색": "white",
    "하얀": "white",
    "하양": "white",
    "백색": "white",

    "분홍": "pink",
    "핑크": "pink",

    "회색": "gray",
    "갈색": "brown",
    "하늘색": "sky_blue"
}

COLOR_NAMES_KO = {
    "red": "빨간색",
    "blue": "파란색",
    "yellow": "노란색",
    "green": "초록색",
    "orange": "주황색",
    "purple": "보라색"
}


# ==================================================
# 3. Requested Color Extraction
# ==================================================

def extract_requested_colors(command):
    keywords = sorted(
        COLOR_MAP.keys(),
        key=len,
        reverse=True
    )

    pattern = "|".join(
        re.escape(keyword)
        for keyword in keywords
    )

    matches = re.findall(pattern, command)

    return {
        COLOR_MAP[keyword]
        for keyword in matches
    }


# ==================================================
# 4. VLM Response Parsing
# ==================================================

def extract_content(response_json):
    return response_json["choices"][0]["message"]["content"]


def strip_code_fence(text):
    text = text.strip()

    if text.startswith("```") and text.endswith("```"):
        lines = text.splitlines()

        if len(lines) >= 3:
            return "\n".join(lines[1:-1]).strip()

    return text


# ==================================================
# 5. Agent Validation
# ==================================================

def validate_result(command, parsed):
    requested_colors = extract_requested_colors(command)

    if not isinstance(parsed, dict):
        raise ValueError("JSON 객체가 아닙니다.")

    if "status" not in parsed or "color" not in parsed:
        raise ValueError("필수 JSON 필드가 누락됐습니다.")

    status = parsed["status"]
    detected_color = parsed["color"]

    valid_statuses = (
        "found",
        "not_found",
        "ambiguous"
    )

    if status not in valid_statuses:
        raise ValueError("유효하지 않은 status입니다.")

    if status == "found":
        if not isinstance(detected_color, str):
            raise ValueError("인식 색상이 문자열이 아닙니다.")

        if detected_color not in SUPPORTED_COLORS:
            raise ValueError("지원하지 않는 인식 색상입니다.")

    elif detected_color is not None:
        raise ValueError("color는 null이어야 합니다.")

    result = {
        "requested_color": (
            next(iter(requested_colors))
            if len(requested_colors) == 1
            else None
        ),
        "detected_color": detected_color,
        "status": status,
        "color": detected_color,
        "reason": None
    }

    # 여러 색상이 요청된 경우
    if len(requested_colors) > 1:
        result["status"] = "ambiguous"
        result["color"] = None
        result["reason"] = "multiple_requested_colors"

    # 지원하지 않는 색상이 요청된 경우
    elif requested_colors - SUPPORTED_COLORS:
        result["status"] = "not_found"
        result["color"] = None
        result["reason"] = "unsupported_color"

    # 요청 색상과 VLM 인식 색상이 다른 경우
    elif status == "found" and requested_colors:
        if detected_color not in requested_colors:
            result["status"] = "not_found"
            result["color"] = None
            result["reason"] = "color_mismatch"

    return result


def validate_inventory(parsed):

    if not isinstance(parsed, dict):
        raise ValueError("JSON 객체가 아닙니다.")

    status = parsed.get("status")
    counts = parsed.get("color_counts")

    # 인식이 불확실한 경우
    if status == "uncertain":

        if counts is not None:
            raise ValueError("잘못된 uncertain 응답입니다.")

        return {
            "status": "uncertain",
            "total_count": None,
            "color_counts": None
        }

    if status != "ok":
        raise ValueError("잘못된 inventory status입니다.")

    if not isinstance(counts, dict):
        raise ValueError("잘못된 color_counts 형식입니다.")

    # 지원 색상 검증
    if set(counts.keys()) != SUPPORTED_COLORS:
        raise ValueError("색상 필드가 누락되거나 잘못됐습니다.")

    # 수량 검증
    for color, count in counts.items():

        if type(count) is not int:
            raise ValueError(f"잘못된 수량 형식: {color}")

        if count < 0:
            raise ValueError(f"음수 수량: {color}")

    return {
        "status": "ok",
        "total_count": sum(counts.values()),
        "color_counts": counts
    }


def inspect_scene(client, image_path):

    start = time.perf_counter()

    response = client.chat_with_image(
        image_path,
        INVENTORY_PROMPT
    )

    content = extract_content(response)

    print("\n=== Inventory Raw Response ===")
    print(content)

    parsed = json.loads(
        strip_code_fence(content)
    )

    result = validate_inventory(parsed)

    elapsed = time.perf_counter() - start

    print(f"Inventory inference time: {elapsed:.3f}s")

    return result


# ==================================================
# 6. Main Agent Loop
# ==================================================

def main():
    client = VLMClient()

    image_path = (
        Path(__file__).resolve().parent.parent
        / "test.jpg"
    )

    if not image_path.is_file():
        print(f"이미지를 찾을 수 없습니다: {image_path}")
        return

    print("===== VLM Agent Started =====")
    print(f"Input image: {image_path}")
    print("종료하려면 exit 또는 종료를 입력하세요.")

    while True:

        # 6.1. 사용자 입력
        try:
            command = input(
                "\n작업 명령을 입력하세요: "
            ).strip()

        except UnicodeDecodeError:
            print("입력 인코딩 오류입니다. 다시 입력해 주세요.")
            continue

        except (KeyboardInterrupt, EOFError):
            print("\nAgent를 종료합니다.")
            break

        # 6.2. 종료 명령 확인
        if command.lower() in ["exit", "quit", "종료"]:
            print("Agent를 종료합니다.")
            break

        if not command:
            continue

        try:
            # 6.3. 요청 색상 추출
            requested_colors = extract_requested_colors(
                command
            )

            print("\n=== Requested Colors ===")
            print(sorted(requested_colors))

            # 6.4. Prompt 생성
            prompt = PROMPT_TEMPLATE.format(
                command=command
            )

            # 6.5. VLM API 호출
            start = time.perf_counter()

            response = client.chat_with_image(
                image_path,
                prompt
            )

            elapsed = time.perf_counter() - start

            # 6.6. VLM 원본 응답 출력
            content = extract_content(response)

            print("\n=== Raw Response ===")
            print(content)

            # 6.7. JSON 파싱
            content = strip_code_fence(content)
            parsed = json.loads(content)

            print("\n=== Parsed Result ===")
            print(
                json.dumps(
                    parsed,
                    indent=2,
                    ensure_ascii=False
                )
            )

            # 6.8. Agent 검증
            validated = validate_result(
                command,
                parsed
            )

            print("\n=== Validated Result ===")
            print(
                json.dumps(
                    validated,
                    indent=2,
                    ensure_ascii=False
                )
            )

            # 6.9. 최종 결과
            print("\n=== Agent Decision ===")

            if validated["status"] == "found":
                print(
                    "대상 식별 성공: "
                    f"{validated['color']}"
                )

            elif validated["status"] == "not_found":
                print("요청한 대상과 일치하는 물체를 찾지 못했습니다.")

            elif validated["status"] == "ambiguous":
                print("대상이 모호합니다. 구체적으로 입력해 주세요.")

            print(f"\nRequest time: {elapsed:.3f}s")

        except json.JSONDecodeError:
            print("VLM 응답이 올바른 JSON 형식이 아닙니다.")

        except KeyboardInterrupt:
            print("\nAgent를 종료합니다.")
            break

        except Exception as e:
            print(f"처리 오류: {e}")


if __name__ == "__main__":
    main()
