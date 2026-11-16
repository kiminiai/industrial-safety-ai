# 관리자·실무자 로그인 DB

업무 DB와 분리된 MySQL risk_login_20261116에 계정·암호 해시·세션·역할·알림·이벤트를 관리한다. 기존 계정 DB는 읽기 전용으로 백업·이관하고 그대로 남긴다. 초기 관리자 safemate_admin, 실무자 safemate_worker를 생성하며 암호는 서버의 비공개 login-accounts.json에만 저장한다. 암호를 Git·로그·공유 메시지에 넣지 않는다. 관리자·실무자는 같은 사용자 테이블의 role로 구분하며 역할마다 서로 다른 사용자 테이블을 만들지 않는다.

POST /api/v1/auth/login: username/password/role(admin 또는 worker, 선택)을 보낸다. role은 진입 역할 확인용이며 DB 역할과 다르면 401이다. 응답의 access_token, expires_at, user.role을 사용한다. subsequent 요청은 Authorization: Bearer <access_token>. 토큰은 8시간, DB에는 토큰 해시만 보관하고 역할은 매번 DB에서 확인한다. 프론트나 헤더의 임의 역할을 신뢰하지 않는다.

GET /api/v1/auth/me는 현재 로그인 사용자, POST /api/v1/auth/logout은 해당 토큰 폐기다. 관리자 API·권한 변경·알림 발송·관리자 추출 기능은 admin만 허용하며 worker는 403이다. 기본 평가표 작성·조회 등 팀 공유 업무는 기존 규칙을 유지한다. 사용자별 문서 소유권 분리나 다중 고객사 격리는 이번 범위가 아니다.

팀 게이트웨이는 기존 Tailscale 접속을 유지한다. PASSWORD_LOGIN_ENABLED=1에서 Authorization을 보내면 암호 로그인 세션이 우선하며, 잘못되거나 만료된 토큰을 Tailscale 관리자 권한으로 대체하지 않는다. 토큰을 생략한 기존 팀 화면은 종전 Tailscale 식별을 사용한다. 로그인 화면은 프론트에서 연결할 수 있도록 API만 구현한다. 공개 인터넷 배포는 하지 않는다.

이관 시 기존 사용자·알림·행동 로그를 보존하고 암호 세션은 폐기한다. runtime-paths.json의 password_login_enabled/access_enforced를 켜고 비공개 AUTH_DATABASE_URL만 새 DB로 전환한다. 업무 DB와 프론트·분석 소스는 바꾸지 않는다. 스크립트는 기존 DB 이름이나 존재하는 대상 DB를 덮어쓰지 않는다.
