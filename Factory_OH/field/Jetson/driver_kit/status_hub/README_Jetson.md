# Jetson 현장 실행 매뉴얼 | 자연어 계획 · RealSense · Dobot

**이 장비에는 Factory_OH_Jetson.zip 하나만 설치한다.** 다른 장비 ZIP을 같은 폴더에 합치지 않는다. 이번 배포본 세 개에 공통 인증 키와 장비별 초기 설정이 이미 들어 있다. 별도 초기화나 키 생성은 필요 없다. ZIP과 mission_site.json은 비공개로 보관하고 다른 배포본과 섞지 않는다. 평문 TCP이므로 격리된 로봇망에서만 사용한다.

> 현장 Codex는 현재 호스트를 확인하고 기존 프로세스, 모델, 보정과 로그를 보존한다. 아래에서 Jetson에 해당하는 명령만 실행한다. 먼저 무구동 확인을 진행하고 미확인 설정과 차단 원인을 기록한다. 실제 구동은 작업자가 안전 조건과 단독 시험을 확인하고 승인한 후 진행한다. 계획의 y 승인은 운영자가 직접 입력한다. 연결 장애나 시간 초과 시 물리 상태 확인 전 재실행하지 않는다.

**전체 순서**  RB1 서버 → Jetson 모델 서버와 planner → RB1 preview → 세 장비 보정·점검 → 승인 후 RB1 belt → Jetson dobot → RB2 nav와 arm → RB1 status와 console.

## 1. 시작 전 확인

- [ ] **장비와 배선**  RB1에는 컨베이어 GPIO·서보·끝단 카메라, Jetson에는 RealSense·Dobot USB, RB2에는 LDS·베이스·SO-101·전방 및 손목 카메라가 연결돼 있다. 실제 배선이 다르면 먼저 기록하고 담당 프로세스 위치를 조정한다. 특히 RB1에서 끝단 영상을 읽을 수 없으면 현재 `belt`를 실행할 수 없다.
- [ ] **네트워크**  RB1 `192.168.110.143:9000/TCP`. RB2 `turtlebot2@192.168.110.172`. Jetson과 RB2가 RB1에 접속한다. Jetson 고정 IP는 필요 없다. USB가 직렬 연결만 제공하면 별도의 IP 네트워크가 필요하다. SSH로 복사할 경우 장비 계정과 주소를 확인한다.
- [ ] **별도 준비물**  Jetson의 실제 `vlm_ws`, VLM 서버 및 모델, RB2의 Pick/Place 학습 폴더 2개와 LeRobot 보정, 사용 중인 Nav2 전체 파라미터, 장비별 실측 설정, RB1 기준 사진을 찾는다. 모델과 실제 보정값은 배포 ZIP에 없다.
- [ ] **버전**  이 문서의 흐름은 `factory.py` 전용이다. 기존 `main.py`, `rb2_client.py`, `field.py server`, `mission_demo.py`를 동시에 실행하지 않는다. 기존 9000번 서버가 있으면 담당자와 전환 시점을 정한다. 8000번 HTTP는 이 통합본에 필요 없다.
- [ ] **안전**  책상 경계에 물리적 추락 방지 가드, 독립적으로 작동하는 비상정지, 주변 감시자와 빈 작업 구역을 확보한다. LiDAR와 가상 벽만으로 추락을 막을 수 없다. 전원 인가·토크 활성화·베이스 기동도 현장 장비 절차를 따른다.

### 모든 장비에서 우선 실행

명령은 Linux Bash 기준이다. 세 장비에 각각 로그인하여 결과를 비교한다. 계정은 RB2만 확정돼 있다.

```bash
hostname
whoami
hostname -I
ip -br addr
python3 --version
df -h "$HOME"
ls -l /dev/serial/by-id/ /dev/v4l/by-id/ 2>/dev/null
ps -eo pid,comm,args | grep -E '[f]actory.py|[r]b2_client|[f]ield.py|[m]ain.py|[n]av2|[l]lama-server|[p]ublish.py'
```

Python 3.10 이상을 사용한다. 장비별 기존 가상환경을 먼저 확인한다. 아래 명령의 `python3`는 각 역할의 의존성이 설치된 인터프리터다. 카메라와 직렬 포트는 한 프로세스만 점유하도록 한다. 기존 서비스는 임의로 종료하지 않는다.


## 2. 설치와 파일 확인

Linux Bash 기준으로 ZIP을 이 장비의 ~/Downloads 폴더에 복사하고 아래를 실행한다. 이미 설치했다면 압축 해제는 건너뛴다. 기존 경로가 있으면 새 경로로 분리하여 모든 명령의 경로를 함께 바꾼다.

