# 관리자·알림 연결 보완 · 2026-11-16

사용자 요청에 따라 backend/ 내부만 수정했다. 기존 프론트 소스·빌드·다른 파트는 변경하지 않는다. 따라서 이번 작업으로 기존 앱에 관리자 메뉴나 알림 패널이 추가되는 것은 아니다.

- GET /api/v1/workspace: 서버가 식별한 사용자, 역할별 관리자 진입 가능 여부와 API 주소, 알림 목록·SSE 주소. 역할별 UI 표시는 안내이며 각 API 권한 검사는 유지한다.
- GET /api/v1/admin/overview: 관리자 전용 draft/saved 건수·활성 실무자 수. 문서 저장 상태이며 안전성·승인·현장 이행 지표가 아니다. 업무 DB와 계정 DB의 하나의 원자적 스냅샷은 아니다.
- 미완료 평가표 목록 및 개인 알림 목록: 기존 items 유지, total/limit/offset 추가. unread_only=true의 total은 미확인 건수이며 unread_count는 개인 전체 미확인 수다.
- SSE: 브라우저 Last-Event-ID를 게이트웨이가 전달하고 해당 번호 이후부터 재개한다. after와 함께 전달하면 큰 값을 사용한다. 재개 번호는 수신자 권한을 바꾸지 않으며 읽음 처리도 하지 않는다.
- 기존 알림 전송: POST /api/v1/notifications/reminders, 관리자만 활성 실무자에게 작성중 평가표 알림 전송. 평가표 expected_version과 Idempotency-Key 필요. 개인 목록·읽음·SSE는 본인 범위만 유지한다.

앱 화면 연결에 남은 작업은 workspace 기준 메뉴 표시, 관리자 집계/미완료 목록, 수신자 선택·명시 전송, 개인 알림 패널·읽음·EventSource 연결이다. 백엔드만 수정하라는 범위를 지키기 위해 이 화면 작업은 하지 않았다. OS 푸시·외부 메신저 전송도 없다.

합성 계정 시험에서 역할 거절, 집계·목록 건수, 개인 알림 수신, 읽음 재시도, 다른 수신자 접근 거절, SSE 재연결 및 게이트웨이 헤더 전달을 검증한다. 실서버 시험은 현재 사용자의 읽기 전용 연결과 기존 위험성평가/TBM 화면 흐름을 확인하며 팀원에게 알림을 발송하지 않는다.

## 백엔드 제공 연결 클라이언트

`backend/clients/risk-api.mjs`에 workspace/currentUser/adminOverview/listIncompleteAssessments/listReminderRecipients/sendReminder/listNotifications/markNotificationRead/measureReview 메서드를 제공한다. 기존 createRiskApi의 sameOriginProxy 사용 방식을 유지한다. 게이트웨이에서는 Tailscale 본인 식별을 사용하며 임의 역할을 보내지 않는다. 별도 비공개 개발 환경에서만 선택적인 getAccessToken 함수로 메모리의 사용자 토큰을 제공할 수 있다. 토큰을 URL이나 파일에 저장하지 않는다.

capabilities.user_access.workspace_url로 진입 API를 찾을 수 있다. 수신자 목록에도 total/limit/offset을 제공해 50명 이후 누락을 피한다. 클라이언트의 assessmentUpdatePayload는 현재 조치 목록·대책 이행 기록을 깊은 복사로 보존한다. 프론트 소스에 이 파일을 복사하거나 기존 클라이언트를 교체하는 작업은 수행하지 않았다.
