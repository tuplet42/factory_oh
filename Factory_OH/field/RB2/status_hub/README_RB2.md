# RB2 현장 실행 매뉴얼 | TurtleBot3 Waffle Pi · Nav2 · SO-101

**이 장비에는 Factory_OH_RB2.zip 하나만 설치한다.** 다른 장비 ZIP을 같은 폴더에 합치지 않는다. 이번 배포본 세 개에 공통 인증 키와 장비별 초기 설정이 이미 들어 있다. 별도 초기화나 키 생성은 필요 없다. ZIP과 mission_site.json은 비공개로 보관하고 다른 배포본과 섞지 않는다. 평문 TCP이므로 격리된 로봇망에서만 사용한다.

> 현장 Codex는 현재 호스트를 확인하고 기존 프로세스, 모델, 보정과 로그를 보존한다. 아래에서 RB2에 해당하는 명령만 실행한다. 먼저 무구동 확인을 진행하고 미확인 설정과 차단 원인을 기록한다. 실제 구동은 작업자가 안전 조건과 단독 시험을 확인하고 승인한 후 진행한다. 계획의 y 승인은 운영자가 직접 입력한다. 연결 장애나 시간 초과 시 물리 상태 확인 전 재실행하지 않는다.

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
  ZIP="$HOME/Downloads/Factory_OH_RB2.zip"
  python3 -m zipfile -t "$ZIP"
  mkdir factory_oh_field_v1
  python3 -m zipfile -e "$ZIP" factory_oh_field_v1
  cd factory_oh_field_v1/status_hub
  chmod 600 mission_site.json
  sha256sum -c SHA256SUMS
  python3 factory.py --help
)
```

위 파일 검사에서는 처음 설치했을 때 모두 OK가 나와야 한다. 이후 현장 설정을 편집하면 해당 파일의 체크섬이 바뀐다. 이 장비의 설정은 so101.json 및 maps/stations.json이다. mission_site.json의 role은 기존 통합 코드의 고정값 pi를 유지한다. 이 ZIP에서 지원하는 실행 명령은 status nav arm이다.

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

RB1과 Jetson 담당자가 preview로 배송·회수 계획을 대조한다. RB2에서는 이 단계에 모터를 작동할 필요가 없다.


## 5. 장비별 설정과 무구동 사전 점검

먼저 각 장비에서 해당 명령을 한 번 실행해 `CHECK` 항목을 수집한다. 설정 보완 후 같은 명령을 반복한다. `OK`는 설정과 모듈에 대한 부분 검사이며 물리 동작을 보증하지 않는다. 설정을 변경했다면 해당 파일을 읽는 프로세스를 안전하게 재기동한다.


### 5.3 RB2 / B1 — 지도, ROS 2 및 위치

```bash
cd "$HOME/factory_oh_field_v1/status_hub"
ls /opt/ros
printf 'ROS_DISTRO=%s  ROS_DOMAIN_ID=%s\n' "$ROS_DISTRO" "$ROS_DOMAIN_ID"
ls -l maps/map.pgm maps/map.yaml maps/stations.json maps/nav2_merge.yaml
find "$HOME" -name 'run_manifest.json' -o -name '*nav2*param*.yaml' 2>/dev/null
```

현재 로봇에서 검증된 배포판과 작업공간을 사용한다. ROS가 활성화되지 않았다면 아래처럼 실제 배포판을 지정한다. 베이스·Nav2·nav 터미널의 ROS 도메인과 네임스페이스를 통일한다.

```bash
if [ -z "$ROS_DISTRO" ]; then
  read -r -p '설치된 ROS 배포판: ' DISTRO
  source "/opt/ros/$DISTRO/setup.bash"
