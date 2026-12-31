# RB1 실행 안내
Jetson은 요청 색상을 확인하고 두봇으로 블록 한 개를 벨트에 공급한다.
RB1은 완료 응답을 확인한 뒤 벨트를 목표 1000펄스/초로 11초간 구동하고 정지한다.
이후 RB2가 접근하고 손목 카메라로 요청 색상 및 물체 위치를 확인한 뒤 집는다.
RB1 카메라 및 서보 분류는 사용하지 않는다. 실행 설정은 belt.json만 사용한다.
기존 end_sorter.py, end_camera.py, end_sorter.json은 이전 구성의 보관 파일이다. 통합 운전에서 실행하지 않는다.
이전 안내는 README_RB1.original.md에 보존했다.

작업 폴더는 ~/factory_oh_field_20261223/status_hub 이다.
각 프로세스는 별도 터미널에서 수동 실행한다.
- python3 factory.py server
- python3 jetson_link.py planner
- python3 jetson_link.py dobot --enable-motion
- python3 factory.py belt --enable-motion
- python3 factory.py console --enable-motion

단독 통신 시험인 ~/test/agent_client.py에서 받은 완료 응답은 공정 서버의 FEED 단계 완료와 별개다.
통합 운전은 factory.py console에서 요청하고 승인한다.
관련 장치 작업자들이 ready 상태여야 계획이 시작된다. 장비·보정이 미완료이면 실행하지 않는다.
부팅 자동 실행은 등록하지 않았다.

무구동 시험
- python3 -B stepper_belt.py
- python3 -B -m unittest -v test_belt_worker test_jetson_link test_stepper_belt
- python3 -B test_completion_tcp.py

서버 단계는 FEED → TO_END → DOCK → PICK → DELIVER → PLACE → COMPLETE → COMPLETE 이다.
TO_END 완료는 timed_transfer_complete, belt_stopped로 보고하며 시간 기반 이송 종료를 뜻한다.
실제 물체 도착 여부는 RB2의 집기 전 비전으로 확인한다. 색상 불일치·물체 미검출·파지 실패 시 후속 배송을 중단한다.


## 자연어 입력부터 벨트까지 한 번에 연결

RB1에서 `python3 factory.py integrated --enable-motion`을 실행한다. 기존 서버가 있으면 IDLE인지 확인하고 종료한 뒤 시작한다. 이 명령은 통합 서버, Jetson 파서 연결, Dobot 작업자, 컨베이어 작업자를 함께 관리한다. 부팅 자동 실행은 추가하지 않는다. 종료 시 Ctrl+C로 작업자와 벨트를 정리한다. 로그는 runtime/ 아래에 쓴다.

별도 터미널에서 `python3 ~/test/agent_client.py`를 실행하면 기본적으로 RB1 통합 콘솔에 접속한다. 자연어 요청 → Jetson 계획 → 최종 승인과 네 장치 준비 확인 → FEED → TO_END(정방향 목표 1000펄스/초, 11초) → DOCK(HOME) → PICK → DELIVER → PLACE → COMPLETE 순서다. 같은 task_id의 실제 completed/reason=null 응답만 FEED 완료로 인정한다. failed/mock/prepared, 잘못된 ID, 중복 완료는 벨트를 시작하지 않는다.

기존 직접 Jetson 통신 시험은 `python3 ~/test/agent_client.py --direct`로만 실행한다. 이 모드는 결과를 출력하며 벨트 연동을 하지 않는다. 동일 계획의 두봇 요청을 두 모드에서 중복 실행하지 않는다.

SOARM·터틀봇 작업자는 RB2에서 별도로 연결해야 한다. 네 장치가 모두 ready여야 최종 승인이 허용된다. 장치 준비 조건과 기존 소암 IK 설정은 유지한다.

배송은 작업대에서 내려놓기와 팔 접기를 확인한 뒤 종료한다. 다음 임무는 HOME 준비 상태가 필요하다. 회수는 작업대에서 HOME까지 이동하므로 양방향 경로를 확인한다.
