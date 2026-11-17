# 다경님 인계 — 별도 로그인 없는 알림 API · 2026-11-13

> 11/17 후속: [관리자 포함 수신·운영 검증](DRAFT_SPEED_NOTIFICATION_20261117.md). 현재 승인 팀원은 모두 서비스 관리자다. 수신 대상은 `role=all`로 조회할 수 있고 활성 관리자도 수신 가능하다. 아래 11/13 기록의 '실무자만 수신/관리자 수신 불가' 제한은 현행 정책이 아니다. 프론트 코드는 이번 보완에서 수정하지 않았다.

> 2026-11-14 현재 PC의 주소·새 저장소·검증 상태는 [현재 PC 인계](CURRENT_PC_ACCESS_20261114.md)를 우선 확인한다. 아래의 이전 PC 기록과 구분한다.

## 현재 적용 방식

별도 로그인 기능을 사용하지 않는다는 도준님 지시에 따라 서버를 적용했다. 로그인 화면·ID/비밀번호 입력·프론트 계정 설정은 필요 없다. 기존 승인된 Tailscale 접속 정보를 게이트웨이가 검증하고 짧은 유효기간의 서버 서명으로 백엔드에 전달한다. 브라우저가 보낸 사용자·역할·서명 헤더는 신뢰하지 않는다.

테스트 주소: https://desktop-dvrjegp.tailf0cb1c.ts.net

도준님은 알림 관리자, 기존 승인 팀원은 실무자 수신자로 매핑했다. 이는 알림 권한용 내부 식별이며 새 앱 로그인 계정·비밀번호를 전달하지 않는다. 실제 이메일·비밀 서명값은 Git에 넣지 않는다. Tailscale 승인만 받고 서버 알림 구성원 등록이 없는 신규 인원은 별도 등록이 필요하다.

기존 검색·초안·저장·출력은 기존 방식으로 유지한다. `workflow_enforced=false`, `identity_mode=tailscale`이다. 알림용 관리자·실무자 권한을 기존 모든 업무에 적용 완료한 것으로 해석하면 안 된다. `/auth/login`, `/auth/logout`, 비밀번호 계정 생성은 이 서버 모드에서 비활성이다.

## 프론트 연결 순서

팀 HTTPS 주소와 같은 출처에서 상대 경로로 요청한다. 프론트에 프로젝트 키·비밀값·Bearer 토큰·Tailscale 이메일을 넣지 않는다. 게이트웨이가 자동으로 식별한다. 프론트의 화면·버튼·알림 표시 방식은 다경님이 결정한다.

```javascript
// 로그인 화면을 추가하지 않는다.
const me = await fetch('/api/v1/auth/me').then(r => r.json());
const inbox = await fetch('/api/v1/notifications').then(r => r.json());
// me.role: admin / worker; inbox: { items, unread_count }
```

관리자만 수신자·작성중 평가표를 조회하고 작성 요청을 보낼 수 있다.

```javascript
const recipients = await fetch('/api/v1/admin/users?role=worker').then(r => r.json());
const documents = await fetch('/api/v1/admin/assessments/incomplete').then(r => r.json());
// items에서 선택한 최신 평가표와 수신자 user_id를 사용한다.
const response = await fetch('/api/v1/notifications/reminders', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() },
  body: JSON.stringify({
    assessment_id: selected.assessment_id,
    expected_version: selected.version,
    recipient_ids: selectedRecipientIds
  })
});
if (!response.ok) throw new Error(`알림 요청 실패: ${response.status}`);
```

같은 요청을 재시도할 때는 같은 Idempotency-Key를 유지한다. 새 요청은 새 키를 사용한다. 수신자는 활성 실무자만 가능하며 중복 지정은 거절한다. 관리자 본인은 수신 대상이 아니다. 평가표 버전 불일치·작성중이 아닌 문서는 409이므로 재조회한다. 실무자의 관리자 요청은 403이다.

```javascript
await fetch(`/api/v1/notifications/${notificationId}/read`, { method: 'PUT' });
```

읽음 처리는 본인 알림만 가능하다. 알림의 assessment_id로 기존 상세 화면에 연결하면 된다. 알림을 읽거나 보내도 평가표 완료·안전조치 완료로 바뀌지 않는다.

실시간 갱신은 `/api/v1/notifications/events?after=<마지막sequence>` SSE를 사용할 수 있다. 현재 Tailscale 모드에서는 별도 토큰 없이 같은 출처의 EventSource가 가능하다. `notification` 이벤트의 JSON을 처리하고 sequence로 중복을 제거한다. 재접속할 때 마지막 sequence를 after에 전달한다. `auth_expired`는 권한 변경으로 처리하고 연결을 종료한다. 첫 연결 전 알림함을 조회한다. `once=true`는 유한 시험용이다. 무한 SSE는 응답을 버퍼링하는 로컬 frontend_preview_proxy 대신 팀 게이트웨이에서 확인한다. 일반 알림함 조회 방식도 가능하다.

## 검증 결과와 한계

최종 백엔드 전체 회귀시험 940개 통과, 2개 조건부 생략. 기존 Starlette/AnyIO 경고 1건.

- 실제 팀 HTTPS로 본인 식별 200 확인.
- 실행 중인 게이트웨이에서 도준님 관리자, 다경님·민석님 실무자 식별 및 본인 알림함 200, 실무자 관리자 기능 403 확인. 팀원 각자의 원격 브라우저 재확인까지 완료했다고 보고하지 않는다.
- E5 검색 200, 기존 저장본 조회·버전 지정 Excel 200 확인.
- 별도 로그인 없이 합성 시험 평가표 1건 저장 201 → XLSX 다운로드 200 → 합성 위험요인 셀 확인. 기존 업무 문서 수정 없음.
- 비밀번호 로그인 404, 서명 없는 직접 알림 API 401, SSE 유한 응답 200 확인.
- 실제 팀원에게 시험 알림은 보내지 않았다. 발송·중복 방지·읽음은 격리 MySQL 시험 및 자동 시험으로 검증했다.
- 프론트·분석 소스, 프론트 빌드, 모델·DB 프로세스는 변경하지 않았다. 백엔드 API와 게이트웨이만 재시작했다.

프론트에서 알림 조회·발송·읽음 UI를 연결하는 작업은 남아 있다. 브라우저/OS Web Push·이메일·Discord 발송은 미구현이며 `external_push_sent=false`다. 서비스 내부 알림 API 적용을 화면 연결 완료로 보고하지 않는다.

## 운영자 참고

Git 밖 private-config.json의 auth_database_url/team_identity_secret, runtime-paths.json의 access_enabled=true/access_enforced=false/team_identity_enabled=true, team-server.json의 team_identity_enabled=true를 적용했다. 기존 설정은 변경 전에 비공개 백업했다. 별도 risk_access_dev DB를 사용하며 기존 업무 DB 스키마는 바꾸지 않는다. 집 PC 이전 시 이 DB·구성원 매핑·비공개 설정도 옮겨 검증해야 한다. 비밀번호 bootstrap 명령은 현 운영 모드에 사용하지 않는다.
