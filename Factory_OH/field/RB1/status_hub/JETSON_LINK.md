# Jetson 완료 신호 연계
jetson_link.py planner는 RB1의 plan_request를 Jetson 192.168.55.1:9200으로 전달한다.
jetson_link.py dobot --enable-motion은 공정 서버의 FEED 단계에서 같은 task_id와 color로 dobot_request를 보내며 완료를 기다린다.
completed, reason=null과 task_id가 모두 일치해야 fed=true 및 dobot_result를 공정 서버에 보고한다.
공정 서버는 FEED 다음에 TO_END(11초 이송), DOCK(RB2 접근), PICK(손목 카메라 확인과 집기) 순으로 진행한다. failed/mock/prepared는 후속 단계로 진행하지 않는다.
기존 test/agent_client.py는 단독 통신 시험용이다. 이 파일에서 보낸 요청이 통합 공정 서버를 자동으로 시작하지는 않는다.
통합 실행은 factory.py server, jetson_link.py planner, jetson_link.py dobot --enable-motion과 기존 장비 작업자들을 별도 터미널에서 실행한 후 factory.py console --enable-motion을 사용한다.
현재 서버와 planner만 시작했다. 벨트 핀과 시간은 belt.json에 확정했다. 모터 작업자는 운영 준비 후 별도로 실행한다.
Jetson agent_server.py --real은 기존 dobot_service의 현장 RUN/CONTINUE/CONFIRM 확인을 유지하므로 무인 자동 동작이 아니다. 작업 중 수동 확인이 지연되면 서버의 120초 및 Jetson 통신 제한을 넘을 수 있다. 시간 초과 시 후속 공정을 차단하고 현장 상태를 확인한다. 모의 완료를 실물 완료로 취급하지 않는다.

기본 실행은 `python3 factory.py integrated --enable-motion`으로 서버·planner·dobot·conveyor를 함께 시작한다. 기존 `~/test/agent_client.py` 기본 모드는 통합 콘솔이며, `--direct`는 벨트가 연동되지 않는 통신 시험 모드다. 승인된 배송 계획의 RB2 수령 위치는 HOME으로 변환한다.
