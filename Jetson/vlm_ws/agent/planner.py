from intent_parser import VALID_DESTINATIONS, DELIVERY_DESTINATIONS

from simple_agent import (
    SUPPORTED_COLORS,
    COLOR_NAMES_KO,
    extract_requested_colors,
    validate_inventory
)


class Planner:

    def create_query_plan(self, intent_result, vision_result):

        query_type = intent_result.get("query_type")
        target = intent_result.get("target") or ""

        plan = {
            "status": "ready",
            "intent": "query",
            "query_type": query_type,
            "requires_approval": False,
            "steps": []
        }

        def reject(reason):
            return {
                **plan,
                "status": "rejected",
                "reason": reason
            }

        if vision_result is None:
            return reject("vision_result_missing")

        # 1. 특정 물체 색상 조회
        if query_type == "object_color":

            if vision_result.get("status") != "found":
                return reject(
                    vision_result.get("reason")
                    or vision_result.get("status")
                    or "vision_error"
                )

            color = vision_result.get("color")

            if color not in SUPPORTED_COLORS:
                return reject("invalid_color")

            plan["answer"] = {
                "color": color,
                "message": (
                    f"해당 블록은 {COLOR_NAMES_KO[color]}입니다."
                )
            }

            return plan

        # 지원하는 전체 블록 조회 유형 검증
        if query_type not in {
            "scene_summary",
            "total_count",
            "color_count",
            "color_presence"
        }:
            return reject("invalid_query_type")

        # 전체 블록 인식 결과 검증
        try:
            inventory = validate_inventory(vision_result)

        except ValueError:
            return reject("invalid_inventory")

        if inventory["status"] != "ok":
            return reject("vision_uncertain")

        counts = inventory["color_counts"]
        total = inventory["total_count"]

        # 2. 전체 블록 상태 조회
        if query_type == "scene_summary":

            parts = [
                f"{COLOR_NAMES_KO[color]} 블록 {count}개"
                for color, count in counts.items()
                if count > 0
            ]

            if total == 0:
                message = "현재 카메라에서 블록이 확인되지 않습니다."

            else:
                message = (
                    f"총 {total}개의 블록이 있습니다. "
                    + ", ".join(parts)
                    + "가 확인됩니다."
                )

            plan["answer"] = {
                "total_count": total,
                "color_counts": counts,
                "message": message
            }

        # 3. 전체 블록 개수 조회
        elif query_type == "total_count":

            plan["answer"] = {
                "total_count": total,
                "message": f"현재 총 {total}개의 블록이 있습니다."
            }

        # 4. 색상별 수량 및 존재 여부 조회
        elif query_type in {"color_count", "color_presence"}:

            colors = extract_requested_colors(target)

            if len(colors) == 0:
                return reject("missing_color")

            if len(colors) > 1:
                return reject("multiple_requested_colors")

            color = next(iter(colors))

            if color not in SUPPORTED_COLORS:
                return reject("unsupported_color")

            count = counts[color]
            color_name = COLOR_NAMES_KO[color]

            if query_type == "color_count":

                message = (
                    f"{color_name} 블록은 {count}개 있습니다."
                )

            else:

                if count > 0:
                    message = (
                        f"네, {color_name} 블록이 "
                        f"{count}개 있습니다."
                    )

                else:
                    message = (
                        f"현재 {color_name} 블록은 "
                        "카메라에서 확인되지 않습니다."
                    )

            plan["answer"] = {
                "color": color,
                "count": count,
                "present": count > 0,
                "message": message
            }

        return plan

    def create_retrieve_plan(self, intent_result, vision_result):

        source = intent_result.get("source")
        destination = intent_result.get("destination")

        # 출발지 검증
        if source not in {"P1", "P2"}:
            return {
                "status": "rejected",
                "reason": "invalid_source",
                "steps": []
            }

        # 목적지 검증
        if destination != "HOME":
            return {
                "status": "rejected",
                "reason": "invalid_destination",
                "steps": []
            }

        # 회수 대상 검증 여부 확인
        if vision_result is None:
            return {
                "status": "rejected",
                "reason": "retrieve_validation_missing",
                "steps": []
            }

        if (
            vision_result.get("status") != "deferred"
            or vision_result.get("verification") != "deferred_to_rb2"
        ):
            return {
                "status": "rejected",
                "reason": (
                    vision_result.get("reason")
                    or "retrieve_validation_failed"
                ),
                "steps": []
            }

        color = vision_result.get("color")

        if color not in SUPPORTED_COLORS:
            return {
                "status": "rejected",
                "reason": "invalid_color",
                "steps": []
            }

        steps = [
            {
                "tool": "navigate",
                "arguments": {"destination": source}
            },
            {
                "tool": "pick_object",
                "arguments": {"color": color}
            },
            {
                "tool": "navigate",
                "arguments": {"destination": "HOME"}
            },
            {
                "tool": "place_object",
                "arguments": {}
            }
        ]

        for index, step in enumerate(steps, start=1):
            step["step"] = index

        return {
            "status": "ready",
            "intent": "retrieve",
            "source": source,
            "destination": destination,
            "verification": "deferred_to_rb2",
            "requires_approval": True,
            "steps": steps
        }

    def create_plan(self, intent_result, vision_result=None):
        intent = intent_result["intent"]
        destination = intent_result["destination"]

        # 정보 조회 계획
        if intent == "query":
            return self.create_query_plan(
                intent_result,
                vision_result
            )

        # 회수 계획
        if intent == "retrieve":
            return self.create_retrieve_plan(
                intent_result,
                vision_result
            )

        if intent == "deliver":
            if intent_result.get("source") != "HOME":
                return {
                    "status": "rejected",
                    "reason": "invalid_source",
                    "steps": []
                }

            if destination not in DELIVERY_DESTINATIONS:
                return {
                    "status": "rejected",
                    "reason": "invalid_destination",
                    "steps": []
                }
        
        # 지원하지 않는 명령
        if intent == "unknown":
            return {
                "status": "rejected",
                "reason": "unknown_intent",
                "steps": []
            }

        # 이미지 기반 대상 식별이 필요한 명령
        if intent in {"pick", "deliver"}:

            if vision_result is None:
                return {
                    "status": "rejected",
                    "reason": "vision_result_missing",
                    "steps": []
                }

            if vision_result["status"] != "found":
                return {
                    "status": "rejected",
                    "reason": vision_result["status"],
                    "steps": []
                }

            color = vision_result["color"]

            if color not in SUPPORTED_COLORS:
                return {
                    "status": "rejected",
                    "reason": "invalid_color",
                    "steps": []
                }

        # 목적지 검증
        if intent in {"move", "deliver", "return_home"}:
            if destination not in VALID_DESTINATIONS:
                return {
                    "status": "rejected",
                    "reason": "invalid_destination",
                    "steps": []
                }

        # 물체 집기
        if intent == "pick":
            steps = [
                {
                    "tool": "pick_object",
                    "arguments": {
                        "color": color
                    }
                }
            ]

        # 물체 배송
        elif intent == "deliver":
            steps = [
                {
                    "tool": "pick_object",
                    "arguments": {
                        "color": color
                    }
                },
                {
                    "tool": "navigate",
                    "arguments": {
                        "destination": destination
                    }
                },
                {
                    "tool": "place_object",
                    "arguments": {}
                }
            ]

        # 목적지 이동
        elif intent == "move":
            steps = [
                {
                    "tool": "navigate",
                    "arguments": {
                        "destination": destination
                    }
                }
            ]

        # 출발점 복귀
        elif intent == "return_home":
            steps = [
                {
                    "tool": "navigate",
                    "arguments": {
                        "destination": "HOME"
                    }
                }
            ]

        else:
            return {
                "status": "rejected",
                "reason": "unsupported_intent",
                "steps": []
            }

        # 작업 순서 부여
        for index, step in enumerate(steps, start=1):
            step["step"] = index

        return {
            "status": "ready",
            "intent": intent,
            "requires_approval": True,
            "steps": steps
        }
