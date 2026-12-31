# RB1–Jetson 통신 규약 협의안

- 기준일: 2026-12-22 (KST)
- 대상: AI Agent 및 VLM 기반 공정·물류 로봇 통합
- 범위: 단일 블록 배송(deliver), 회수(retrieve)
- 상태: 팀 협의용 초안. 기존 Agent Phase 6.4 계획 JSON을 보존하고, 메시지 구분·작업 ID·Dobot 제어 인터페이스를 신규 제안한다. 네트워크 전송 방식과 실제 장비 통합은 미확정이다.

## 1. 시스템 구성 및 역할

| 장치 | 담당 역할 |
|---|---|
| RB1 중앙 서버 | 자연어 입력, Jetson 요청/응답 처리, 시나리오 판단·승인, 전체 FSM, 공정 동기화 및 완료 보고 |
| Jetson Orin Nano | 자연어 파싱, VLM 검증, 계획 JSON 생성, RealSense 최신 이미지, HSV/Contour 및 Homography 좌표 산출, Dobot 제어·결과 보고 |
| Dobot | 승인된 단일 블록 Pick & Place 및 검증된 대기 자세 복귀 |
| Conveyor 및 서보 | 물품 이송 및 분류, 공정 완료 신호 반환 (RB1 담당으로 가정, 협의 필요) |
| RB2 TurtleBot3 | 지정 위치 이동, HOME 복귀 및 초기 방향 정렬 |
| SO-101 | 현장 물체 검증, Pick, Place, 초기 자세 복귀 |

기존 Phase 6.4에서는 RB1이 Dobot을 직접 제어하는 안도 검토했으나, 본 협의안은 Jetson에 Dobot을 USB로 직접 연결하는 구조를 전제로 한다. 서버에 Dobot 좌표를 별도 전송하지 않는다. 실제 제어 주체 및 USB 연결은 팀에서 확정해야 한다.

```text
사용자 자연어 입력
        |
        v
     RB1 중앙 서버 <----> Jetson (VLM / Agent / CV / RealSense)
        |                     |
        |                     +-- Dobot (USB Serial)
        |
        +-- Conveyor / Servo
        +-- RB2 (TurtleBot3 + SO-101)
```

## 2. 전체 시나리오

```text
시스템 시작
  |
자연어 Input 대기
  |
Jetson에 전송
  |
JSON 수신
  |
시나리오 판단·승인
  |
  +-------------------------------+
  |                               |
deliver                         retrieve
  |                               |
Jetson에 Dobot 작업 요청          |
  |                               |
Dobot 및 공정 실행                |
  |                               |
완료 신호 대기                    |
  |                               |
RB2 수령 작업대 이동              RB2 P1 이동
  |                               |
SO-ARM Pick                       SO-ARM Pick
  |                               |
RB2 목적지 A 이동                 RB2 HOME 이동
  |                               |
SO-ARM Place                      SO-ARM Place
  |                               |
  +-------------------------------+
                  |
            SO-ARM 초기화
                  |
            TurtleBot HOME 복귀
                  |
            초기 방향 정렬 확인
                  |
            작업 완료 보고
                  |
            다음 자연어 입력 대기
```

A와 P1은 예시 위치이다. 회수에서는 이미 HOME에 도착해 하역한 상태라면 HOME 이동 명령을 중복 실행하지 않고 복귀 상태를 확인한다. 배송 수령 작업대의 정확한 위치 ID는 별도 합의한다.

## 3. 통신 메시지 종류

| type | 송신 → 수신 | 의미 |
|---|---|---|
| plan_request | RB1 → Jetson | 자연어 명령 전달 |
| plan_response | Jetson → RB1 | Agent 계획 또는 거부 응답 |
| dobot_request | RB1 → Jetson | 승인된 Dobot 작업 요청 |
| dobot_result | Jetson → RB1 | Dobot 작업의 물리적 실행 결과 |

위 4개 메시지는 RB1–Jetson 간 최소 규약이다. RB1–RB2 및 Conveyor 통신은 담당자와 별도 합의한다.

## 4. JSON 공통 규칙

