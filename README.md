# Factory OH

**VLM·AI Agent 기반 생산 지원 모빌리티 로봇 시스템**

## 1. 프로젝트 소개

Factory OH는 생산 현장에서 작업자가 한국어 자연어로 요청한 자재의 **배송과 회수**를 수행하는 물류 로봇 시스템이다. Jetson Orin Nano의 Vision-Language Model(VLM)이 명령과 카메라 영상을 해석해 작업 계획을 생성하고, RB1 중앙 서버가 각 장비의 준비·승인·완료 상태를 관리한다. Dobot Magician과 컨베이어가 공장 내 물체를 이송하고, SO-101 로봇팔을 장착한 TurtleBot3가 작업대와 공장 사이에서 운반한다.

본 프로젝트는 단순한 자연어 응답을 넘어 **인식 → 계획 → 승인 → 장비 제어 → 공정 상태 검증**을 하나의 시스템으로 연결하는 것을 목표로 하였다.

### 핵심 기능

- 한국어 자연어 기반 블록 상태 조회, 단일 물체 배송 및 회수 계획
- Jetson CUDA 기반 온디바이스 멀티모달 추론
- RealSense RGB 영상 기반 블록 검출 및 Homography 좌표 변환
- Dobot Magician Pick & Place와 스테퍼 컨베이어 제어
- TurtleBot3 Waffle Pi의 작업대 주행 및 위치 정렬
- SO-101의 손목 카메라 기반 블록 인식, 역기구학 기반 집기·놓기
- TCP 기반 공정 관제, 작업 승인, 상태 동기화 및 오류 처리
- PC 기반 공정 시뮬레이션, 관제 UI, RoboDK 디지털 트윈 및 로봇팔 학습 연구

### 프로젝트 개발 이력

| 구분 | 내용 |
|---|---|
| SSAFY 팀 프로젝트 | VLM·AI Agent와 물류 로봇, 공정 관제 시스템의 설계·구현 및 통합 |
| `v1.0.0-ssafy` (기준 태그) | SSAFY 프로젝트 종료 시점의 통합 코드 |
| 향후 개인 개발 | 인식·추론 최적화, 공정 검증, 통신 안정성 및 재현성 개선 예정 |

## 2. 시스템 아키텍처

```mermaid
flowchart TD
    U["작업자 · 자연어 입력"] --> RB1["RB1 · 중앙 관제 / FSM"]
    RB1 <-->|"TCP JSON · 9200 / 계획·Dobot 요청"| J["Jetson Orin Nano · AI Agent"]
    J <-->|"로컬 HTTP · 8080"| L["llama.cpp · Qwen3-VL"]
    R["RealSense D435i"] --> F["RGB 최신 프레임"]
    F --> J
    F --> CV["HSV / Contour + Homography"]
    CV --> D["Dobot Service / USB Driver"]
    J --> D
    D --> DO["Dobot Magician"]
    DO -->|"블록 상차"| BELT["컨베이어"]
    RB1 -->|"GPIO / Stepper 제어"| BELT
    RB1 <-->|"TCP · 9000 / 상태·작업 결과"| RB2["RB2 · 모바일 로봇 제어"]
    RB2 --> N["ROS 2 · HOME 상대 오도메트리"]
    RB2 --> A["SO-101 · 손목 카메라 / FK·IK"]
    N --> T["TurtleBot3 Waffle Pi"]
    A --> T
    BELT -->|"HOME에서 물체 인계"| A
```

| 구성 | 역할 |
|---|---|
| RB1 (Raspberry Pi) | 자연어 명령 중계, 계획 승인, FSM, 장비 상태, 컨베이어 및 공정 순서 관리 |
| Jetson Orin Nano Super | VLM 로컬 추론, Intent/대상 검증, 작업 계획, RGB 비전 및 Dobot 제어 |
| Dobot Magician | 공장 블록의 실제 집기와 컨베이어 상차 |
| Conveyor | 상차된 물체를 HOME 수령점으로 이송 |
| RB2 (Raspberry Pi / TurtleBot3 Waffle Pi) | HOME 상대 오도메트리 주행 및 도킹·정렬 |
| SO-101 | 현장 손목 카메라 인식 및 IK 기반 블록 집기·운반·하역 |
| Laptop / Simulation | 자연어 입력 도구, ROS 주행 실험, 모의 관제·장비, 디지털 트윈 |

