# 관리자 작성 요청 알림 API 연결 (2026-11-17)

사용자가 이번 알림 연결 범위의 프론트 수정을 허용했다. 운영 기반 2c2b7ab에 알림만 수정한 별도 fix/notification-api-1117 브랜치다. 보류된 9bf5324의 위험요인 편집/삭제 변경을 운영에 배포하지 않는다.

## 변경

- AssessmentListPage: VITE_ADMIN_ID/VITE_WORKER_ID 및 localStorage 알림 발송 제거. 작성 중인 평가표에서 DB의 활성 워커를 조회하고 수신자를 명시적으로 선택한다. 선택하지 않으면 발송할 수 없다.
- ReminderDialog: GET /api/v1/admin/users?role=worker 페이지 조회, POST /api/v1/notifications/reminders. assessment_id/expected_version/recipient_ids와 Idempotency-Key를 보낸다. 같은 내용의 실패 재시도는 같은 키를 유지한다. 다른 문서 버전은 409 안내 후 목록 재확인을 요구한다. 클라이언트가 sender/role을 지정하지 않는다.
- Header: GET /api/v1/notifications로 서버 알림·미확인 개수를 표시한다. 화면이 보이고 알림창이 닫혀 있을 때 15초 간격, 창을 열 때/수동 새로고침 때 갱신한다. 알림창에는 더 보기 페이지 조회를 제공한다. SSE/OS 알림/외부 푸시 구현은 아니다.
- 알림 클릭: 실제 평가표 최신 버전을 GET한 후 PUT /api/v1/notifications/{id}/read를 호출하고 기존 편집 규격으로 연다. localStorage의 가상 평가표를 찾지 않는다. 없는/권한 없는 문서는 오류를 표시하며 읽음으로 먼저 바꾸지 않는다.
- 모든 요청은 기존 로그인 토큰과 같은 출처 프록시를 사용한다. 프론트 수신자 선택을 우회해도 서버 관리자 권한/수신자 범위 검사는 유지된다.

## 검증

프론트 단위 30개, 백엔드 알림/권한/게이트웨이 38개 통과. 별도 UI에서 실제 API/MySQL의 검증 계정만 사용해 수신자 명시 선택, 발송 응답 유실 후 같은 키 재시도→1건, 자동 배지 갱신, 수신함, 읽음 보존, 실제 평가표 이동, 다른 워커 알림 격리, 워커 발송 403, 오래된 버전 409를 확인했다. 실제 팀원에게는 보내지 않았다.

로그인/로그아웃/권한, 기존 실제 E5·LLM·평가표 저장·Excel·TBM PPT·퍼널 DB/KPI 집계 회귀도 통과했다. 상세 운영 결과는 tests/results/notifications_20261117.json에 기록한다. 비밀번호·토큰·원본 기업 자료는 Git에 넣지 않는다.