```bash
(
  set -eu
  umask 077
  cd "$HOME"
  ZIP="$HOME/Downloads/Factory_OH_Jetson.zip"
  python3 -m zipfile -t "$ZIP"
  mkdir factory_oh_field_v1
  python3 -m zipfile -e "$ZIP" factory_oh_field_v1
  cd factory_oh_field_v1/status_hub
  chmod 600 mission_site.json
  sha256sum -c SHA256SUMS
  python3 factory.py --help
)
```

위 파일 검사에서는 처음 설치했을 때 모두 OK가 나와야 한다. 이후 현장 설정을 편집하면 해당 파일의 체크섬이 바뀐다. 이 장비의 설정은 magician.json이다. mission_site.json의 role은 기존 통합 코드의 고정값 pi를 유지한다. 이 ZIP에서 지원하는 실행 명령은 status planner dobot이다.

**이후 모든 새 터미널에서** 해당 역할의 가상환경 또는 ROS 환경을 적용하고 첫 줄의 작업 폴더로 이동한다. 아래 출력의 주소·포트·프로필·키 지문이 모두 같아야 한다.

```bash
cd "$HOME/factory_oh_field_v1/status_hub"
python3 - <<'PY'
import hashlib,json,sys
from pathlib import Path
c=json.loads(Path("mission_site.json").read_text(encoding="utf-8-sig"))
print(sys.executable,c["pi"],c["port"],c["profile"],hashlib.sha256(c["key"].encode()).hexdigest()[:12])
PY
sha256sum mission.py field.py
```

## 3. RB1 서버 연결 확인

RB1 담당자가 서버를 시작한 후 이 장비에서 확인한다.

**RB1 터미널 R2, Jetson, RB2에서 각각** 아래를 실행한다. 접속 실패 시 `ip route get 192.168.110.143`, 서버 바인딩, 방화벽 및 키 지문 순으로 확인한다.

```bash
cd "$HOME/factory_oh_field_v1/status_hub"
python3 factory.py status
```

`fsm.phase`가 `IDLE`이고 장비 표가 보이면 통신 성공이다. 드라이버를 아직 시작하지 않은 단계에서는 `offline`이 정상이다.


## 4. 자연어 계획 확인

### J1 — 팀 VLM 서버

팀이 쓰던 Jetson 환경을 우선 사용한다. 아래 경로는 저장소 기준 예시다. 실제 경로가 다르면 Jetson의 `mission_site.json`에서 `vlm_ws`만 수정한다. 기존 모델 서버가 이미 정상이라면 중복 실행하지 않는다.

```bash
cd "$HOME/ssafy_ws/vlm_ws"
if [ -f "$HOME/venvs/jetson_ai/bin/activate" ]; then source "$HOME/venvs/jetson_ai/bin/activate"; fi
ls -l agent/agent_main.py agent_main.py run_server.sh 2>/dev/null
python3 -c 'import cv2, numpy, pyrealsense2, serial; print("Jetson imports OK")'
```

팀의 실행 스크립트가 `run_server.sh`이고 미기동일 때만 해당 폴더에서 `bash run_server.sh`를 실행한다. 실제 팀 서비스가 다른 경우 시작 방법과 API를 먼저 확인한다.

### J2 — 계획 요청 수신

```bash
cd "$HOME/factory_oh_field_v1/status_hub"
if [ -f "$HOME/venvs/jetson_ai/bin/activate" ]; then source "$HOME/venvs/jetson_ai/bin/activate"; fi
python3 -u factory.py planner
```

이 프로세스는 RB1에서 요청을 가져오며 별도의 Jetson 수신 포트를 열지 않는다. `mission_devices.parse`는 RealSense 컬러 프레임을 640×480, 30 fps로 취득한 뒤 `RobotAgent(이미지경로).process(명령)`을 호출한다. 회수도 파싱 시 프레임이 필요하다. 팀 코드가 `agent_service` 전용이거나 반환 형식이 다르면 실제 응답을 기록하고 어댑터를 대조한다. 응답을 임의로 성공 처리하지 않는다.

RB1 담당자가 preview에서 배송·회수 문장을 입력한다. J2 로그와 RB1의 응답을 대조한다.


| 입력 | 기대 결과 |
|---|---|
| 빨간색 블록을 작업대 2로 옮겨줘 | `deliver`, `red`, `STATION_0 → STATION_2` |
| 작업대 1에서 파란색 블록을 가져와 | `retrieve`, `blue`, `STATION_1 → HOME` |