## 3. 기술 스택

| 영역 | 기술 |
|---|---|
| Edge AI | NVIDIA Jetson Orin Nano Super, CUDA 12.6(개발 환경), llama.cpp, Qwen3-VL-2B-Instruct GGUF Q4_K_M, F16 mmproj |
| AI Agent | Python, Prompt Engineering, Intent Parsing, JSON Validation, Rule-based Planning, Tool Dispatcher |
| Computer Vision | RealSense D435i RGB, OpenCV, HSV, Morphology, Contour, Homography, 손목 카메라 아핀 보정 |
| Robot Control | Dobot Magician USB Serial, MOVJ/MOVL, SO-101, Feetech SDK, FK/IK, URDF |
| Navigation | TurtleBot3 Waffle Pi, LiDAR, ROS 2 Humble, 오도메트리 기반 Teach & Repeat, SLAM/Nav2 실험 |
| 공정 및 통신 | TCP JSON-line, HTTP JSON, FSM, 작업 ID/단계 ID, GPIO/Stepper, 상태 갱신 |
| Simulation / Research | Python 모의 장비, 웹 관제, RoboDK, STEP/STL, LeRobot Diffusion Policy 연구 |

LLM 학습이나 양자화 알고리즘 자체 구현이 아니라, 배포 가능한 양자화 GGUF 모델을 Jetson 환경에서 활용하였다. SLAM/Nav2와 Diffusion Policy는 실험 개발 경로이며, 아래 최종 현장 구현과 구분한다.

## 4. 동작 시나리오

### 4.1 배송 (Deliver)

예: **“빨간색 블록을 작업대 1로 옮겨줘.”**

```mermaid
flowchart TD
    A["자연어 요청"] --> B["VLM 대상 확인 및 계획 생성"]
    B --> C{"RB1 계획·장비 준비·승인"}
    C -->|"거부"| X["실행하지 않음"]
    C -->|"승인"| D["FEED · Dobot 상차"]
    D --> E{"모션과 물리 상차 확인"}
    E -->|"미확인"| F["VERIFY_FEED · 작업자 확인"]
    F -->|"확인"| G["TO_END · 컨베이어 이송"]
    E -->|"완료 확인"| G
    G --> H["DOCK · HOME 정렬 / 장비 준비"]
    H --> I["PICK · SO-101 집기"]
    I --> J["DELIVER · 지정 작업대 이동"]
    J --> K["PLACE · 내려놓기 및 팔 접기"]
    K --> L["COMPLETE · 결과 보고"]
```

RB1은 정해진 공정 순서 및 준비 상태를 확인하며, 허용된 계획만 실행한다. 모션 완료만 확인된 경우 `VERIFY_FEED`에서 작업자가 실제 상차를 확인한다. `WAIT_FEED_READY`와 `WAIT_RB2_READY` 등의 상태에서 다음 장비의 최신 상태를 기다린다. SSAFY 종료 버전의 배송 FSM은 PLACE에서 종료하며 **배송 완료 직후 자동 HOME 복귀를 수행하지 않는다**.

### 4.2 회수 (Retrieve)

예: **“작업대 1에서 파란색 블록을 공장으로 가져와.”**

```mermaid
flowchart LR
    A["P1/P2 회수 요청"] --> B["계획·승인"]
    B --> C["DOCK · 작업대 접근"]
    C --> D["PICK · 현장 확인 및 집기"]
    D --> E["DELIVER · HOME 이동"]
    E --> F["PLACE · HOME 하역"]
    F --> G["RETURN · HOME 상태 확인"]
```

