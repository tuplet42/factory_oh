# STEP/DIR 컨베이어
RB1의 gpiod 2.2.0과 pinctrl-rp1을 사용한다. GPIO 번호는 BCM offset이다.
DIR=17, STEP=27, ENABLE=22이며 ENABLE LOW가 활성이다. 버튼 23/24는 통합 서버 운전에서 사용하지 않는다.
기본 direction=0은 제공 코드의 CW 값이다. 벨트가 끝단 방향으로 가는지는 실제 배선에서 확인해야 한다.
half_period_s=0.0005는 HIGH와 LOW 각각 0.5ms, 목표 1000펄스/초다. 이송 시간 travel_duration_s 및 watchdog travel_timeout은 11초다. 정상 이송은 11초간 구동 후 멈추고 카메라로 물체 도착을 확인한다. 오류 시 조기 정지한다. Python 스케줄링으로 실제 주기는 흔들릴 수 있다. 정확한 펄스 주파수를 보장하지 않는다.

기존 코드는 time.sleep(...) 뒤에 빼기 표현이 붙어 None에 대한 산술 오류가 발생했다.
새 코드는 단일 작업 스레드를 사용한다. 반복 시작이 스레드를 중복 생성하지 않는다.
stop은 스레드 종료를 확인하고 STEP LOW, ENABLE HIGH로 만든다. 통신 오류와 이송 시간 초과에서도 기존 Sorter의 finally 및 watchdog이 stop을 호출한다. 프로세스를 강제 종료하거나 전원/OS가 멈췄을 때는 별도 하드웨어 정지가 필요하다.

GPIO를 열지 않는 검사
python3 -B stepper_belt.py
python3 -B -m unittest -v test_stepper_belt test_jetson_link

현장 준비 후 벨트만 11초 시험하는 명령
python3 -B stepper_belt.py --seconds 11 --enable-motion

이 명령은 카메라와 서보를 쓰지 않고 실제 벨트만 움직인다. 이번 배포 과정에서는 실행하지 않았다.
서버 공정에서는 belt_worker.py가 이 드라이버를 호출하며 belt.json을 사용한다.
서보·카메라 설정은 이 벨트 작업자에서 사용하지 않는다. GPIO 23/24 수동 버튼도 서버 운전에는 포함하지 않는다.
