# STEP 이벤트 수집 인계 · 프론트 5e29e44 기준

## 범위

기존 `PUT /api/v1/telemetry/visits`와 관리자 합계 API는 그대로 유지한다.
새 이벤트 API는 작업 시도·단계 방문·UI 버전을 연결해 DB에 보존하고 분석용 JSON/CSV를 제공한다.
프론트 5e29e44는 초안 작성 화면의 내부 2단계와 UI 변경이며 계측 전송을 구현한 커밋이 아니다.
이번 변경에서도 프론트 소스·화면·분석 지표를 임의 변경하지 않았다.

## 프론트 연결

`POST /api/v1/telemetry/events` — 기존 Tailscale 본인 식별 사용. 별도 로그인 화면이나 본문 user_id 없음.

```json
{
  "event_id": "event-unique-001",
  "session_id": "session-unique-001",
  "attempt_id": "attempt-unique-001",
  "flow_id": "assessment",
  "flow_version": "assessment-v1",
  "ui_version": "5e29e44",
  "step_id": "a",
  "step_visit_id": "visit-a-001",
  "event_index": 1,
  "event_type": "step_enter",
  "occurred_at": 1794783600,
  "elapsed_ms": 0,
  "active_ms": 0,
  "outcome": "open"
}
```

예시 발생 시각은 실제 전송 시 UTC Unix **초**로 바꾼다. 최대 31일 전~서버 시각 5분 후 허용.
각 식별자는 영문/숫자로 시작하는 1~64자 영문·숫자·밑줄·하이픈 코드다. URL·이메일·원문 입력은 받지 않는다.

- flow_id: assessment/tbm. flow_version은 단계 정의 버전, ui_version은 실제 배포 UI 버전.
- attempt_id는 한 작업 시도 동안 유지. 같은 시도에서 session/flow/UI 버전 변경은 409. 다른 UI 실험·새 작업은 새 시도 ID.
- step_visit_id는 한 단계의 한 번 방문 동안 유지. 뒤로 돌아오면 새 방문 ID. 동일 방문을 다른 step_id로 변경하면 409.
- event_index는 시도 안에서 증가하는 순서 번호(1~1,000,000). 재전송은 event_id·순서·본문 그대로 사용.
- event_type: step_enter / step_progress / step_exit / step_complete / flow_complete / error.
- enter/progress/error의 outcome은 open. complete/flow_complete는 completed. exit는 navigated/abandoned/unknown.
- elapsed_ms/active_ms는 해당 단계 방문의 **누적 밀리초**(최대 24시간), active <= elapsed.
- wait_ms는 해당 방문에서 프론트가 측정한 누적 요청 대기시간(기본 0, elapsed 이하). request_id/error_code는 선택적 코드 필드이며 오류 원문·자유 입력은 금지한다.
  wait_ms와 active_ms는 겹칠 수 있으므로 합산하거나 단순 차감해 체류를 계산하지 않는다. 실제 서버 지연은 request_id로 서버 기록과 대조한다.
- 화면 활성 시간은 프론트가 측정한다. API/LLM 대기와 사용자 행동 체류는 따로 해석한다.
- 같은 사용자/event_id/본문 재전송은 duplicate=true, 같은 ID의 다른 본문·동일 시도 순서 중복은 409.
- 네트워크 도착 순서 역전은 허용한다. 조회 순서는 DB 수신 순서이며 행동 복원은 event_index로 한다.
- 입력/검색/선택/작성/저장의 실제 단계 명칭과 핵심 A~D, TBM 별도 퍼널은 프론트·분석과 확정한다.
  5e29e44 작성 화면 내부 step 1/2를 서비스 전체 A/B로 단정하지 않는다.
- flow_complete는 최종 저장 **성공 응답 확인 후** 발행한다. 버튼 클릭/생성 성공/뒤로가기는 최종 완료 아님.
  다운로드는 별도 목표로 구분한다. 탭 닫힘 신호 유실 가능성이 있으므로 이탈로 자동 확정하지 않는다.
- 페이지 종료 전 최종 전송이 실패하면 마지막 이벤트만 남을 수 있다. 강제 종료에서 완전한 시간 측정을 보장하지 않는다.

## 분석용 조회

관리자 전용:

```
GET /api/v1/admin/telemetry/events?from_ts=...&to_ts=...&limit=500&after=0
GET /api/v1/admin/telemetry/events.csv?from_ts=...&to_ts=...&limit=500&after=0
```

최초/최종 서버 수신 UTC 초 기준 시작 포함·종료 제외, 최대 31일. 이벤트별 received_at을 기준으로 조회한다.
flow_id/flow_version/ui_version 필터 지원. limit 최대 1000. JSON next_after, CSV X-Next-After가 있으면 같은 조건으로 after를 넘겨 다음 페이지 조회.
JSON/CSV는 관리자만 조회하며 실무자는 403. 분석가에게 관리자 권한을 자동 부여하지 않는다. 관리자가 승인된 팀 작업 공간으로 추출본을 전달한다.
actor_key는 서버 사용자 ID의 SHA-256이며 이메일·이름·인증키는 내보내지 않는다. 가명 식별자도 내부 시험자료로 취급한다.

**누적 시간 이벤트를 합산하지 않는다.** actor_key/attempt_id/step_visit_id로 묶고 event_index가 가장 큰 행의 누적값을 사용한다.
동일 STEP 재방문은 별도 방문으로 보존한 뒤 분석 목적에 따라 합친다. 도달·완료는 시도 단위 중복 제거가 필요하다.
기존 visits와 새 events를 같은 KPI에 이중 합산하지 않는다. 서버는 원시 관측을 보존하며 체류 중앙값/P90·퍼널 분모·무활동 이탈 추정은 분석 기준으로 계산한다.
open/누락/진행중을 자동 abandoned로 바꾸지 않는다. 이탈 원인은 로그만으로 단정하지 않고 관찰 메모·오류·대기와 대조한다.
비교할 때 같은 시나리오/flow_version을 유지하고 병목 한 단계만 변경, ui_version과 표본 수·반복 학습 한계를 기록한다.

## 배포

기존 계정 DB 백업 → `python -m scripts.access_admin init --private-config <비공개설정>` → API/게이트웨이 재시작.
`service_step_events`만 새로 추가하며 기존 업무 DB 변경·삭제·초기화를 하지 않는다. 계정 DB 기존 테이블/행 보존을 대조한다.
기존 v2 계정 백업 중 새 이벤트 테이블이 없는 자료도 빈 이벤트 테이블로 복원 가능하다. 기존 세션은 복원 시 철회한다.
실제 팀원 행동 수집·퍼널 분석 완료는 프론트 전송 연결과 내부 사용 시험 이후 별도 확인한다.

## 검증 기록

- 신규 이벤트·기존 방문 API·계정 백업·서버 시작/모델 프로토콜 관련 32개 통과.
- 요청 대기시간·추적 코드 보완 후 이벤트·방문·백업 관련 15개 재검사 통과.
- 전체 검사: 1,129개 통과·24개 조건부 생략, Windows 기본 cp949 인코딩에 따른 기존 검사 7개 실패.
  실패 7개는 `python -X utf8 -m pytest --lf ...`로 모두 재통과. 단일 전체 실행의 실패를 숨겨서 전체 통과로 표시하지 않는다.
- 프론트 5e29e44 빌드 통과. 실제 팀 HTTPS의 제공 JS와 빌드 일치, 입력/목록/TBM 3개 화면 열림·브라우저 미처리 오류 0 확인.
  새 2단계 작성 화면 전체 저장/다운로드 시나리오 및 실제 프론트 이벤트 전송 시험은 별도 남음.
- 현재 PC 계정 DB를 비공개 백업하고 새 이벤트 테이블 추가 전후 기존 테이블 전체 행 보존 확인. 업무 DB 변경 없음.
- 배포 후 합성 이벤트 검증은 작업 공간 `output/step-events-1116/verification.json`에 별도 기록한다.
  합성 자료의 flow_version은 backend-ops-v1이며 실제 UX 분석에서 제외한다.
- 실제 팀 HTTPS·MySQL 합성 시험에서 같은 이벤트 동시 4회 중 신규 1건, 재전송 중복 방지,
  완료 이벤트 포함 2건·최종 활성 8,000ms·JSON/CSV 조회를 확인했다. 실제 사용자 행동 시험은 아니다.
- 게이트웨이가 CSV 페이지 이동 헤더 X-Next-After와 측정/시간 기준 헤더를 전달하도록 보완했다.