Jetson 공장 카메라에 작업대 물체가 보이지 않으므로 회수의 실제 대상 검증은 RB2로 위임한다. 현재 회수 경로는 HOME에서 하역하는 범위이며 컨베이어 역이송 및 Dobot의 창고 재적재는 포함되지 않는다.

### 4.3 지원 범위 (통합 공정 기준)

| 항목 | 지원 범위 |
|---|---|
| 배송 목적지 | P1 / P2 |
| 회수 | P1 또는 P2 → HOME |
| 물리 공정 색상 | red, blue, green, yellow |
| 정보 조회 | 전체 상태, 총 수량, 색상별 수량 및 존재 여부, 단일 대상 색상 |
| 작업 단위 | 단일 블록 |

Jetson 독립 Agent는 A/B 목적지와 orange/purple까지 파싱·검출할 수 있지만, 최종 RB1의 `mission.validate`는 물리 공정을 P1/P2와 4색으로 제한한다. 시뮬레이션에는 A/B 예시가 남아 있으므로 현장 실행 범위와 혼동하지 않는다.

## 5. 주요 구현 모듈

### 5.1 Jetson · VLM / AI Agent

Qwen3-VL-2B-Instruct 모델을 CUDA 기반 llama-server에서 상주 실행한다. 자연어 명령의 의도·색상·위치를 구조화하고, 필요 시 최신 RGB 프레임을 VLM에 전달해 대상 존재 및 일치 여부를 확인한다. 결과는 규칙 기반 Planner와 Dispatcher에서 검증한다.

- Intent: query, pick, deliver, retrieve, move, return_home, unknown
- 배송 및 조회는 카메라의 최신 스냅샷 사용; 회수는 실제 존재 확인을 RB2에 위임
- 작업 계획 반환과 실제 로봇 실행을 분리
- 동일 task ID 중복 방지, 타입·색상·설정 검증, 오류 반환

관련 문서: [VLM / Agent 상세 README](Jetson/vlm_ws/README.md)

### 5.2 Jetson · RealSense / Dobot

D435i의 RGB 영상(640×480, 캡처 목표 15 FPS, JPEG 갱신 목표 5 FPS)에서 HSV와 Contour를 이용해 블록 중심 픽셀을 얻는다. Homography로 로봇 XY를 계산하고, 실측 높이 및 회전값을 이용해 Pick & Place 계획을 구성한다.

- 색상 마스크, 노이즈 제거, 면적·종횡비·직사각형성·solidity 기반 필터
- Homography 보정 영역 검사 및 단위 검증
- 자동 모드 mixed(MOVJ+MOVL), 기본 모드 MOVL
- 실행 직전 재검출, USB 잠금, Pose·알람·흡착 명령 상태 확인
- `motion_completed`와 물리적 상차 확인을 구분

관련 문서: [RealSense](Jetson/realsense/README.md) · [Dobot](Jetson/dobot_ws/README.md)

### 5.3 RB1 · 중앙 관제 및 컨베이어

| 주요 파일 | 역할 |
|---|---|
| `mission.py`, `fsm.py` | 계획 승인, 공정 FSM, 상태 전이, 완료 및 오류 처리 |
| `rb1_runtime.py`, `factory.py` | 통합 런타임과 장비 작업자 관리 |
| `server.py`, `client.py`, `field.py` | 장비 세션, 상태 보고, 작업·단계 ID 관리 |
| `jetson_link.py`, `agent_client.py` | Jetson RPC와 사용자 입력 |
| `belt_worker.py`, `stepper_belt.py`, `belt.json` | 스테퍼 이송, 동작 시간 및 정지 결과 관리 |

컨베이어는 RB1의 GPIO 스테퍼 제어를 활용하며 종료 버전 설정의 이송 기준은 11초이다. `timed_transfer_complete` 및 `belt_stopped`는 시간과 벨트 정지를 의미하며, 실제 블록 도착 자체를 보증하지 않는다. SO-101의 손목 카메라가 집기 전 물체를 확인한다. 초기 영상 분류 및 서보 분기 코드는 남아 있지만 현재 배송 FSM에서 호출하지 않는다.

