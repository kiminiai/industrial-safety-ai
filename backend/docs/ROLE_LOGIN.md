# 관리자·실무자 로그인 DB

> 2026-11-17 사용자 결정: 로그인 화면은 프론트 담당이며 백엔드는 `worker`(실무자)와 `admin`(관리자) 두 역할을 준비한다. 아래 `risk_login_20261116`은 매장 PC 기록이다. 집 PC는 별도 이름의 DB를 준비하며 실제 적용 결과는 [집 PC 로그인 인계](HOME_ROLE_LOGIN_20261117.md)에 기록한다.

업무 DB와 분리된 MySQL risk_login_20261116에 계정·암호 해시·세션·역할·알림·이벤트를 관리한다. 기존 계정 DB는 읽기 전용으로 백업·이관하고 그대로 남긴다. 초기 관리자 safemate_admin, 실무자 safemate_worker를 생성하며 암호는 서버의 비공개 login-accounts.json에만 저장한다. 암호를 Git·로그·공유 메시지에 넣지 않는다. 관리자·실무자는 같은 사용자 테이블의 role로 구분하며 역할마다 서로 다른 사용자 테이블을 만들지 않는다.

POST /api/v1/auth/login: username/password/role(admin 또는 worker, 선택)을 보낸다. role은 진입 역할 확인용이며 DB 역할과 다르면 401이다. 응답의 access_token, expires_at, user.role을 사용한다. subsequent 요청은 Authorization: Bearer <access_token>. 토큰은 8시간, DB에는 토큰 해시만 보관하고 역할은 매번 DB에서 확인한다. 프론트나 헤더의 임의 역할을 신뢰하지 않는다.

GET /api/v1/auth/me는 현재 로그인 사용자, POST /api/v1/auth/logout은 해당 토큰 폐기다. 관리자 API·권한 변경·알림 발송·관리자 추출 기능은 admin만 허용하며 worker는 403이다. 기본 평가표 작성·조회 등 팀 공유 업무는 기존 규칙을 유지한다. 사용자별 문서 소유권 분리나 다중 고객사 격리는 이번 범위가 아니다.

팀 게이트웨이는 기존 Tailscale 접속을 유지한다. PASSWORD_LOGIN_ENABLED=1에서 Authorization을 보내면 암호 로그인 세션이 우선하며, 잘못되거나 만료된 토큰을 Tailscale 관리자 권한으로 대체하지 않는다. 토큰을 생략한 기존 팀 화면은 종전 Tailscale 식별을 사용한다. 로그인 화면은 프론트에서 연결할 수 있도록 API만 구현한다. 공개 인터넷 배포는 하지 않는다.

이관 시 기존 사용자·알림·행동 로그를 보존하고 암호 세션은 폐기한다. runtime-paths.json의 password_login_enabled/access_enforced를 켜고 비공개 AUTH_DATABASE_URL만 새 DB로 전환한다. 업무 DB와 프론트·분석 소스는 바꾸지 않는다. 스크립트는 기존 DB 이름이나 존재하는 대상 DB를 덮어쓰지 않는다.

## 프론트 연결 계약 · 11/17

1. 같은 팀 HTTPS 출처에서 `GET /api/v1/capabilities`를 읽는다. `user_access`의 역할·로그인 URL·모드·8시간 세션 수명을 확인한다. 서버 프로젝트 키를 프론트 코드에 넣지 않는다.
2. `POST /api/v1/auth/login`에 `username`, `password`, 선택한 `role`(`worker` 또는 `admin`)을 보낸다. 반환된 `user.role`을 기준으로 화면을 선택한다. 요청한 역할과 DB 역할이 다르면 401이며 권한을 올려 주지 않는다.
3. 이후 모든 API에 `Authorization: Bearer <access_token>`을 보낸다. `GET /api/v1/workspace`의 `permissions`로 관리자 현황, 사용자 관리, 알림 발송, 평가표 출력, 분석용 이벤트 추출 권한을 확인한다. 이 목록은 역할 권한이며 기능 활성 여부는 `capabilities`를 함께 확인한다.
4. 로그아웃은 `POST /api/v1/auth/logout` 호출 후 화면의 토큰을 폐기한다. 만료·폐기 토큰의 401에서는 로그인을 다시 받는다. 토큰을 URL에 넣거나 오류 후 관리자 계정으로 대체하지 않는다. 403은 권한 부족이므로 요청을 반복하지 않는다.

`backend/clients/risk-api.mjs`의 `login/currentUser/logout/workspace`와 `getAccessToken` 콜백을 사용할 수 있다. 계정·역할 데이터는 서버 DB에 있으며 프론트 `.env`의 ID/암호 비교로 대체하지 않는다. 새 로그인 화면·브라우저 토큰 저장 방식은 프론트 담당 범위다.

필수 로그인 모드에서도 `/api/v1/capabilities`와 `/ready`는 앱 로그인 전에 확인할 수 있다. `/ready`는 업무 인증 라우터 밖의 상태 확인 경로다. `/api/v1/workspace`, `/api/v1/sites` 등 보호 업무 API는 로그인 성공 후 토큰을 전달해야 한다. 기존 문서의 `/ready`가 필수 모드에서 401이라는 설명을 정정한다. 최신 프론트 연결 여부와 실제 두 역할 출력 시험 결과는 [11/17 후속 검증 인계](ROLE_WORKFLOW_VERIFICATION_20261117.md)에 기록했다.

| 기능 | worker | admin |
|---|---|---|
| E5 검색, 평가표 작성·저장·조회 | 허용 | 허용 |
| 평가표 Excel/CSV | 거절(권한 적용 시) | 허용 |
| TBM 준비·PPTX | 허용 | 허용 |
| 관리자 현황·계정 관리·작성 요청 알림 | 거절 | 허용 |
| 본인 알림함·읽음·행동 이벤트 기록 | 허용 | 허용 |
| 분석용 전체 이벤트 추출 | 거절 | 허용 |

## 화면 연결 전후 인증 모드

- `password_login_enabled=true`, `access_enforced=true`, `password_login_required=false`: 로그인 토큰이 있으면 그 계정 역할을 적용한다. 토큰이 없으면 기존 승인 팀원의 Tailscale 식별을 사용한다. 이는 로그인 강제 상태가 아니다. 잘못된 토큰은 언제나 거절한다.
- 프론트 연결·공동 검증 후 `password_login_required=true`: 업무 API는 비밀번호 로그인 세션이 반드시 필요하다. Tailscale 식별만으로 업무 API에 들어갈 수 없다. `/capabilities`와 `/auth/login`은 로그인 전에도 접근하되 기존 팀 게이트웨이·프로젝트 키 경계는 유지한다.
- 필수 로그인 모드인데 로그인 활성화·업무 인증·계정 DB 설정이 빠지면 서버 시작을 거절한다. 설정 파일 변경만으로 실행 중 서버가 바뀌지는 않는다. 백엔드 전용 재시작 및 로그인 검증이 필요하다.

프로비저닝 도구는 기존 비공개 `mysql_root` 설정 또는 `--root-env-file <기존 MySQL .env 경로>`를 사용할 수 있다. 후자는 동일한 `127.0.0.1`·포트를 확인하고 기존 관리자 암호를 읽으며 실행 설정에 복사하지 않는다. 재실행으로 계정 파일/기존 DB를 덮어쓰지 않는다.
