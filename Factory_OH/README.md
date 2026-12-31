# Factory OH | 생산 지원 모빌리티 로봇 시스템

2026-12-24 노트북 보관본 기준. 코드 검토와 인수인계를 위한 자료다. 처음에는 CODE.html을 브라우저로 열어 파일명 또는 함수명을 검색한다. 실제 장비를 연결하지 않아도 전체 소스와 검증 결과를 읽을 수 있다.

## 먼저 볼 코드

| 기능 | 시작 파일 | 확인할 내용 |
|---|---|---|
| 중앙 서버와 승인 | field/RB1/status_hub/mission.py | validate가 작업 번호, 승인 조건과 동작 순서를 검사한다. Mission이 단계를 정하고 Hub가 장비 준비 상태와 완료 신호를 확인한다. |
| 통신과 실행 | field/RB1/status_hub/rb1_runtime.py | factory.py의 integrated 역할이 통합 서버, Jetson 연결, 두봇과 벨트 작업자를 관리한다. server.py와 client.py가 TCP 메시지를 처리한다. |
| 자연어와 VLM | field/Jetson/vlm/agent/agent_main.py | RobotAgent.process가 intent_parser.py, planner.py와 함께 색상, 목적지, 동작을 정한다. vlm_client.py가 로컬 모델을 호출한다. |
| 두봇 | field/RB1/status_hub/jetson_link.py | Feeder가 두봇 요청과 응답의 작업 번호를 대조한다. 별도 배포 키트의 field/Jetson/driver_kit/status_hub/dobot_driver.py에서 USB 통신과 집기·이송·놓기 순서를 볼 수 있다. |
| 컨베이어 | field/RB1/status_hub/belt_worker.py | Driver가 시간과 정지 상태를 확인한다. stepper_belt.py가 GPIO를 제어하며 belt.json에 속도와 이송 시간이 있다. |
| 터틀봇 | field/RB2/status_hub/odom_nav.py | Navigation이 HOME 상대 좌표로 이동한다. teach_repeat.py는 위치를 기록하고 stations_odom.json은 경로 검증 상태를 저장한다. |
| SO-ARM101 | field/RB2/status_hub/ik_adapter.py | 차체가 정지하고 정렬됐는지 확인한다. ik_runtime/worker.py가 중복 작업을 관리하고 robot/tasks.py의 ArmTasks.pick과 place가 팔을 제어한다. |
| 관제 | simulation/status_hub/dashboard.py | dashboard.html은 모의 관제 화면이다. field_panel.py와 field_panel.html은 별도 현장 전송 도구다. 실물 RB1의 기본 입력은 agent_client.py다. |
| RoboDK | simulation/digital_twin/replay.py | Mobile/Delivery.rdk의 AGV를 모의 이동한다. station.py는 스테이션 생성용이며 기존 파일을 덮어쓸 수 있다. 지도는 simulation/status_hub/maps/simulation.json이다. |

## 실제 공정에서 신호가 이동하는 순서

RB1 서버는 192.168.110.143의 TCP 9000을 사용한다. RB2 주소는 192.168.110.172다. RB1의 jetson_link.py는 USB 네트워크로 Jetson의 192.168.55.1 포트 9200에 접속한다. Jetson의 llama.cpp는 Qwen3-VL-2B-Instruct Q4_K_M과 비전 프로젝터를 127.0.0.1 포트 8080에서 제공한다. 8080과 9200은 서로 다른 서비스다.

1. 작업자가 문장을 입력한다. Jetson이 plan_request에 대해 같은 task_id의 plan_response를 돌려준다. RB1은 승인 가능한 계획과 장비 상태를 확인한다.
2. **배송**은 두봇 투입(FEED), 정방향 이송(TO_END), HOME 정렬(DOCK), 팔 집기(PICK), 목적지 주행(DELIVER), 내려놓기와 팔 접기(PLACE) 순이다. 이 배포본은 배송 직후 차체를 자동 복귀시키지 않는다.
3. **회수**는 지정한 작업대에 접근해 집고 HOME으로 운반한 뒤 내려놓는다. 코드에는 마지막 RETURN 단계가 남아 있다. 역방향 벨트와 두봇 창고 적재는 이 경로에 없다.
4. 두봇이 physical_completion_verified=false를 보내면 VERIFY_FEED에서 안착 확인을 기다린다. 동작 종료만으로 이송을 시작하지 않는다. WAIT_FEED_READY와 WAIT_RB2_READY에서는 새 장비 상태를 기다린다. timed_transfer_complete와 belt_stopped는 시간 경과와 벨트 정지를 뜻한다. 블록 도착은 손목 카메라로 확인한다.
5. examples/deliver.json과 examples/retrieve.json은 RB1 검사를 통과한 계획 응답 예시다. 이 버전은 P1과 P2를 허용한다. 과거 예시의 A는 그대로 사용할 수 없다. docs/RB1_Jetson_Protocol.md는 초기 규약이며 구현 차이는 mission.py와 jetson_link.py에서 확인한다.

## 실물 설정을 읽는 법