관련 문서: [RB1](Factory_OH/field/RB1/status_hub/README_RB1.md) · [Jetson 연결](Factory_OH/field/RB1/status_hub/JETSON_LINK.md)

### 5.4 RB2 · TurtleBot3 주행

초기 SLAM/Nav2 실험에서는 지도, AMCL, 비용 지도, 주행 파라미터를 검토하였다. SSAFY 종료 버전의 `factory.py nav`는 `odom_nav.Navigation`을 사용한다.

- HOME 기준 자세를 원점으로 기록하고 상대 오도메트리로 정차 위치 및 경로 관리
- Teach & Repeat 및 경로 확인, 위치·방향·정지 상태 검사
- SO-101 동작 중 차체 정렬 및 정지 interlock
- HOME과 STATION_1은 기록된 위치, STATION_2는 대칭 추정 후보
- 종료 버전의 `stations_odom.json`의 네 경로는 모두 `verified: false`이므로 현장 경로 검증이 필요하다.

관련 문서: [오도메트리 주행](Factory_OH/field/RB2/status_hub/README_ODOM.md) · [RB2 기존 배포 문서](Factory_OH/field/RB2/status_hub/README_RB2.md)

### 5.5 RB2 · SO-101 역기구학 제어

최종 실물 팔 제어 경로는 `factory.py arm → mission_devices.arm → ik_adapter → ik_runtime`이다. 학습 정책 추론 대신 URDF 기반 FK/IK와 손목 카메라 색상 검출을 이용한다.

- `vision/camera.py`: HSV 기반 블록 중심 및 방향 추정
- `robot/wristcam.py`: 아핀 보정 기반 좌표 변환
- `robot/kinematics.py`: FK/IK로 수직 접근 관절 자세 산출
- `robot/pickflow.py`, `robot/tasks.py`: 집기 경로 및 놓기·접기 제어
- 차체 interlock 및 장비 잠금, 그리퍼 상태에 따른 파지 간접 확인
- 작업면별 보정 파일(`mount.json`, `belt_mount.json`) 적용

물체의 실제 파지·하역이 별도 착지 센서로 검증되는 구조는 아니다. 벨트 작업면 보정은 추정값을 포함하므로 현장 확인이 필요하다.

관련 문서: [IK 통합](Factory_OH/field/RB2/status_hub/IK_INTEGRATION.md)

### 5.6 시뮬레이션 / 디지털 트윈 / 연구

| 구성 | 목적 |
|---|---|
| `simulation/status_hub` | 가상 장비와 TCP 통신, 공정 FSM, 관제 UI, 주행·장애물 시각화 |
| `simulation/digital_twin` | TurtleBot3와 SO-101의 단순화 CAD 형상 및 RoboDK 이동 경로 재생 |
| `research/training` | SO-101 Diffusion Policy 기반 Pick / Place 학습 노트북 |
| `reference/central_server` | 초기 별도 중앙 서버 참조 코드 |
| `field/laptop/navigation` | Nav2, SLAM, 위치 기록 및 주행 검증 실험 |

Diffusion Policy 연구는 전방/손목 카메라와 관절 상태를 사용하고, Pick/Place 각각 80,000 학습 step을 목표로 한 코드가 포함된다. 연구 입력 데이터와 학습 완료 가중치는 미포함이며, 최종 현장 팔 제어는 IK 방식이다. 디지털 트윈은 형상 및 AGV 재생 기반으로, 전체 실물 공정을 동일하게 재현한다고 주장하지 않는다.

관련 문서: [시뮬레이션](Factory_OH/simulation/README.md) · [디지털 트윈](Factory_OH/simulation/digital_twin/README.md) · [학습 연구](Factory_OH/research/training/DIFFUSION_README.md)

![TurtleBot3와 SO-101 결합 모델](Factory_OH/simulation/digital_twin/Mobile/Preview.png)

## 6. 저장소 구조

