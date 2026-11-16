# 사용자 행동 이벤트 Batch v1

`POST /api/v1/telemetry/events/batch`, JSON `{"events":[...]}`, 1~100건. 기존 단건 API 유지. 전체 검증 후 한 트랜잭션으로 저장한다. 검증 실패 422, ID·순서·흐름·방문 충돌 409이면 해당 Batch의 신규 저장은 전부 취소한다. 형식 오류는 error.fields의 location에 events와 0부터 시작하는 인덱스를, 시각·충돌 오류는 error.message에 events[index]를 제공한다. 오류 응답에 입력 원문을 반사하지 않는다.

성공 200: success, received_count, saved_count(신규 건수), duplicate_count, atomic=true, items(요청 순서의 event_id/sequence/duplicate). 같은 사용자·event_id·동일 내용은 중복이며 본문 변경은 충돌이다. 같은 Batch 안의 동일 이벤트 반복도 중복으로 집계한다. HTTP 타임아웃·네트워크·503에는 원래 ID·내용을 그대로 재전송한다. 성공 전 큐를 지우지 않는다. 409/422는 오류 항목을 확인하며 무한 재전송하지 않는다. 이 API는 별도 Idempotency-Key 대신 event_id를 사용한다.

## 이벤트 필드

필수: event_id/session_id/attempt_id/flow_id/flow_version/ui_version/step_id/step_visit_id/event_index/event_type/occurred_at/elapsed_ms/active_ms.

- ID·버전·page_id·target은 영문/숫자로 시작하는 영문·숫자·밑줄·하이픈 1~64자 코드다. flow_id는 assessment/tbm/service. 서비스 홈·목록 같은 공통 페이지는 service로 구분한다.
- event_type: 기존 step_enter/step_progress/step_exit/step_complete/flow_complete/error에 page_enter/page_exit/button_click/active_time 추가.
- page_id: 새 페이지·버튼·활성 시간 이벤트에 필수. 예: assessment_input, tbm_work. URL·동적 문서 ID·입력 문장을 넣지 않는다.
- target: button_click에 필수이며 다른 이벤트에는 생략. 예: search_hazards, save_assessment. metadata/page_path/page_name/duration_ms는 받지 않는다.
- event_index: 시도 안의 증가 순서 1~1,000,000. 시간은 occurred_at=UTC Unix 초, 나머지는 방문별 누적 밀리초 0~86,400,000. active_ms와 wait_ms는 각각 elapsed_ms 이하이며 겹칠 수 있다. wait_ms 기본 0.
- occurred_at은 서버 기준 31일 전~5분 후. 한 Batch의 시각 검사는 같은 서버 시각으로 한다.
- outcome: 진입·클릭·진행·오류·active_time은 open(기본), page_exit/step_exit는 navigated/unknown/abandoned, 완료는 completed. 닫힘은 unknown, 사용자의 명시적 포기만 abandoned. 클릭을 성공·완료로 표시하지 않는다.
- 같은 시도는 session/flow/flow_version/ui_version을 유지한다. 재방문은 새 step_visit_id, 새 작성은 새 attempt_id. 같은 방문을 다른 step_id/page_id로 재사용하면 409. 요청 순서가 바뀌어 도착하는 것은 허용한다.
- 화면 활성은 보임+포커스 기준이며 실제 집중을 보장하지 않는다. 누적 시간을 합산하지 않고 방문별 마지막 event_index의 값을 쓴다. 분석 분모·진행중·누락·이탈 추정은 별도 정의한다.

10초마다 또는 20건 누적 시 전송, 페이지 이동·탭 숨김에서 추가 전송을 권장한다. 이는 프론트 구현 권장값이며 서버가 자동 전송하지 않는다. 기존 단건 전송과 함께 쓸 때는 같은 사건에 같은 ID를 써서 이중 집계를 방지한다. 기존 고정 버전 tracker와 다른 단계 정의를 쓰면 flow_version을 바꾼다. verification/internal-roleplay 등 시험 집단도 버전 규칙에 유지한다.

## 저장·조회·배포

Tailscale 본인 식별을 그대로 사용한다. 사용자 ID·역할은 본문에서 받지 않는다. 관리자 JSON/CSV 조회에 page_id/target 추가, 기존 행은 null. page_id/target만 service_event_context 별도 보조 테이블에 보존해 기존 이벤트 테이블을 ALTER하지 않는다. 기존 단건 이벤트의 해시 계산은 호환 유지한다. 백업의 새 테이블과 복합 참조를 검증하고 과거 v2 백업은 빈 보조 테이블로 복원한다.

계정 DB 비공개 백업 후 AccessStore.initialize 또는 access_admin init으로 새 테이블을 추가하고 서버를 재시작한다. 업무 DB·프론트·분석 수정은 없다. backend/clients/risk-api.mjs의 sendEventBatch(events)도 제공한다.