- 벨트는 pinctrl-rp1, DIR 17, STEP 27, ENABLE 22를 사용한다. 방향 0, 반주기 0.5 ms, 목표 1,000펄스/초, 11초다. RB1의 end_sorter와 end_camera는 이전 코드다. 현재 배송 경로에서 서보 분류를 호출하지 않는다.
- RB2의 ik_runtime/vision/camera.py가 HSV 마스크와 윤곽으로 블록 중심과 방향을 찾는다. robot/wristcam.py와 calibration/wrist_camera.json의 아핀 보정을 사용한다. robot/tasks.py에서 좌표와 방향을 우측 5° 보정한다.
- robot/kinematics.py가 URDF의 관절 구조로 수직 집기 각도를 계산하고 robot/pickflow.py가 접근·하강·상승 경로를 만든다. 작업면 위 80 mm에서 접근하고, 들어 올린 후 그리퍼 개방률 8~18%로 파지를 간접 판정한다. place는 저장한 자세에서 놓은 뒤 접힌 자세를 확인한다.
- 작업대 mount.json은 −70 mm, 배송 시 HOME 벨트용 belt_mount.json은 −45 mm다. 작업면 Z 보정치이며 하강 거리가 아니다. 벨트 값은 추정치다. 장착부와 작업면이 바뀌면 재측정한다.
- HOME과 STATION_1은 기록된 위치다. STATION_2는 대칭 추정값이다. 포함된 stations_odom.json의 네 경로는 모두 미확인 상태다. 노트북의 Nav2와 SLAM 실험은 field/laptop/navigation에 분리했다. 오도메트리 주행과 동시에 실행하지 않는다.
- Nav2의 geometry.json은 실제 반경 0.18 m와 패딩 0.05 m를 기록한다. nav2_merge.yaml은 반경 0.19 m와 패딩 0 m로 다르다. 시험은 두 설정의 현재 값을 확인하며 실제 여유 공간 검증은 별도로 필요하다.

## 재현과 검증

압축을 풀고 Factory_OH 폴더에서 Linux와 Python 3.10 기준으로 실행한다.

```bash
python3 -m venv .venv-check
.venv-check/bin/python -m pip install -r requirements-check.txt
.venv-check/bin/python -B verify.py
```

검증은 임시 설정과 로컬 TCP 모의 장치를 쓴다. 실물 모터, GPIO, 모델 서버와 RoboDK를 실행하지 않는다. docs/verification.txt에 결과를 기록했다. RB1 18건, RB2 19건, 모의 관제·주행 32건을 통과했다. 별도로 Jetson 에이전트 검사 스크립트 4개, TCP 전이, 두 JSON 예시, 9개 목표점의 IK·FK 수치 일관성을 확인했다. 계산 오차 허용치 0.1 mm는 실물 정확도를 뜻하지 않는다.

모의 관제는 simulation/status_hub에서 python3 dashboard.py로 연다. 예시 계획으로 시작할 수 있다. RoboDK 재생은 RoboDK와 Python robodk 패키지를 준비한 뒤 simulation/digital_twin에서 python3 replay.py --show로 실행한다. 스크립트의 Windows 경로와 라이선스 설정은 해당 PC에 맞게 확인한다. 이 파일은 AGV 재생용이다. 발표의 전체 창고 시연을 재현하는 별도 자동화 코드는 확인되지 않았다.

## 배포 전 확인할 사항

공유본의 mission_site.json에서 통신 키를 비웠다. 기존 장비의 설정을 덮어쓰지 않는다. 신규 설치 시 RB1과 RB2에 동일한 64자리 소문자 16진수 키를 비공개로 설정한다. ROS 2 Humble 환경, Feetech SDK, pyserial, OpenCV, NumPy, SciPy, gpiod, 카메라와 모터 장치 경로가 필요하다. requirements-check.txt는 무구동 시험용이다.

설치와 물리적 안전 확인 후의 시작 순서는 Jetson 모델과 9200 서비스, RB1 통합 서버, RB2의 센서와 HOME 기준점, nav 및 arm 작업자, RB1 입력 콘솔이다. 각 장치의 status_hub에서 factory.py의 역할을 확인한다. RB1 콘솔은 python3 agent_client.py --hub-dir "$PWD"로 현재 폴더를 지정할 수 있다. 부팅 등록이나 자동 실행은 추가하지 않았다.

## 수집 범위와 변경 기록

- field/RB1과 field/RB2는 노트북의 Factory_OH_Deploy, field/laptop은 자연어 입력기와 주행 실험 자료에서 가져왔다. 두 라즈베리파이에 SSH로 접속하지 못해 장비의 최종 파일과 동일한지 확인하지 못했다.
- field/Jetson/vlm은 vlm_bundle.zip의 에이전트 소스다. driver_kit은 Jetson 배포 키트로 magician.json이 미보정 상태다. 실물 Jetson의 9200 서버 agent_server.py, dobot_service.py, pick_target.py 원본은 노트북에서 찾지 못했다. 두봇 드라이버 키트는 이 세 파일을 대체하지 않는다.
- simulation은 factory_oh의 status_hub와 digital_twin을 함께 보관한다. 구형 분류와 복귀 시나리오가 포함된다. reference/central_server는 초기 별도 서버다. research/training은 학습 실험용이며 실물 팔은 IK를 사용한다.
- 모델 가중치, 학습 데이터, llama.cpp 빌드, 가상환경, 비밀번호, 캐시와 이전 백업은 제외했다. 원본 하위 문서에는 당시 설치 경로와 누락된 대용량 파일 참조가 남아 있다.
- 노트북 Nav2 실행 스크립트는 상대 경로로 지도를 전달하도록 바꿨다. TCP 시험은 장비 완료 보고 후 대기 단계를 반영했다. 지도 시험은 실측 반경과 Nav2 설정값을 각각 검사한다. 수정 전 테스트는 docs/original_tests에 보관했다. 제어 로직은 변경하지 않았다.