```text
Factory-OH/
├── README.md                         # 전체 프로젝트 통합 문서
├── Factory_OH/
│   ├── README.md                     # 기존 팀 코드 / 인수인계 문서
│   ├── CODE.html                     # 소스 탐색 자료
│   ├── field/
│   │   ├── RB1/status_hub/            # 중앙 관제 · 벨트
│   │   ├── RB2/status_hub/            # 모바일 로봇 · SO-101
│   │   ├── Jetson/                    # 기존 VLM 및 드라이버 배포 키트
│   │   └── laptop/                    # 입력 및 주행 실험
│   ├── simulation/
│   │   ├── status_hub/                # 모의 공정 및 관제
│   │   └── digital_twin/              # 3D 형상 · RoboDK
│   ├── research/training/             # 학습 실험
│   ├── reference/central_server/      # 초기 서버
│   ├── examples/                     # 배송 / 회수 계획 JSON
│   ├── docs/                         # 통신 규약 초안 및 검증 기록
│   ├── verify.py
│   └── requirements-check.txt
└── Jetson/
    ├── README.md
    ├── vlm_ws/                       # 최종 Agent 및 TCP 서버
    ├── realsense/                    # RGB 캡처 · 블록 검출 · 보정
    └── dobot_ws/                     # USB 제어 및 서비스
```

**Jetson 실제 배포 소스는 최상위 `Jetson/` 디렉터리를 우선한다.** `Factory_OH/field/Jetson/`은 기존 번들 및 드라이버 키트로, 최종 9200 서버와 서비스 파일을 대체하지 않는다. 현장 문서 일부에는 이전 Nav2·학습 정책·장비 위치와 규약이 남아 있으므로 현재 진입점과 설정을 우선한다.

## 7. 통신 및 공정 동기화

| 구간 | 방식 | 현장 설정 |
|---|---|---|
| Jetson 내부 VLM | HTTP JSON | `127.0.0.1:8080` |
| RB1 ↔ Jetson | TCP UTF-8 JSON-line, 요청/응답 | `192.168.55.1:9200` |
| RB1 ↔ RB2 등 장비 세션 | TCP 장비 상태 및 작업 메시지 | `<RB1_IP>:9000` |
| Jetson ↔ Dobot | USB Serial | `/dev/ttyACM*` |
| RB1 ↔ Conveyor | GPIO | 스테퍼 제어 |
| RB2 내부 모듈 | ROS 2 | 로컬 센서·오도메트리·속도 명령 |

상기 주소 및 포트는 개발 환경 기준이다. Jetson–RB1 연결은 USB 가젯 네트워크를 사용하며, RB1의 교육장 네트워크 주소는 환경에 따라 달라지므로 명시하지 않는다. 배포 시 RB1 IP, USB 직렬 장치 및 카메라 번호를 확인 후 설정한다.

### RB1–Jetson 주요 메시지

| 메시지 | 역할 |
|---|---|
| plan_request | task_id와 한국어 command |
| plan_response | 동일 task_id와 ready/rejected, intent, steps |
| dobot_request | 승인된 배송 task_id와 color |
| dobot_result | 실행 상태, 원인 및 선택적인 좌표·물리 검증 정보 |
| dobot_confirm | Jetson 서버에 구현된 별도 물리 확인 및 대기 해제 메시지 |

RB1의 `verify_feed`는 자체 FSM 확인 명령으로 Jetson의 `dobot_confirm`과 동일하지 않다. 현장 통합 시 두 확인 경로를 연결하고 동일한 완료 의미를 공유해야 한다.

예시 계획: [배송 JSON](Factory_OH/examples/deliver.json) · [회수 JSON](Factory_OH/examples/retrieve.json)

## 8. 실행 및 재현 방법

SSAFY 종료 버전은 소스, 구조, 설정, 검증 기록 중심의 보관본이다. 모델 가중치·llama.cpp 빌드·학습 데이터·가상환경·장비 비밀키는 포함되지 않는다. 실제 환경을 구성하기 전에 소스 및 설정을 확인한다.

### 8.1 하드웨어 없이 소프트웨어 검증