- 파서가 `ready`와 `requires_approval=true`를 반환해야 한다. 배송은 `pick_object → navigate → place_object`, 회수는 `navigate → pick_object → navigate → place_object` 순서다. 회수의 `verification`은 `deferred_to_rb2`다.
- 단일 블록, `P1/P2`, `red/blue/green/yellow`만 실행 가능하다. A/B, orange/purple, 여러 개 및 별도 `collect` 응답은 현재 형식과 호환되지 않는다.
- `status`의 `jetson` 행은 RB1 끝단 분류기다. **실제 Jetson 파서 연결은 두 preview 결과로 확인**한다. 계획 대기는 최대 300초, 응답 후 승인 유효시간은 90초다.


## 5. 장비별 설정과 무구동 사전 점검

먼저 각 장비에서 해당 명령을 한 번 실행해 `CHECK` 항목을 수집한다. 설정 보완 후 같은 명령을 반복한다. `OK`는 설정과 모듈에 대한 부분 검사이며 물리 동작을 보증하지 않는다. 설정을 변경했다면 해당 파일을 읽는 프로세스를 안전하게 재기동한다.


### 5.2 Jetson / J3 — Dobot

J2와 같은 환경을 사용한다. `magician.json`을 수정하기 전에 기존 실측 설정과 도구 종류를 확인한다.

```bash
cd "$HOME/factory_oh_field_v1/status_hub"
if [ -f "$HOME/venvs/jetson_ai/bin/activate" ]; then source "$HOME/venvs/jetson_ai/bin/activate"; fi
python3 dobot_driver.py
python3 mission_check.py jetson
```

- 인수 없는 `dobot_driver.py`는 직렬 포트를 나열한다. 해당 포트가 Dobot인지 확인한다. `port`, `tool`(`suction` 또는 `gripper`), `ratio`(정수 1~20), `low/high`, `park`, `above_pick/pick`, `above_drop/drop`은 기존 실측 X·Y·Z·R과 단위를 대조한다. 위쪽 접근점과 작업점은 X·Y가 같고 접근점 Z가 높아야 한다.
- `pick_roi`는 RealSense 컬러 영상의 `[왼쪽, 위, 폭, 높이]` 픽셀이다. 이 배포본은 **고정 픽업 위치**를 사용한다. 물체 한 개가 요청 색상이고 중심이 ROI 중앙에서 가로·세로 각각 15% 이내여야 한다. 임의 위치 블록을 찾아 Dobot 좌표를 재계산하는 기능은 없다.
- 현재 위치가 검증된 대기 자세인지 확인한다. 실측과 범위 검증을 끝낸 경우에만 `measured`를 `true`로 기록한다. 포트 접근 실패는 기존 소유 프로세스 및 사용자 권한부터 확인한다.

```bash
python3 dobot_driver.py --validate
python3 mission_check.py jetson
```

**통과 조건**  `Configuration OK`, 점검 항목 `OK`, J2의 배송과 회수 응답 모두 확인. `--validate`는 실제 팔 위치나 충돌 여부를 확인하지 않는다.


## 6. 구동 전 최종 확인

세 장비에서 3절 `status`를 재확인하고 R2에서 `preview` 두 개를 마친다. 이 시점까지 자연어 입력으로 장비가 구동되면 안 된다.

- [ ] R1 서버 하나, J1 모델 서버 하나, J2 planner 하나가 정상이며 다른 제어 프로그램과 포트·카메라 충돌이 없다.
- [ ] RB1 빈 벨트와 패들 원위치, Jetson Dobot 대기 자세, RB2 HOME과 SO-101 초기 자세가 확인됐다.
- [ ] 실제 지도와 네 정차점, 하역 공간, 적재 상태 회전 여유, 가드, 비상정지, 운영자 위치를 확인했다.
- [ ] 실측값과 각 장치 단독 시험을 확인했다. 안전 확인을 마친 담당자가 실기 전환을 승인했다.

하나라도 미확인이라면 여기서 미확인 항목을 기록한다. `ready`를 흉내 내거나 `measured`만 변경해 넘기지 않는다.


## 7. Jetson 실기 실행

각 명령은 별도 터미널에서 이 장비의 Python 환경과 작업 폴더를 적용한 뒤 실행한다. 기존 프로세스는 중복 실행하지 않는다. 아래 번호는 전체 장비의 공통 순서다.

### 5단계 · Jetson J3

```bash
cd "$HOME/factory_oh_field_v1/status_hub"
python3 -u factory.py dobot --enable-motion
```

기대 결과 — `dobot` ready

RB1의 status에서 준비 상태가 확인되면 이 터미널을 유지한다. 명령 입력과 최종 승인은 RB1에서만 진행한다. 회수는 Dobot·컨베이어 동작을 생략하며 HOME 하역 후 위치와 방향만 재확인한다.

