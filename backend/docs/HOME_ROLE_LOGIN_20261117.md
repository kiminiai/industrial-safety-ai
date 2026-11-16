# 집 PC 관리자·실무자 로그인 준비 · 2026-11-17

로그인 화면은 프론트 담당이다. 백엔드는 `worker`(실무자), `admin`(관리자) 두 역할의 DB·인증·권한을 준비한다. [API와 역할별 연결 규격](ROLE_LOGIN.md)을 따른다. 프론트·분석 코드는 수정하지 않는다.

후속 최신 확인: [두 역할 전체 저장·TBM 변경·PPTX 검증 인계](ROLE_WORKFLOW_VERIFICATION_20261117.md). 프론트 통합본과 작업 브랜치를 모두 읽었으며 실제 로그인 API 연결은 아직 없다. 아래는 최초 구축 기록이다.

## 구현·자동 검증

- 기존 별도 접근 DB에서 새 로그인 DB로 사용자·알림·행동 이벤트·미완성 TBM 입력을 보존한다. 기존 DB를 덮어쓰지 않으며 복원한 기존 비밀번호 세션은 폐기한다.
- 로그인 전 capabilities에 연결 URL·모드·세션 수명을 제공하고 workspace에 역할별 기능 권한을 제공한다.
- 로그인 화면 연결 전에는 기존 승인 팀원 접속과 비밀번호 세션을 병행한다. 화면 연결 후 사용할 로그인 필수 모드를 추가했다. 필수 모드에서 토큰 생략·변조·폐기는 401이며 Tailscale 관리자 식별로 대체하지 않는다.
- 기존 로컬 MySQL 관리자 설정 파일을 읽어 집 PC에서도 로그인 DB를 준비하도록 도구를 보완했다. 암호는 명령 인자·Git·로그에 출력하지 않는다.
- 관련 백엔드 시험 65개, 백엔드 제공용 클라이언트 시험 12개 통과. 초기 시험 요청에서 Excel 필수 `expected_version`을 빠뜨린 문제를 바로잡고 최종 시험을 통과했다.

## 운영 적용

집 PC `DESKTOP-QTP7F26`의 MySQL에 **risk_login_current_20261117**를 구축하고 팀 HTTPS에 백엔드 **bdeb2ba68291647f10714d6df520c4dca7f97cee**를 배포했다. 접속 주소는 https://desktop-qtp7f26.tailf0cb1c.ts.net 이다. 이후 문서 갱신 커밋과 실행 코드 커밋은 구분한다.

기존 `risk_access_current`의 9개 테이블을 새 DB에 복원하고 기존 팀원 3명·알림·행동 이벤트·미완성 입력의 모든 행을 보존했다. 원래 DB는 그대로 남겼으며 구축 전후 내용이 동일함을 확인했다. 업무 DB 19개 테이블의 기존 모든 행, 프론트 체크아웃·제공 파일, 팀 주소·접속 허용 명단·모델 설정도 보존했다.

초기 앱 계정은 `safemate_admin`(admin), `safemate_worker`(worker)다. 무작위 초기 암호는 이 PC의 `C:\Users\wlsdu\SafeMate\TeamServer\login-accounts.json`에만 저장했고 Git·로그·WBS에 넣지 않았다. DB에는 scrypt 암호 해시와 세션 토큰 해시만 저장한다. 이 파일은 프론트 번들이나 공용 시트에 복사하지 않는다. 실제 계정별 운영은 관리자 계정 API를 사용한다.

## 실제 검증 결과

| 확인 항목 | 결과 |
|---|---|
| admin/worker 로그인·현재 사용자·workspace | 모두 성공, DB 역할과 기능 권한 일치 |
| worker가 admin 역할로 로그인 시도 | 401 거절 |
| worker의 관리자 현황·사용자 생성 | 403 거절 |
| worker 실제 E5 검색→평가표 저장·재조회 | 성공, 선택한 원본 위험요인 연결 |
| 같은 평가표 Excel/CSV | worker 403, admin 다운로드·내용 확인 성공 |
| worker TBM 준비→템플릿→PPTX | 9장, 저장 문서와 본문/버전 대조 성공 |
| 로그아웃 후 토큰·잘못된 토큰 | 401, 기존 Tailscale 관리자 권한으로 대체하지 않음 |
| 기존 실제 Chrome 흐름 | E5→LLM→평가표 저장·Excel→TBM 변경→8장/10장 PPTX 통과 |
| 이전 자료 보존 | 기존 업무·접근 자료 모두 보존; 명시적 시험 평가표/TBM 각 2건 추가 |

`scripts.check_role_login --verify-workflow`와 저장소의 기존 `check_team_workflow.cjs`로 검증했다. 알림을 팀원에게 보내지 않았고 로그인 화면은 수정하지 않았다.

현재 `password_login_enabled=true`, `access_enforced=true`, **password_login_required=false**다. 로그인 토큰을 보내면 해당 역할의 권한을 적용하며, 토큰이 없는 기존 화면은 승인된 Tailscale 사용자 식별을 유지한다. 따라서 현재 서비스 전체가 비밀번호 로그인 필수 상태인 것은 아니다. 필수 모드의 토큰 생략 차단은 자동 시험으로 확인했으며 실제 팀 서버 전환은 프론트 로그인 연결 후 공동 검증 단계다.

증거: 작업 공간 `output/role-login-1117/deployment-verification.json`, 서버 비공개 `login-checks/role-verification.json` 및 `role-workflow/`, 실제 Chrome `deploy-verifications/verification-WmPxeJ/verification.json`. 계정·업무 백업은 서버 비공개 폴더에 보관했다.

남은 범위: 프론트 로그인 화면·세션 처리 연결, 연결 후 로그인 필수 모드 전환과 팀원별 공동 시험. 사용자별 평가표 소유권 분리·고객사 다중 격리·제출/승인 흐름은 이번 두 역할 로그인 구축과 별도다.

## WBS 반영

공유 WBS의 백엔드 10개 행(21·23·60·61·74·76·81·82·89·92) 상태·근거 링크를 갱신했다. 로그인 항목 Z76은 DB/계정 구성·인증/역할 API·실제 HTTPS 검증 3단계 완료로 `=3/4`를 기록하고, 프론트 연결 후 필수 모드 전환·공동 검증은 남은 단계로 구분했다. 다른 담당자 행·일정·달력 수식·시각 서식은 유지했다. 수정 후 2,184개 셀 대조 및 Google Sheets 화면 검수를 완료했다. 작업 공간의 `output/role-login-1117/wbs-change.json`, `wbs-verification.json`에 기록했다.