| 필드 | 자료형 | 정의 |
|---|---|---|
| type | string | 메시지 구분 |
| task_id | string | RB1이 부여하는 고유 작업 ID. 해당 작업의 요청과 응답에서 동일하게 사용 |
| command | string | 사용자 자연어 요청 (plan_request) |
| status | string | 계획 또는 실제 실행 상태 |
| intent | string | deliver, retrieve, query 등 Agent 의도 |
| requires_approval | boolean | 물리 실행 전 승인 필요 여부 |
| steps | array | 순서가 있는 Agent 계획 |
| reason | string 또는 null | 거부·실패 원인. 성공한 Dobot 결과에서는 null |
| color | string | 단일 블록 색상 (dobot_request) |

- JSON, UTF-8 인코딩 권장.
- 필드명 및 열거값은 영문 표기와 대소문자를 그대로 유지한다.
- step은 1부터 연속된 정수, tool은 문자열, arguments는 객체이다.
- 기존 계획 응답의 유형별 필드 차이(예: retrieve에만 source/destination/verification)를 유지한다.
- 모든 JSON 예시는 단일 작업 기준이며 다중 블록·수량 및 작업대 간 직접 이송은 제외한다.

### 지원 색상

`red`, `orange`, `yellow`, `green`, `blue`, `purple`

### 위치 ID

| ID | 의미 |
|---|---|
| A | 배송 구역 A |
| B | 배송 구역 B |
| P1 | 작업대 1 |
| P2 | 작업대 2 |
| HOME | 공장 / 복귀 및 회수 하역 위치 |

A/B와 P1/P2는 독립된 위치이며 별칭으로 변환하지 않는다. P0는 사용하지 않는다. deliver는 HOME에서 A/B/P1/P2로, retrieve는 P1/P2에서 HOME으로 이동한다.

## 5. 자연어 요청 및 Agent 계획 응답

### 5.1 RB1 → Jetson: 요청

```json
{
  "type": "plan_request",
  "task_id": "001",
  "command": "빨간색 블록을 A 구역으로 옮겨줘"
}
```

Jetson은 기존 agent_service의 계획 생성 기능을 호출하며, 이 요청만으로 실제 장비를 작동시키지 않는다.

### 5.2 Jetson → RB1: 배송 계획

```json
{
  "type": "plan_response",
  "task_id": "001",
  "status": "ready",
  "intent": "deliver",
  "requires_approval": true,
  "steps": [
    {
      "step": 1,
      "tool": "pick_object",
      "arguments": {"color": "red"}
    },
    {
      "step": 2,
      "tool": "navigate",
      "arguments": {"destination": "A"}
    },
    {
      "step": 3,
      "tool": "place_object",
      "arguments": {}
    }
  ]
}
```

RB1은 intent로 시나리오를 선택하고 steps의 tool 및 arguments에서 색상과 목적지를 추출한다. deliver의 pick_object는 Dobot 및 후속 공정, RB2 집기로 이어지는 의미적 단계이며 모든 물리 동작을 하나의 tool로 직접 수행한다는 뜻이 아니다.

### 5.3 RB1 → Jetson: 회수 요청

```json
{
  "type": "plan_request",
  "task_id": "002",
  "command": "작업대 1에서 파란색 블록을 공장으로 가져와"
}
```

### 5.4 Jetson → RB1: 회수 계획

```json
{
  "type": "plan_response",
  "task_id": "002",
  "status": "ready",
  "intent": "retrieve",
  "source": "P1",
  "destination": "HOME",
  "verification": "deferred_to_rb2",
  "requires_approval": true,
  "steps": [
    {
      "step": 1,
      "tool": "navigate",
      "arguments": {"destination": "P1"}
    },
    {
      "step": 2,
      "tool": "pick_object",
      "arguments": {"color": "blue"}
    },
    {
      "step": 3,
      "tool": "navigate",
      "arguments": {"destination": "HOME"}
    },
    {
      "step": 4,
      "tool": "place_object",
      "arguments": {}
    }
  ]
}
```

retrieve에서는 공장 RealSense를 사용하여 대상 존재를 검증하지 않는다. RB2 현장 비전 및 SO-101의 대상 확인·집기 검증이 필요하다. Dobot과 컨베이어의 선행 동작은 호출하지 않는다.

### 5.5 Jetson → RB1: 계획 거부

```json
{
  "type": "plan_response",
  "task_id": "003",
  "status": "rejected",
  "reason": "not_found",
  "steps": []
}
```

RB1은 rejected일 때 물리 작업을 시작하지 않는다.

### 5.6 정보 조회 (물리 실행 없음)