fi
if [ -f "$HOME/turtlebot3_ws/install/setup.bash" ]; then source "$HOME/turtlebot3_ws/install/setup.bash"; fi
export TURTLEBOT3_MODEL=waffle_pi
ros2 node list
ros2 topic list
ros2 action list
ros2 pkg prefix nav2_smac_planner
ros2 pkg prefix dwb_core
```

기존 `/scan`, `/odom`, `/map`, `/navigate_to_pose`의 발행 주체를 조사한다. 기존 베이스나 Nav2는 중복 실행하지 않는다. 드라이버가 꺼져 있으면 **현장 기동 승인 후** B1에서 검증된 기존 실행 절차로 베이스와 LDS를 기동한다. 표준 구성이 설치돼 있는 경우에만 `ros2 launch turtlebot3_bringup robot.launch.py`를 사용한다. 기동 터미널을 유지한다.

**B2 — Nav2 설정 생성과 기동**  같은 ROS 환경과 `status_hub`에서 실행한다. 기존 전체 파라미터 파일의 절대경로를 입력한다. `maps/nav2_merge.yaml`은 부분 설정이다.

```bash
cd "$HOME/factory_oh_field_v1/status_hub"
read -r -p '기존 Nav2 전체 YAML 절대경로: ' NAV_PARAMS
python3 prepare_nav.py "$NAV_PARAMS"
```

생성 파일 `mission_nav2.yaml`에서 Smac 2D, DWB, 두 costmap, 실제 footprint, LiDAR 토픽, 재계획, 목표 허용 오차를 대조한다. 파일이 이미 있으면 자동 덮어쓰지 않는다. 필요시 `--out mission_nav2_review.yaml`로 별도 생성 후 비교한다. 커스텀 레이어 또는 더 큰 차체 설정 때문에 병합이 거부되면 보호 영역을 줄이지 말고 원래 설정을 기준으로 통합한다.

기존 Nav2가 없는 경우 또는 현장 담당자가 기존 세션을 안전하게 전환한 경우에만 아래를 실행한다. 기존 세션이 올바른 지도와 설정을 사용 중이면 유지한다.

```bash
ros2 launch nav2_bringup bringup_launch.py map:="$PWD/maps/map.yaml" params_file:="$PWD/mission_nav2.yaml" use_sim_time:=false
```

**B3 — 데이터 확인**  동일한 ROS 환경에서 실행한다. `tf2_echo`는 여러 표본을 확인한 뒤 이 터미널에서만 Ctrl+C로 끝낸다.

```bash
ros2 topic info /scan
ros2 topic info /odom
ros2 topic info /map
ros2 action info /navigate_to_pose
ros2 lifecycle get /amcl
ros2 lifecycle get /bt_navigator
ros2 run tf2_ros tf2_echo map base_footprint
```

RViz에서 현재 로봇을 실제 HOME에 놓고 `2D Pose Estimate`로 위치와 오른쪽 방향을 지정한다. `Nav2 Goal`은 이동 명령이므로 초기화에 사용하지 않는다. 스캔과 지도가 겹치고 `map → odom → base_footprint`가 안정적인지 확인한다.

| 그림 번호 | JSON 이름 | 용도 | 도면 x, y (m) | yaw (rad) |
|---|---|---|---|---|
| 0 | HOME | 대기 및 회수 하역 | 0.00, 0.00 | 0.00000 |
| 1 | STATION_1 | P1 왼쪽 작업대 | −0.60, −0.60 | −1.57080 |
| 2 | STATION_2 | P2 오른쪽 작업대 | 0.60, −0.60 | −1.57080 |
| 3 | STATION_0 | 공장 수령점 | 0.60, −0.60 | 1.57080 |

**실측 절차**  표는 설계값이다. 이동 명령을 차단한 상태에서 현장 담당자가 안전하게 각 지점에 배치하고 위치 추정을 다시 확인한다. `tf2_echo`의 Translation x·y, RPY 라디안의 마지막 yaw를 반복 기록한다. 지도 좌표계의 로봇 중심과 SO-101의 집기·하역 도달성을 확인한다. HOME 하역점과 3번 수령점은 서로 다르다. 기존 파일을 백업하고 `maps/stations.json`의 `stations` 아래 네 배열에 실측값을 넣는다. 네 점을 모두 검증한 뒤에만 `measured=true`로 저장하고 HOME으로 재배치한다.

- 지도는 184×164셀, 0.01 m/셀, YAML 원점 `[-0.92,-1.37,0]`이다. 실내 공간 180×160cm와 바깥 벽 두께 2cm를 반영한다. `maps/geometry.json`은 실내 경계·장애물·지도 규격의 기준이다. `mission_nav.py`가 실제 지도 데이터도 비교한다. 임의로 새 지도 파일만 바꾸면 차단될 수 있다.
- `nav` 준비에는 HOME에서 정지, 최근 스캔·오도메트리, TF, 액션 서버, 위치 오차 0.03 m 이하 및 방향 오차 약 3° 이하가 필요하다. 이는 팔 정밀도를 보장하지 않는다. 지도와 스캔이 맞지 않으면 자동 주행을 보류한다.

### 5.4 RB2 / B4 — SO-101 모델과 카메라

```bash
cd "$HOME/factory_oh_field_v1/status_hub"
python3 -c 'import torch,lerobot,cv2; print(torch.__version__)'
ls -l /dev/serial/by-id/ /dev/v4l/by-id/ 2>/dev/null
```

`mission_site.json`의 `pick`과 `place`에 각각의 **학습 폴더 절대경로**를 쓴다. 폴더 바로 아래에 `run_manifest.json`과 `pretrained_model/config.json`, `pretrained_model/model.safetensors` 및 학습 시 저장한 전처리·후처리 파일이 있어야 한다. `pretrained_model` 자체를 경로로 넣지 않는다. `device` 기본값은 `cpu`다.

`so101.json`에는 실제 `port/id`, 서로 다른 `front/wrist` 카메라 인덱스, 학습과 같은 `use_degrees`, `low/high/delta`, `home/hold/drop/tolerance`, `grip`, `alpha/confirm`을 설정한다. `pick_roi`는 RB2 전방 카메라의 픽셀 영역이다. Jetson의 ROI를 복사하지 않는다. 자세와 픽업 영역은 단일 설정이므로 공장과 작업대에서 모두 유효한지 확인한다. 기존 publisher가 카메라를 점유하면 현재 드라이버가 열 수 없다.

다음은 모델을 불러와 합성 입력으로 추론하며 팔과 연결하지 않는다.

```bash
python3 - <<'PY'
import json,subprocess,sys
from pathlib import Path
c=json.loads(Path("mission_site.json").read_text(encoding="utf-8-sig"))
if not c["pick"] or not c["place"]:
    raise SystemExit("pick/place 경로 누락")
