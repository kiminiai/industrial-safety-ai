# 백엔드 권한·알림 API 초기 설계 · 2026-11-13

> 최신 결정(2026-11-17): 사용자가 `worker`·`admin` 로그인 DB 구성을 요청했다. 로그인 화면은 프론트 담당이며 최신 백엔드 규격은 [ROLE_LOGIN.md](ROLE_LOGIN.md), 집 PC 적용 결과는 [HOME_ROLE_LOGIN_20261117.md](HOME_ROLE_LOGIN_20261117.md)를 따른다. 아래 내용 중 로그인 미사용·미배포 상태는 당시 기록이다.

## 요구사항과 구현 범위

기준: [요구사항 정의서(다경)_기능구체화](https://docs.google.com/spreadsheets/d/18kSq5qEN11qTe1cbc4baklQsGDjF8-L6XnXUng2T0Eo/edit), 6~7행(ID·비밀번호, 관리자·실무자 구분), 20~27행(평가표 목록·미완료 확인·대상 선택·알림·Excel).

백엔드에서 로그인, 서버 역할 확인, 관리자 계정 생성·권한 변경·비활성화, 미완료 평가표 조회, 지정 실무자 알림, 개인 알림함·읽음·실시간 SSE 전달을 구현했다. 프론트·분석 소스는 수정하지 않았다. 제출·승인 업무 흐름은 이 변경에 포함하지 않았다.

미완료는 `document_state=draft`이며 안전조치 미완료나 승인 거절을 뜻하지 않는다. 알림은 작성 요청일 뿐 평가표나 안전조치 상태를 변경하지 않는다. 수신자는 관리자가 활성 실무자 계정 중 지정한다. 작업 담당자를 자동 추정하지 않는다.

## API 계약

모든 경로 앞에 `/api/v1`을 붙인다. 기존 프로젝트 키 보호를 유지한다. 로그인 이외의 아래 API는 서버 발급 `Authorization: Bearer <access_token>`이 필요하다. 관리자 여부는 매 요청 DB에서 확인하며 브라우저 role 값을 신뢰하지 않는다.

| 메서드·경로 | 권한·내용 |
|---|---|
| POST /auth/login | username, password → access_token 및 사용자 정보 |
| GET /auth/me | 본인 정보 |
| POST /auth/logout | 현재 세션 폐기 |
| POST /admin/users | 관리자; username, password(12~256자), display_name, role |
| GET /admin/users?role=worker | 관리자; 활성 수신자 목록, limit/offset |
| PUT /admin/users/{user_id} | 관리자; role, active, expected_role, expected_active. 변경 시 대상 세션 폐기, 마지막 활성 관리자 보존 |
| GET /admin/assessments/incomplete | 관리자; 작성중 평가표, limit/offset |
| POST /notifications/reminders | 관리자; assessment_id, expected_version, recipient_ids. Idempotency-Key 필수 |
| GET /notifications | 본인 알림만, unread_count, unread_only·limit·offset |
| PUT /notifications/{notification_id}/read | 본인 알림 읽음; 타인 알림 404 |
| GET /notifications/events?after=0 | 본인 SSE 스트림. once=true는 유한 조회·시험용 |

알림 요청의 `Idempotency-Key`는 8~100자의 영문·숫자·밑줄·점·콜론·하이픈이다. 같은 요청 재시도는 기존 결과를 반환하고, 다른 내용으로 재사용하면 409다. 평가표 버전 불일치·저장 완료 평가표도 409다. 본문 수신자 중복·비활성 계정·관리자 수신자는 거절한다.

SSE는 Authorization 헤더를 보내는 fetch 스트림으로 연결한다. 브라우저 기본 EventSource는 임의 헤더를 지원하지 않으므로 토큰을 URL에 넣지 않는다. 마지막 sequence를 after에 사용한다. 세션 만료·로그아웃 시 재인증한다. 사설 팀 게이트웨이는 스트림을 중계한다. 로컬 frontend_preview_proxy는 응답을 모아서 전달하므로 무한 SSE 미리보기에는 사용하지 말고 일반 알림함 조회 또는 팀 게이트웨이를 사용한다.

## 설정·계정 준비

업무 DB와 별도의 MySQL 계정·알림 DB를 사용한다. 기존 업무 DB에 추가 테이블을 넣지 않는다. DB는 기존 검증 규칙과 같은 utf8mb4_0900_bin/InnoDB로 준비한다.

- AUTH_API_ENABLED=1: 계정·알림 API 사용
- AUTH_DATABASE_URL: 별도 mysql+pymysql 연결값, Git 외부 비공개 설정에 보관
- AUTH_ENFORCEMENT_ENABLED=1: 기존 업무 API에도 개인 세션 필수, 평가표 Excel/CSV는 관리자만 허용
- 전체 업무 강제 인증은 기본 0이다. 이 경우 새 관리자·알림 API 자체의 권한 검사는 유지되지만 기존 업무 API는 종전 프로젝트 키 방식으로 동작한다. 권한 적용 완료로 보고하면 안 된다.

기존 런처는 runtime-paths.json의 access_enabled/access_enforced와 private-config.json의 auth_database_url을 읽는다. 새 설정은 실행 중인 프로세스를 자동으로 바꾸지 않는다.

backend 디렉터리에서 운영 Python으로 실행:

```powershell
python -m scripts.access_admin init --private-config <비공개설정파일>
python -m scripts.access_admin bootstrap-admin --private-config <비공개설정파일> --username <관리자ID>
python -m scripts.access_admin check --private-config <비공개설정파일>
python -m scripts.access_admin backup --private-config <비공개설정파일> --output <Git외부새백업파일>
```

bootstrap-admin은 최초 활성 관리자가 없을 때만 허용하며 비밀번호는 화면 비표시 입력이다. 팀원 이메일이나 Tailscale 승인을 앱 비밀번호·관리자 권한으로 자동 전환하지 않는다. 이후 관리자가 API로 실무자 계정을 만든다. 비밀번호는 scrypt 해시, 세션은 토큰 해시만 DB에 저장한다. 세션 8시간, 연속 로그인 실패 5회/5분 제한이다.

## 검증과 남은 연결

전체 회귀시험: 938개 통과, 2개 조건부 생략. 기존 Starlette/AnyIO 폐기 예정 경고 1건.

자동 시험: 로그인·위조 역할·타인 알림 접근·중복 요청·버전 충돌·계정 비활성화·마지막 관리자 보호·세션 만료·로그아웃·관리자 출력 제한·게이트웨이 인증 헤더 및 SSE 중계를 확인한다.

실제 MySQL의 격리된 합성 업무/계정 DB에서 로그인 → 관리자 작성 요청 → 실무자 알림함 → SSE → 읽음 → 로그아웃까지 확인했다. 중복 요청과 실무자의 관리자 기능 거절도 확인했다. 합성 계정은 종료 후 비활성화했다. 기존 risk_dev 업무 데이터와 팀원 계정은 변경하지 않았다.

이 변경 작성 시점의 테스트 서버는 종전 프로세스다. 신규 인증 DB 스키마·운영 관리자 계정·실행 설정을 적용하고 백엔드/게이트웨이를 재시작한 뒤 실사용 연결을 해야 한다. 프론트 로그인·알림 UI 연결은 프론트 담당자가 결정한다. 해당 연결 전에 전체 업무 인증을 강제해 기존 팀원 테스트를 막지 않는다.

브라우저/OS Web Push, 이메일·Discord 발송은 구현하지 않았다. 응답의 external_push_sent=false를 유지한다. 서비스 내부 알림 저장·SSE 전달을 외부 푸시 완료로 보고하지 않는다. 브라우저 알림 권한·서비스 워커는 프론트 협의가 필요한 별도 작업이다.

계정 DB 백업은 비밀번호 해시·세션 해시 등 민감 정보를 포함하므로 Git에 올리지 않는다. 기존 업무 백업에는 계정 DB가 포함되지 않는다. 집 PC 이전 시 이 DB와 비공개 설정도 별도로 이전·검증해야 한다. 후속으로 별도 빈 DB만 대상으로 하는 복원 도구를 구현했다. [ACCESS_DB_RESTORE.md](ACCESS_DB_RESTORE.md)를 따른다.