```json
{
  "type": "plan_response",
  "task_id": "004",
  "status": "ready",
  "intent": "query",
  "requires_approval": false,
  "answer": {"color": "red"},
  "steps": []
}
```

query는 사용자에게 응답만 제공한다. ready라는 이유만으로 장비를 작동시키지 않는다. 기타 intent의 실제 물리 실행 지원은 별도 합의한다.

## 6. Dobot 제어 메시지 (신규 제안)

### 6.1 RB1 → Jetson: 작업 요청

```json
{
  "type": "dobot_request",
  "task_id": "001",
  "color": "red"
}
```

RB1이 배송 계획을 검증하고 실행 승인했으며 장비가 준비된 경우에만 송신한다. Jetson은 작업 ID·색상·장비 상태를 확인해 승인된 계획과 일치하는 요청만 처리한다.

Jetson 내부 수행 순서:

1. 최신 RealSense 이미지 확보
2. HSV/Contour로 대상 색상의 블록 검출 및 유일성 확인
3. 중심 픽셀을 Homography 기반 Dobot 좌표로 변환
4. 보정 유효성, 좌표 작업범위, 접근 경로 및 장비 상태 검증
5. 승인된 Pick & Place 루틴 실행 (컨베이어 투입)
6. Dobot이 검증된 대기 자세로 복귀하고 공정 영역을 벗어났는지 확인
7. 작업 결과 반환

Homography 및 물리 실행은 실제 배치에서 교정·검증해야 한다. 계획 생성 시점의 영상이나 임의 좌표를 그대로 재사용하지 않는다.

### 6.2 Jetson → RB1: 성공 응답

```json
{
  "type": "dobot_result",
  "task_id": "001",
  "status": "completed",
  "reason": null
}
```

completed는 Dobot의 물리 작업과 안전한 이탈까지 확인했다는 의미이다. 컨베이어 및 전체 배송 완료를 의미하지 않는다. RB1은 별도의 컨베이어 이송·수령 준비 완료 조건을 확인한 후 RB2를 이동시킨다.

### 6.3 Jetson → RB1: 실패 응답

```json
{
  "type": "dobot_result",
  "task_id": "001",
  "status": "failed",
  "reason": "not_found"
}
```

failed 수신 시 RB1은 해당 작업의 후속 공정을 차단하고 현장 상태를 확인한다. 실패 원인에 따른 복구 및 재승인 없이 자동 재시도하지 않는다.

## 7. 시나리오별 통신 순서

### Scenario 1: deliver

| 순서 | 주체 | 처리/완료 조건 |
|---|---|---|
| 1 | RB1 → Jetson | plan_request |
| 2 | Jetson → RB1 | plan_response (ready, deliver) |
| 3 | RB1 | 계획 및 장비 상태 검증과 승인 |
| 4 | RB1 → Jetson | dobot_request (color, task_id) |
| 5 | Jetson | 검출, 좌표 산출·검증, Dobot Pick & Place |
| 6 | Jetson → RB1 | dobot_result (completed 또는 failed) |
| 7 | RB1 | Dobot 이탈 및 컨베이어 공정 완료 확인 |
| 8 | RB1 → RB2 | 수령 작업대 이동 |
| 9 | RB2 / SO-101 | 물체 확인 및 Pick |
| 10 | RB2 | 요청 목적지 이동 |
| 11 | SO-101 | Place 및 초기화 |
| 12 | RB2 | HOME 복귀 및 초기 방향 정렬 |
| 13 | RB1 | 최종 완료 보고 후 다음 명령 대기 |

### Scenario 2: retrieve

| 순서 | 주체 | 처리/완료 조건 |
|---|---|---|
| 1 | RB1 → Jetson | plan_request |
| 2 | Jetson → RB1 | plan_response (ready, retrieve) |
| 3 | RB1 | 계획 및 장비 상태 검증과 승인 |
| 4 | RB1 → RB2 | P1/P2 이동 |
| 5 | RB2 / SO-101 | 현장 대상 검증 및 Pick |
| 6 | RB2 | HOME 이동 |
| 7 | SO-101 | Place 및 초기화 |
| 8 | RB2 | HOME 상태 및 초기 방향 정렬 확인 |
| 9 | RB1 | 최종 완료 보고 후 다음 명령 대기 |

두 시나리오 모두 각 단계의 성공을 확인한 후 다음 단계로 넘어간다.

## 8. 상태 및 실패 처리