Linux Python 3.10 환경에서:

```bash
cd Factory_OH
python3 -m venv .venv-check
.venv-check/bin/python -m pip install -r requirements-check.txt
.venv-check/bin/python -B verify.py
```

임시 설정과 로컬 Mock 장비를 사용하는 검증 스크립트이다. 실제 모터, GPIO, 카메라, VLM 서버, RoboDK 구동을 검증하는 것은 아니다.

### 8.2 PC 모의 공정

```bash
# Factory_OH 내부에서, 위 검증용 환경 사용
source .venv-check/bin/activate
cd simulation/status_hub
python demo_fsm.py
python dashboard.py
```

RoboDK 재생은 별도 설치·환경 설정이 필요하다. 학습 연구는 별도 데이터와 가중치를 준비해야 하며 실물 제어와 동시에 실행하지 않는다.

### 8.3 현장 배포 순서

| 순서 | 장비 | 구성 및 확인 |
|---|---|---|
| 1 | 모든 장비 | Python/ROS 환경, 연결·설정, 장치 포트, 보정값, 물리 안전 확인 |
| 2 | Jetson | RGB 캡처, llama-server, Agent TCP 서버(9200) |
| 3 | RB1 | 중앙 서버 및 Jetson 통신 작업자, 공정 상태 확인 |
| 4 | RB2 | ROS 베이스, HOME anchor 및 실제 경로 검증, nav/arm 작업자 준비 |
| 5 | RB1 | 계획 preview, 장비 준비 상태, 현장 승인 후 요청 |

Jetson의 세 실행 모듈은 `~/ssafy_ws/{vlm_ws,realsense,dobot_ws}`를 전제로 하는 경로가 있으므로 기존 장비 경로를 확인한다. 상세 실행 방법은 [Jetson README](Jetson/README.md)를 참고한다.

RB1의 `factory.py integrated`, RB2의 `factory.py nav` 및 `arm`은 실제 구동 역할이다. 승인·실측·현장 확인을 완료하지 않았다면 무구동 검증 및 preview까지만 수행한다. 종료 버전의 `mission_site.json` 통신 키는 비어 있으므로 실제 장비에 동일한 비공개 키를 설정해야 한다. 제어 역할을 중복 실행하거나 기존 운용 설정을 무단으로 덮어쓰지 않는다.

## 9. 검증 기록

### 소프트웨어 검증 (프로젝트 기간 중 기존 기록)

| 항목 | 결과 |
|---|---|
| RB1 단위 테스트 | 18건 통과 |
| RB2 단위 테스트 | 19건 통과 |
| 모의 관제 / 주행 / FSM | 32건 통과 |
| Jetson 기존 Agent 오프라인 시험 | 4개 검사 스크립트 통과 |
| TCP 완료 전이 | FEED → TO_END → DOCK 모의 확인 |
| 배송 및 회수 JSON | 두 예시 모두 RB1 계획 검증 통과 |
| SO-101 IK ↔ FK 수치 계산 | 9개 목표점, 0.1 mm 허용 오차 기준 통과 |

출처: [기존 검증 로그](Factory_OH/docs/verification.txt). 69건 단위 테스트 통과는 기존 기록이며, IK 수치 허용 오차는 실제 장비 위치 정확도가 아니다.

### Jetson 개발 기록 및 소스코드 기반 추가 검증

| 항목 | 결과 |
|---|---|
| VLM 요청 처리시간 | 현장 단일 기록: Intent 1.525 s, Vision 1.497 s, Planning 약 0 s, Total 3.023 s |
| 카메라-로봇 보정 | 검증점 3개, RMSE 5.742 mm 및 최대 5.814 mm (저장 행렬·CSV 재계산 일치) |
| 소스 정적 확인 | Jetson Python 21개, Factory_OH Python 168개 구문 검사 통과; Factory_OH JSON 36개 파싱 통과 |
| RB1 추가 검증 | Jetson 링크/Stepper 테스트 12건 통과 |
| RB2 추가 검증 | 오도메트리 테스트 5건 통과 |
| JSON 추가 검증 | 배송·회수 예시 모두 mission.validate 통과 |
| Jetson Mock 추가 검증 | 계획, 결과, task ID 중복 반환 및 색상 불일치 거부 확인 |

