# 카메라 배치 반영
RB1에는 카메라가 없다. Jetson RealSense는 두봇 집기 전 요청 색상을 확인하며 RB2 손목 카메라는 RB2 도착 후 색상과 위치를 확인한다.
배송 단계는 FEED → TO_END → DOCK → PICK → DELIVER → PLACE → RETURN 이다.
TO_END에서 1000펄스/초 목표로 11초 이송 후 정지하며 timed_transfer_complete=true, belt_stopped=true, duration_s=11을 보고한다. 도착 센서 검증이 아니므로 arrived를 보내지 않는다.
RB1의 CLASSIFY/KEEP와 카메라 작업자 jetson은 통합 공정의 필수 장치에서 제거했다.
서보 선별은 이 흐름에 포함하지 않았다. 서보 선별은 운영 범위에서 제거했다. Jetson의 색상 검증으로 한 개를 공급하고 RB2의 손목 비전으로 집기 전에 다시 확인한다.
factory.py belt --enable-motion은 belt_worker.py를 통해 카메라 없이 동작한다.
RB1 서버는 IDLE 상태를 확인한 뒤 새 코드로 재시작했다. 벨트와 두봇·주행 작업자는 자동 시작하지 않았다.
실제 벨트 위치는 시간 기반 추정이며 RB2 도착 후 비전으로 물체를 찾지 못하면 집기 실패로 다음 단계를 차단한다.
