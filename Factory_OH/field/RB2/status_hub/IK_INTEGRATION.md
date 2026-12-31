# RB2 IK 통합
README_RB2.md의 학습 정책과 LeRobot 지침 대신 이 문서를 적용한다.
factory.py arm은 ik_adapter.py를 통해 ik_runtime/hardware.py의 pick 및 place를 실행한다.
오른쪽 5도, 작업면 -70mm, 추가 높이 0mm를 적용한다. 기존 -30mm보다 40mm 더 낮춘 설정이다. 이전 실물 집기는 사용자 확인으로 검증됐으며 -70mm 설정의 실물 동작은 별도 확인이 필요하다.
PICK은 holding/verified, PLACE는 released/arm_home을 보고한다. verified는 색상 인식과 그리퍼 개방량 기반 추정이며 착지 센서는 없다.
실행 중 통신 오류는 자동 홈 복귀나 그리퍼 열기를 수행하지 않는다. stop은 실행 중인 팔 함수가 반환할 때까지 기다린다. 현장 비상정지를 별도로 사용한다.
실행 폴더에서 bash run_ik.sh status로 서버를 확인한다.
실측 지도와 현장 조건을 확인한 후 별도 터미널에서 bash run_ik.sh nav --enable-motion 및 bash run_ik.sh arm --enable-motion으로 수동 시작한다.
기존 mobiarm/rb2나 팔 테스트 프로그램과 동시에 실행하지 않는다.
모의 테스트는 ~/mobiarm/.venv-arm/bin/python -B -m unittest -v test_ik_adapter 이다.