subprocess.run([sys.executable,"so101.py","check","--pick",str(Path(c["pick"]).expanduser()),
                "--place",str(Path(c["place"]).expanduser()),"--device",c["device"]],check=True)
PY
python3 mission_check.py rb2
```

`mission_check.py rb2`는 ROS와 LeRobot을 한 인터프리터에서 검사한다. 환경이 분리돼 있다면 B3에서 ROS 관련 항목, B4에서 모델·카메라 항목을 각각 검증해 결과를 함께 기록한다. 두 환경을 무리하게 재설치하지 않는다. 실행 시 500 ms 초과 추론은 차단된다. 원격 Jetson 추론은 이 버전에 포함되지 않는다.


## 6. 구동 전 최종 확인

세 장비에서 3절 `status`를 재확인하고 R2에서 `preview` 두 개를 마친다. 이 시점까지 자연어 입력으로 장비가 구동되면 안 된다.

- [ ] R1 서버 하나, J1 모델 서버 하나, J2 planner 하나가 정상이며 다른 제어 프로그램과 포트·카메라 충돌이 없다.
- [ ] RB1 빈 벨트와 패들 원위치, Jetson Dobot 대기 자세, RB2 HOME과 SO-101 초기 자세가 확인됐다.
- [ ] 실제 지도와 네 정차점, 하역 공간, 적재 상태 회전 여유, 가드, 비상정지, 운영자 위치를 확인했다.
- [ ] 실측값과 각 장치 단독 시험을 확인했다. 안전 확인을 마친 담당자가 실기 전환을 승인했다.

하나라도 미확인이라면 여기서 미확인 항목을 기록한다. `ready`를 흉내 내거나 `measured`만 변경해 넘기지 않는다.


## 7. RB2 실기 실행

각 명령은 별도 터미널에서 이 장비의 Python 환경과 작업 폴더를 적용한 뒤 실행한다. 기존 프로세스는 중복 실행하지 않는다. 아래 번호는 전체 장비의 공통 순서다.

### 6단계 · RB2 B3

```bash
cd "$HOME/factory_oh_field_v1/status_hub"
python3 -u factory.py nav --enable-motion
```

기대 결과 — `turtlebot3` ready

### 7단계 · RB2 B4

```bash
cd "$HOME/factory_oh_field_v1/status_hub"
python3 -u factory.py arm --enable-motion
```

기대 결과 — 모델 로드, 카메라·보정 확인 후 `so101` ready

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



### 2026-12-23 치수·오른쪽 공장 배치·차체 수정

실내 크기 180×160cm, 작업대 각각 가로 55×깊이 40cm, 사이 간격 70cm, 작업대 앞끝부터 맞은편 벽까지 120cm다. 두봇·컨베이어 60×50cm 공간은 오른쪽 위 벽에 배치한다.

HOME은 상단 중앙이며 실내 왼쪽 아래 기준 (90,135)cm다. 이 위치를 map (0,0)으로, 오른쪽 두봇 공간을 바라보는 초기 방향을 yaw=0으로 설정한다. +x는 오른쪽, +y는 위쪽이다. map.yaml의 origin [-0.92,-1.37,0]은 이미지 왼쪽 아래 모서리 좌표이며, 로봇의 HOME 원점과 별개다. nav2_merge.yaml의 AMCL initial_pose는 x=0,y=0,z=0,yaw=0이며 set_initial_pose=true다. 실제 로봇을 이 위치/방향에 배치한 뒤 AMCL을 시작해야 한다.

네 정차 위치는 도면 기반 후보이며 measured=false를 유지한다. STATION_1은 실내 (30,75)cm에서 아래쪽, STATION_2는 (150,75)cm에서 아래쪽을 향한다. STATION_0은 STATION_2와 중심을 공유하며 위쪽 공장 수령점을 향한다. 중심이 같아도 방향이 다르면 별도 정차 자세로 취급한다.

차체 지름 36cm, 반경 18cm를 두 costmap의 robot_radius에 반영하고 기존 패딩 5cm를 유지한다. 정차점 검사 최소 중심 이격은 23cm다. HOME 중심은 위쪽 벽에서 25cm, 공장 왼쪽 경계에서 30cm 떨어진다. 오른쪽 공장과 작업대 사이 70cm 통로의 패딩 포함 차체 여유는 총 24cm다. 팔을 접은 실제 차체 범위, 선회 및 도킹·팔 도달성은 현장에서 확인한다.

이 지도는 치수 기반 설계도이며 LiDAR SLAM 실측 지도가 아니다. geometry.json, map.pgm, map.yaml을 함께 관리한다. prepare_nav.py는 기존 전체 Nav2 설정을 기반으로 AMCL 초기 위치와 차체 크기를 병합한 새 YAML을 생성한다. 기존 Nav2 세션 재시작이나 물리적 이동은 이 수정 작업에서 수행하지 않는다.