## 8. 오류 대응과 종료

**이상 동작 시 현장 비상정지 절차를 우선한다.** 콘솔 종료, 네트워크 분리, 타임아웃은 물리적 정지를 보장하지 않는다. 물체를 쥐고 있다면 낙하 위험을 먼저 처리한다.

| 증상 | 우선 확인할 항목 |
|---|---|
| `Address already in use` / 바인딩 실패 | RB1 주소와 9000번 기존 리스너를 대조한다. 이전 서버를 강제 종료하지 않는다. |
| `field_key_or_profile_mismatch` | 2.3절 지문 비교. 기존 키를 보존하고 RB1과 일치시킨다. 역할별 모델 경로를 덮어쓰지 않는다. |
| `preview` 대기 / `agent_error` | J2 로그, 실제 팀 Agent 파일, 모델 서버, RealSense 점유, 두 장비 간 통신을 확인한다. 요청 만료 전에 중복 제출하지 않는다. |
| `invalid_step` / `retrieve_plan_mismatch` | `mission.validate`와 실제 steps, 영문 ID, 1부터 시작하는 번호, source·destination·verification을 비교한다. |
| `measured map poses required` / `map mismatch or scan timeout` | 5.3절 실측, 실제 /map과 PGM 일치, 스캔 갱신, ROS 시간, TF 확인. |
| `turtlebot3`가 준비되지 않음 | `/navigate_to_pose`, HOME 방향, /odom 정지 여부, 유효 레이저 거리, AMCL, 도메인을 확인한다. |
| `plan_or_devices_not_ready` | R4에서 5개 행의 상태와 갱신 시간을 확인한다. 준비 후 새 계획을 검토한다. |
| `color_mismatch` / `empty_grasp` / `hold_lost` | 물체 위치와 개수, 조명, ROI, 카메라 순서, 관절 보정 및 실제 파지 상태를 확인한다. |
| `stale_inference` / `stale_command` | B4 추론 지연, CPU 부하, 카메라와 TCP 지연 확인. 시간 제한을 임의로 늘리지 않는다. |
| `COMPLETE`에서 대기 | 다섯 장치가 다시 ready가 돼야 ack 후 IDLE로 전환된다. 빈 벨트, 팔 초기 자세, HOME 정렬, R2 콘솔 연결을 확인한다. |
| `FAULT` / 연결 끊김 | 작업 단계 제한은 120초다. 실제 정지와 물체 상태를 확인하고 task_id, step_id, reason, 장치 로그를 보존한다. 이 서버는 기존 reset 명령을 허용하지 않는다. |

**정상 종료**  작업이 없고 실제 장치가 정지·안정 상태일 때 R2에서 `q`로 입력을 종료한다. 운영자 절차에 따라 로봇팔과 적재물을 안전하게 지지하고 출력·토크 상태를 확인한다. 이번 세션에서 시작한 드라이버와 planner를 종료하고 R1 서버를 마지막에 종료한다. 기존에 운영 중이던 ROS·모델 서비스는 담당자와 합의 없이 종료하지 않는다.

**FAULT 복구**  현장 담당자가 장비와 잔여 물체를 확인하고 원인을 제거한 후 이번 세션의 프로세스를 정리한다. 3절부터 재개해 preview 및 준비 상태를 확인한다. 이전 명령 자동 재전송이나 강제 HOME 이동을 하지 않는다. 재시작 전 로그를 남긴다.

## 9. 현장 Codex 결과 기록 양식

아래 내용을 날짜별 별도 파일에 남긴다. 키, 비밀번호, 원본 카메라 이미지 등은 넣지 않는다. 확인하지 못한 항목은 미확인으로 남긴다.

```text
일시 / 작업자 / 사용 ZIP
RB1 계정·주소·작업 폴더·Python / 포트
RB2 계정·주소·ROS_DISTRO·도메인 / Nav2 설정 경로
Jetson 계정·주소·가상환경 / VLM 경로·Agent 함수
실제 배선 / 장치 포트 / 장비별 점검 결과
HOME·STATION_0·STATION_1·STATION_2 실측값과 단위 / 검증자
가드·비상정지·단독 구동 검증 결과
preview 배송 / 회수 결과
배송 task_id / 최종 단계 / 실제 하역 / HOME 정렬 / IDLE
회수 task_id / 최종 단계 / 실제 하역 / HOME 정렬 / IDLE
오류 step_id·reason / 마지막 정상 단계 / 다음 조치
변경 파일과 백업 경로 / 실행 중인 터미널 / 종료 여부
```