| status | 의미 |
|---|---|
| ready | Agent 계획 생성·검증 완료. 실행 또는 승인 완료가 아님 |
| rejected | 계획 거부. 물리 실행 금지 |
| running | 실제 서브시스템 작업 진행 중 (중간 알림 사용 여부 협의) |
| completed | 해당 서브시스템 작업 완료 |
| failed | 해당 서브시스템 실행 실패 |

| reason 예시 | 설명 |
|---|---|
| not_found | 대상 없음 / 인식 실패 |
| ambiguous | 대상 모호 |
| unsupported_color | 지원하지 않는 색상 |
| invalid_source / invalid_destination | 유효하지 않은 출발지 또는 목적지 |
| frame_missing / frame_stale / frame_read_error | 이미지 미확보·오래된 이미지·읽기 실패 |
| calibration_required | 좌표 보정 필요 |
| coordinate_out_of_range | 좌표 작업 영역 밖 (신규 제안) |
| dobot_error | Dobot 실행 이상 (신규 제안) |
| timeout | 응답 기한 초과 (신규 제안) |
| busy | 다른 작업 진행 중 (신규 제안) |
| agent_error | Agent 내부 오류 |

실패 사유 문자열 전체가 현재 구현된 것은 아니며, 실제 코드와 대조해 확정한다. 미지의 reason도 실패로 처리한다.

### 작업 동기화 및 중복 방지

- 한 번에 하나의 물류 작업 수행을 기본 정책으로 제안한다.
- task_id는 RB1에서 고유하게 생성하며 모든 메시지와 로그에 동일하게 유지한다.
- 동일 task_id의 dobot_request를 재수신하더라도 실제 Pick & Place를 중복 수행하지 않는다. 이미 완료됐다면 저장된 결과를 사용하고, 실행 중이면 실행 중 상태를 보고한다(중간 알림 규약 확정 필요).
- 메시지의 type/task_id가 예상과 다르면 다음 공정으로 넘어가지 않고 상태 확인한다.
- 통신 타임아웃은 로봇 정지나 실제 작업 실패를 자동으로 보장하지 않는다. RB1은 후속 공정을 차단하고 실물 및 장비 상태를 확인한다.
- 연결 종료나 장애 후에는 자동 재실행·강제 Homing을 하지 않는다. 재가동 및 안전한 복구는 현장 확인을 거친다.

## 9. 추가 합의 체크리스트

- [ ] TCP Socket / HTTP / WebSocket 중 네트워크 통신 방식
- [ ] 각 장치의 네트워크 서버/클라이언트 역할 및 연결 방향
- [ ] IP 주소와 포트 번호
- [ ] 메시지 경계: TCP 사용 시 UTF-8 NDJSON(줄바꿈 구분) 또는 길이 헤더 중 하나 선택; TCP recv 한 번을 메시지 한 개로 간주하지 않음
- [ ] 연결 유지·재연결 및 상태 조회 방식
- [ ] 작업 ID 형식, 중복 처리 및 타임아웃
- [ ] 승인 주체와 승인 조건
- [ ] Dobot USB 연결·제어 주체 (Jetson 직접 제어 가정 확정)
- [ ] 컨베이어와 서보 제어 주체 및 완료 조건
- [ ] 배송 수령 작업대 위치 ID와 RB2 이동·SO-101 명령 규약
- [ ] DB/로그 및 전체 작업 종료 조건
- [ ] 정상 배송, 정상 회수, 대상 부재·장비 장애·연결 중단·중복 요청 시험

## 10. 구현 상태 및 변경 범위

- 기존 Phase 6.4: VLM/Agent의 deliver 3단계, retrieve 4단계 계획, 색상·위치 검증 출력 규약 유지.
- 신규 제안: type 및 task_id, dobot_request / dobot_result, 작업 동기화와 실패 처리.
- 네트워크 래퍼는 기존 agent_service 출력에 type/task_id를 추가하는 방식으로 구현할 수 있다. 모델 및 Agent 계획 자체를 다시 설계할 필요는 없다.
- 실제 통신 전송 방식, Jetson의 Dobot 물리 제어 및 전체 공정 통합은 아직 검증되지 않았다.

기준 기록: VLM_Agent_Phase6_4_Changes_and_JSON_Protocol_20261222.md 및 Factory_Logistics_Integrated_Scenario_20261222.md, 12월 22일 공유된 서버 FSM과 후속 Jetson 직접 Dobot 제어 협의안.