추가 검증 환경에는 OpenCV가 없어 test_transport_time의 import가 차단됐으며 전체 검증 스위트와 카메라, 실제 모델, 로봇 하드웨어 시험은 재실시하지 않았다. 처리 시간은 전체 공정 시간이나 반복 평균이 아니다.

## 10. 현재 한계 및 재현 시 확인 사항

- **물리 완료와 논리 완료:** Dobot 모션 및 흡착 명령 상태 확인은 실제 상차 성공의 자동 검증과 다르다. 컨베이어의 시간 기반 이송과 SO-101의 그리퍼 개방률 기반 판정도 독립적인 실물 검증이 필요하다.
- **보정:** RealSense에 저장된 보정 리포트는 candidate_only이며, 자동 제어 설정의 승인 플래그와 별개로 재실측이 필요하다. RB2의 STATION_2 및 경로는 미검증 상태로 보존되어 있다.
- **최종 스냅샷 간 호환성:** RB1의 현장 사용자 확인(`verify_feed`)은 자체 FSM만 진행하는 반면 Jetson 자동 제어의 `pending_task`는 `dobot_confirm`으로 해제된다. 종료 버전의 RB1 브리지에는 해당 확인을 Jetson에 전달하는 경로가 확인되지 않는다. 연속 자동 배송 전 이 인터페이스를 통합 검증할 필요가 있다. 수동 완료 메시지의 좌표 필드와 실패 메시지의 추가 필드 허용 범위도 서로 일치하도록 확인해야 한다.
- **시야 및 인식:** 유사 색상, 조명, 반사, 가림으로 오검출 가능성이 있고 복수 동일 색상 후보의 자동 선택은 제한된다.
- **운영:** 현장에서는 ROS/네트워크 지연과 offline, 알람 및 흡착 실패 문제가 발생한 기록이 있다. 종료 버전은 노트북과 Jetson 보관본의 합본이며 RB1/RB2 실제 장치에서 최종 실행된 파일과 바이트 단위 동일성은 확인하지 못했다.
- **안전 및 성능:** 범위 검사, interlock 및 상태 감시를 도입했으나 전체 충돌 회피·물리 안전 인증 및 반복 E2E 성공률은 별도 시험이 필요하다.

## 11. 프로젝트 성과 및 후속 개선

본 프로젝트는 경량 멀티모달 모델을 엣지 장치에 배포하고, AI 작업계획·고전 비전·산업용 로봇 제어·모바일 로봇 및 공정 관제를 통합하는 구조를 구현하였다. 시뮬레이션에서 공정 흐름과 통신을 검토하고 현장 배포를 위한 장비별 런타임 및 검증 모듈을 분리했다.

후속 개선 방향은 다음과 같다.

1. 조명 및 위치 변화에 강한 검출, 보정점 확대와 집기 오차 평가
2. 실제 상차 및 파지·하역 성공을 확인할 수 있는 센서/비전 피드백
3. 주행 위치·경로 실측과 반복 배송 및 회수 성공률 측정
4. 완료 신호 계약 보완, 장비 상태 영속화 및 복구 시나리오 정립
5. 모듈별 환경 버전 고정, 경로 외부화, 통합 테스트와 재현 자동화

## 12. License & Third-Party Assets

본 프로젝트는 SSAFY 교육 과정에서 수행한 팀 프로젝트이다.

외부 라이브러리, SDK, AI 모델, CAD 및 디지털 트윈 자료는 각 권리자의 라이선스 및 이용 조건을 따른다.

교육 과정에서 제공된 소프트웨어를 활용하여 제작하거나 수집한 CAD 자료는 별도의 재배포 조건이 적용될 수 있으며, 공개 권한이 확인된 자료에 한하여 배포한다.

---
