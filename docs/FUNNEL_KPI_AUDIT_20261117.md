# 퍼널·KPI 연결 점검 (2026-11-17)

## 확인한 자료와 범위

- 김장전팀_KPI_계산식.pdf (다운로드 파일, 2쪽), SHA256 c55887d3908e5474c1fe3a4445e4f5471e1e30f2e4bcbf32669dd81aeb1d9bdb. 로컬 추출문과 원본 파일을 대조 대상으로 사용했다. PDF와 기업 원문은 Git에 첨부하지 않았다.
- src/pages/TaskInputPage.jsx, AssessmentDraftPage.jsx, AssessmentConfirmPage.jsx, AssessmentListPage.jsx, TBMPage.jsx 및 src/telemetry/*.
- backend/app/step_events.py의 Batch·JSON/CSV·집계 규격, backend/docs/STEP_EVENTS_20261116.md, 기존 프론트 docs/STEP_TELEMETRY.md.
- 별도 작업 디렉터리에 있는 미커밋 KPI 신규 기능은 운영 기능으로 간주하거나 이번 변경에 병합하지 않았다.

## 고친 부분

기존 테스트 5개는 단건 send(event)/{ok:true} 및 assessment-v1을 가정했다. 실제 프론트는 send(events[]), 백엔드는 success/atomic/items[]로 확인하며 평가표 흐름은 v2다. 운영 코드를 옛 규격으로 낮추지 않고 실제 Batch 확인 응답으로 테스트를 수정했다. 전송 실패/불완전 응답/중복 응답에서 원래 ID와 본문을 유지하는 회귀 검사를 추가했다.

초기 빈 큐 flush가 이미 완료된 Promise를 진행 중으로 잠깐 유지해 직후 이벤트 전송을 다음 heartbeat까지 지연할 수 있었다. 빈 큐에서는 전송 작업을 만들지 않도록 수정했다.

로그인 계정별 큐를 safemate-step-events-v2-{서버 user_id}로 분리했다. 로그아웃/권한 세션 제거 시 타이머·리스너를 해제하고, 전송 직전 소유자와 로그인 여부를 확인한다. A 계정의 미전송 이벤트는 B 계정으로 전송하지 않는다. 기존 소유자를 확인할 수 없는 공용 v1 큐는 자동 전송/삭제/임의 귀속하지 않고 브라우저에 보존한다. 과거 이벤트를 새 실험 버전으로 바꾸지 않는다.

새 이벤트 종류나 신규 계측 지점은 추가하지 않았다. active_ms·wait_ms 및 흐름 정의의 의미도 변경하지 않았다.

## 실제 연결 확인

기존 평가표 단계: task_input → hazard_search → draft_review → assessment_review, 최종 저장 성공의 flow_complete. Excel은 별도 step_complete다. TBM a → b → c → d, PPT 응답 성공 후 flow_complete.

기존 페이지 이벤트: assessment_input, assessment_draft, assessment_review.
실제 사용자 경로에서 기존 버튼 search_hazards, generate_draft, next_draft_section, go_to_review, check_assessment, save_assessment가 Batch → 서버 DB → 관리자 원시 조회/집계까지 전달되는지 확인한다. 구현돼 있으나 이번 기본 경로에서 누르지 않은 previous_draft_section, edit_assessment_item, edit_assessment는 코드 확인 범위이며 전체 클릭 검증으로 표현하지 않는다.

브라우저 전송 1회 실패를 주입한 후 업무 흐름이 계속되고 같은 event_id로 DB에 저장되는지 확인했다. 저장 503 실패에서는 완료가 생기지 않고, 재시도 201 성공 후에만 완료를 기록한다. 같은 Batch 재전송은 신규 저장 0건이어야 한다. 누적 시간은 단계 방문의 최종 event_index 기준이며 heartbeat 값을 더하지 않는다. active_ms와 wait_ms는 겹칠 수 있어 단순 차감하지 않는다.

## KPI별 판단

| KPI | 현재 확인 가능 범위 | 추가 정의·자료가 필요한 범위 |
|---|---|---|
| H1 핵심 위험 재현율·중대한 누락·부적절 대책 | 검색·초안·저장본 원문과 근거 | 독립 정답/검토자 판정 필요. 클릭이나 완료만으로 품질 통과 처리 불가 |
| H2 완료 활동시간·단축률 | 단계별 가시·포커스 시간, 요청 대기, 저장 성공 | 실제 업무 활동 정의·품질 통과군·대조군 시나리오 필요. 현 active는 요청 대기와 겹치므로 그대로 H2로 확정 불가 |
| H3 보완·제출~승인·검토 시간 | 초안 검토/수정 이동과 저장 관측 | 업무 승인·최초 제출·보완 요청 이력 및 검토자 역할 연결 필요. 현재 saved를 승인으로 대체 불가 |
| H4 TBM 준비시간·당일 조건·재사용 | 메인 서비스 TBM 단계·PPT 성공, 저장 평가표 참조 버전 | 조건별 반영 판정과 승인 여부 별도 검토. 별도 8443 TBM 서비스는 이 프론트 계측으로 커버되지 않음 |
| H5 기한 초과·발견 지연·최종 확인 | 대책의 기한/사용자 이행 기록 일부 | 기한 초과 최초 노출, 수행 보고와 최종 확인의 별도 상태/시각 필요 |
| 안전성·추적 | 역할별 API 차단과 문서 버전 보존 검사 | 권한 없는 변경 0건·허위 시행 0건은 별도 판정. 퍼널 attempt_id와 실제 평가표 ID/버전의 승인된 연결 필요 |

## 프론트 제안: 이번에는 구현하지 않은 항목

1. **페이지 범위 보완:** 현재 page_enter/button_click은 평가표 3개 페이지 중심이다. TBM·목록·대책관리·관리자·알림의 페이지 진입/종료와 핵심 버튼 계측 범위를 합의한다. 기존 step_exit/progress만으로 page_exit/active_time 이벤트가 존재한다고 보고하지 않는다. 중복 지표를 더하지 않는다.
2. **버튼 구분·컨텍스트:** TaskInputPage의 실제 AI 생성과 ‘선택한 위험요인으로 평가표 작성’이 모두 generate_draft다. 후자는 생성 후 draft_review 단계로 바뀐 상태에서 page_id가 비어 buttonClick이 생략될 수 있다. 별도 버튼 코드와 실제 페이지 컨텍스트의 연결을 제안한다. 한 step_visit에 다른 page_id를 넣으면 서버 409이므로 페이지 이동 시 방문 구분도 함께 설계한다.
3. **문서 추적:** attempt_id ↔ assessment_id/저장 버전 ↔ TBM 참조 버전을 명시적으로 연결하는 규격을 합의한다. 제목·시간 근접으로 추정 연결하지 않는다. 현재 원시 퍼널에는 문서 ID를 임의 추가하지 않는다.
4. **업무 상태:** 제출·보완 요청·승인, 대책 수행 보고·최종 확인은 실제 업무 기능과 권한부터 확정한 뒤 성공 응답 기준으로 기록한다. 버튼 클릭을 승인/조치 완료로 해석하지 않는다.
5. **시간·실험 조건:** H2/H4에 사용할 활동시간에서 어떤 대기를 제외할지 합의하고, 의미를 바꿀 때 flow_version을 분리한다. 같은 시나리오·품질 기준·대조군을 유지하고 한 단계씩 변경한다. 창 종료·로그아웃·통신 실패는 이탈 이유로 단정하지 않는다.

초기 공용 대기열은 소유자 확인 없이 새 계정으로 보내지 않는다. 다음 실행은 measurement=verification 또는 internal-roleplay를 명시해 자동 검증과 팀원 고객 역할 실험을 분리한다. 관측 완료와 KPI 달성/현장 안전성 검증은 구분한다.


## 운영 검증 결과

코드 3a98b8d를 운영에 반영했다. 프론트 26개·백엔드 관련 54개 테스트 통과. 운영 Chrome에서 실제 E5/LLM으로 만든 합성 시험 평가표를 저장하고 Excel 및 TBM 8장 PPT의 저장 내용·근거를 확인했다. 이벤트 34건이 DB에 기록되고 오류 응답 0건, 초기 전송 실패 복구, 동일 Batch 중복 신규 저장 0건, 저장 실패 시 완료 없음, 성공 시 완료를 확인했다. 추가 admin/worker 계정의 DB 로그인·역할 경계·로그아웃 및 API 작업도 통과했다. 배포는 게이트웨이/정적 파일만 갱신했고 API·DB·모델을 재시작하거나 초기화하지 않았다. 실제 고객 UX·KPI 목표 달성·전문가 안전성 판정 완료를 뜻하지 않는다.
