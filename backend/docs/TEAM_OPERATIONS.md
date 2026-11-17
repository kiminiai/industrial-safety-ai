# 팀 테스트 서버 운영 도구 — 2026-11-12

2026-11-17 밤 최신 확인: [퍼널 순서 수정·집 서버 반영 및 협업 현황](ORDERED_FUNNEL_20261117.md). 최신 프론트 소스에는 로그인·알림 API 연결이 있으므로 아래 과거 미연결 기록과 구분한다. 집 서버의 제공 화면은 이번에 교체하지 않았다.

backend/ 폴더에서 설치된 백엔드 Python 환경으로 실행한다. 계정·DB 비밀번호·실제 주소는 비공개 설정에 보관한다.
새 자동 실행 일정, 원격 초대, 계정 권한 변경, 백업 외부 전송이나 기존 자료 삭제는 이 도구에서 수행하지 않는다.

2026-11-17 최신 운영: [업무 DB 별도 복원·출력 검증](BUSINESS_RESTORE_REHEARSAL_20261117.md)을 추가했다. 아래 과거 기록과 구분한다. 현재 두 역할 비밀번호 로그인 API와 기존 Tailscale 접속을 병행하며, 프론트 로그인 연결 전까지 비밀번호 로그인을 강제하지 않는다. 최신 계약은 [ROLE_LOGIN.md](ROLE_LOGIN.md)를 따른다.

## 연결 상태 점검

```powershell
python -m scripts.team_ops check --config "<비공개 폴더>/store-current-pc.json" --team-config "<비공개 폴더>/team-server.json"
```

MySQL·API 준비, 사설 HTTPS 연결, 프론트/API의 E5 버전 일치, 출력·관찰·TBM 경로,
설정한 코퍼스 SHA256과 원본 해시 일치, 로컬 모델 목록까지 16개 항목을 읽기 전용으로 확인한다.
모두 준비되면 종료코드 0, 미연결·불일치는 2다. 프로젝트 키는 로컬 API에만 전달하고 HTTPS 화면 쪽에는 보내지 않는다.
보고서에는 허용 계정 수만 표시하며 실제 로그인 이메일·비밀번호·DB 주소·원문은 표시하지 않는다.
이 검사는 모델 추론이나 실제 화면 생성·저장을 실행하지 않으며 해당 성공으로 표시하지도 않는다.

store-current-pc.json은 매장 실행기의 store.json과 같은 형식이며 현재 PC의 실제 DB·모델·API 포트를 가리킨다.
다른 PC에서 같은 파일명을 쓸 필요는 없다. 해당 설치의 준비된 store.json 경로를 지정한다.

## 11월 13일 추가 — 사설망 호스트 점검

기존 16개 검사에 Tailscale 실행 상태, 들어오는 연결 차단(ShieldsUp), 설정 주소와 현재 기기 이름 일치, HTTPS 443의 실제 게이트웨이 전달, Funnel 공개 여부의 5개 검사를 추가했다. 자체 HTTPS 요청이 성공하더라도 들어오는 연결이 차단돼 있으면 ready=false로 판정한다. 다른 PC의 설정을 이 PC에서 검사한 것처럼 표시하지 않도록 호스트 주소도 비교한다.

명령은 기존 check와 동일하다. CLI가 없거나 권한·시간 제한·응답 형식 문제로 설정을 확인하지 못하면 unavailable로 남기고 정상으로 판정하지 않는다. 실행하는 CLI는 status --json, debug prefs, serve status --json뿐이며 설정 변경·방화벽 개방·사용자 승인·프로세스 재시작은 하지 않는다. 계정·기기 이름·원시 CLI 출력은 결과에 표시하지 않는다.

현재 매장 서버에서 총 21개 읽기 전용 검사가 통과했다. 이는 모델 실제 생성, 브라우저 전체 흐름 또는 다른 팀원 PC의 접속 성공을 대신하는 검사가 아니다. 해당 시험은 별도 기록을 따른다.

## 11월 13일 추가 — 실제 제공 빌드·API 버전 확인

승인된 팀 계정으로 현재 사설 HTTPS 주소 뒤에 `/service-release`를 붙여 조회한다. 같은 게이트웨이 인증·Host·Origin 규칙을 사용하며 API 키나 사용자·서버 경로를 브라우저에 노출하지 않는다.

- gateway_commit: 게이트웨이 시작 시 깨끗한 백엔드 체크아웃의 커밋. 확인 불가면 null.
- running_backend_commit: 현재 실제 API 프로세스가 보고한 시작 커밋. 현재 Git HEAD로 대체하지 않는다.
- frontend_build_id: 게이트웨이 시작 시 실제 dist 파일들의 경로·내용으로 만든 SHA256 식별자. 프론트 소스 커밋이라고 추정하지 않는다.
- current_frontend_build_id와 frontend_matches_startup: 현재 dist가 시작 시점과 같은지 확인한다. 파일 변경·삭제, API 버전 조회 불가이면 ready=false 및 HTTP 503이다.
- ready=true는 화면 빌드가 시작 시점과 같고 API의 실행 커밋을 확인했다는 뜻이다. 원하는 커밋인지, 다른 팀원 접속·모델 생성·브라우저 캐시가 정상인지까지 뜻하지 않는다.

기존 Cache-Control: no-store는 유지하며 인증된 응답에 X-UI-Build 헤더를 추가했다. 운영 check에도 버전 점검을 연결해 직접 API의 커밋과 게이트웨이가 조회한 API 커밋을 대조한다. 기존 21개에 served_release가 추가돼 현재 총 22개다. CLI 실패·HTML 응답·오래된 API 식별자·빌드 변경을 정상으로 처리하지 않는다.

실제 매장 HTTPS에서 HTTP 200, 화면의 빌드 헤더와 식별자 일치, no-store, 운영 22개 통과를 확인했다. 게이트웨이·릴리스·중계·운영 관련 시험 84개 통과, 기존 시험 라이브러리 경고 1개다. 전체 백엔드 910개 시험을 이번 변경 후 다시 실행한 것으로 표시하지 않는다.

열려 있는 브라우저 탭의 JavaScript를 강제로 교체하거나 UI 버전 안내를 추가하지 않았다. 구버전 의심 시 이 주소와 배포 기록을 대조하고 페이지를 새로고침한다. 원격 프론트 소스를 바꾸거나 자동 pull·배포하지 않는다.

## 백업 생성

```powershell
python -m scripts.team_ops backup --config "<비공개 폴더>/store-current-pc.json"
```

설정 파일 옆 backups/에 시각과 임의 식별자를 붙인 JSON과 .manifest.json을 생성한다.
백업에는 원본 자료·평가표·수정 이력·초안 인용·설치된 TBM/현장 관찰 기록이 들어간다.
기존 파일을 덮어쓰지 않고 Git 체크아웃 내부의 백업 위치를 거부한다. 최대 검증 크기는 256 MiB다.
출력한 실제 파일 경로를 보관한다. 파일 기록과 동기화를 마친 뒤 다시 읽어 체크섬과 구조를 검증한다.
백업은 비공개 자료이므로 Git·단톡방 등에 올리지 않는다. 보관 기간에 따른 자동 삭제는 하지 않는다.

## DB 연결 없는 백업 검증

```powershell
python -m scripts.team_ops verify-backup --backup "<생성된 백업 JSON 경로>"
```

manifest의 파일명·크기·SHA256, 테이블별 해시, 승인된 테이블 구성·행 스키마·원본 출처 연결을 확인한다.
JSON과 manifest는 한 쌍으로 보관한다. 파일이 없거나 손상·불일치가 있으면 실패하며 임의로 수리하지 않는다.
이 명령은 DB에 연결하지 않는다. 정상 결과도 restore_tested=false로 표시한다.
실제 DB 복원은 별도 작업이다. 동작 중인 DB를 지우거나 덮어쓰는 자동 복원 기능은 추가하지 않았다.

## 이번 검증

- 합성 시험에서 기본·TBM·관찰·두 확장 조합의 백업 생성과 읽기 검증, 기존 DB 보존을 확인했다.
- 파일·테이블 해시·행 스키마·출처·테이블 누락/추가·manifest 불일치를 거부했다.
- 동일 파일명 충돌 시 기존 백업을 보존하며 검증 CLI가 DB에 연결하지 않는 것을 확인했다.
- 실제 팀 서버에서 연결 검사 16개가 통과했다. 실제 개발 DB의 19개 업무 테이블을 비공개 폴더에 백업했다.
- 해당 백업을 새 폐기용 MySQL 시험 DB에 복원해 19개 테이블의 전체 해시 일치와 반복 복원 보존을 확인했다.
  원본 개발 DB에는 복원을 실행하지 않았다. 실제 백업·복원 시험 DB 이름·행 내용은 Git에 포함하지 않는다.

개발 중 Git 확인은 작업 시작·중간 점검·게시 직전에 fetch로 수행한다.
작업 폴더가 깨끗하고 대상 브랜치가 맞을 때 pull --ff-only를 사용하며 다른 담당자의 변경을 자동 덮어쓰지 않는다.
별도 주기 실행 작업은 등록하지 않았다.

## 팀원 오류 신고 시 요청 번호

팀 게이트웨이는 모든 응답(접속 거부·연결 실패 포함)에 X-Team-Request-ID를 붙인다.
브라우저 개발자 도구의 Network에서 실패한 요청의 응답 헤더를 확인해 번호·발생 시각·진행 단계를 알려주면 된다.
비공개 runtime 폴더의 team-gateway.log에서 같은 request_id로 조회한다.
기록은 서버 생성 번호·요청 방식·고정 라우트 이름·상태 코드·소요시간만 포함한다.
이메일·IP·검색어·본문·URL/쿼리·프로젝트 키·외부 예외 내용은 기록하지 않는다.
기존 백엔드 X-Request-ID와 다운로드 응답은 유지한다. 팀원 PC의 실제 동작 확인을 대신하지 않는다.

2026-11-12 요청 추적 추가 검증: 게이트웨이 21개, 전체 회귀 812개 통과·2개 건너뜀.
실제 사설 HTTPS 응답의 요청 번호와 서버 로그 일치, 연결 점검 16개 통과를 확인했다.

## 팀원 PC의 접속 실패 진단

Python이 설치된 팀원 PC에서는 추가 패키지·프로젝트 키 없이 아래 명령을 실행한다. URL은 운영자가 전달한 실제 팀 서버 주소로 바꾼다.

```powershell
python backend/scripts/check_team_access.py --url https://<기기명>.<tailnet>.ts.net
```

DNS_LOOKUP_FAILED는 해당 PC의 Use Tailscale DNS 설정을 우선 확인한다. CONNECTION_FAILED는 초대받은 네트워크 연결·서버 접근을 확인한다. TLS_VERIFICATION_FAILED는 인증서 검증을 우회하지 않고 시각·인증서 상태를 확인한다. TEAM_ACCESS_DENIED/AUTH_REQUIRED는 운영자가 가입 승인과 실제 로그인 이메일 허용 여부를 확인한다. API_UNAVAILABLE/SERVER_NOT_READY는 운영 서버 상태를 확인한다.
CONNECTED는 실행한 PC에서 DNS와 사설 HTTPS /ready 응답이 정상이라는 뜻이며 실제 화면·모델 생성·저장·출력 성공을 뜻하지 않는다. 서버 PC에서 성공해도 팀원 PC의 DNS 문제 해결을 증명하지 않는다.
진단 결과에는 입력 URL·이메일·키·내부 예외 내용을 출력하지 않는다. 명령은 조회만 하며 DNS 설정·방화벽·권한을 바꾸지 않는다.
신규 진단 시험 19개 통과. 기존 앱 코드를 변경하지 않는 독립 진단 도구로 추가했다.
## 팀 호스트에 두 승인 브랜치 배포하기 · 2026-11-13

팀에 공유한 Tailscale HTTPS 주소를 제공하는 Windows PC에서 실행한다. 사설 설정·접속 주소·로그인 계정은 Git 밖의 기존 runtime 폴더에 둔다. 배포는 백엔드 `integration/safemate-handoff-1111`와 프론트 `integration/safemate-ui-1111`를 사용한다. 분석 모듈은 인계된 E5 버전을 사용한다.

백엔드 체크아웃에서 다음을 실행한다. `$runtimeDir`에는 서버에서 사용 중인 `team-server.json`과 `runtime-paths.json`이 있는 경로를 지정한다.

```powershell
git status --short --branch
git pull --ff-only --no-tags origin integration/safemate-handoff-1111
$runtimeDir = '<서버 PC의 기존 비공개 runtime 폴더>'
.\backend\scripts\deploy_team.ps1 -RuntimeDir $runtimeDir -InspectOnly
.\backend\scripts\deploy_team.ps1 -RuntimeDir $runtimeDir
```

실행기는 이 PC의 실제 Tailscale 이름과 기존 443 전달 대상, 브랜치·작업 폴더 상태, 각 수신 프로세스와 기존 실행기의 PID를 확인한다. 프론트는 지정 브랜치만 fast-forward하고 임시 위치에서 먼저 빌드한다. 기존 게이트웨이·API·Python 모델 수신 프로세스를 식별한 뒤 재시작하며 MySQL, 계정 허용 목록과 Tailscale 설정은 유지한다. PID가 누락되거나 다르면 해당 프로세스의 소유권을 서버에서 확인하고 기존 실행 방식으로 정상 종료한 뒤 다시 실행한다.

배포 후 검사기는 실행 중인 API 커밋과 승인된 백엔드 커밋을 대조하고, HTTPS로 받은 프론트 파일을 별도 빌드와 비교한다. Chrome에서는 다음 순서로 새 시험 기록을 만든다.

1. 대차 운반 작업을 검색해 E5 대표 근거 한 건을 고르고, 로컬 Qwen으로 초안을 만든다. 고른 근거의 인용 ID가 초안과 검토 화면 응답에 그대로 있는지 대조한다.
2. 작성자가 직접 현재 조치를 입력해 평가표를 저장한다. 저장한 버전을 다시 읽어 위험 문구와 초안 실행 ID를 대조하고 저장된 초안의 인용을 확인한다.
3. 그 버전을 TBM에 연결하고 기본 PPTX를 내려받는다. 위험·현재 조치를 앞으로, 작업자 질문을 끝으로 보내는 요청을 미리 본 뒤 저장한다. 원본 버전이 보존됐는지 확인하고 변경본도 내려받는다.
4. PPTX의 항목 순서, 표시 본문, 각 장의 발표자 노트에 있는 버전과 인용 ID를 저장본과 대조한다. 긴 항목은 이어지는 장의 본문까지 합쳐 확인한다. 실행 결과와 두 파일은 비공개 `deploy-verifications` 아래에 둔다.

이미 배포했을 때 다른 팀원 PC에서 별도로 검사하려면 백엔드 `backend/`에서 다음을 실행한다. `$frontendDir`는 원격 프론트 브랜치를 받은 소스 폴더, `$teamUrl`은 Discord로 공유한 사설 HTTPS 루트다. Python 3, Node.js, Chrome 및 프론트의 `npm ci` 의존성을 사용한다. API 키는 입력하지 않는다.

```powershell
python -m scripts.check_team_release --url $teamUrl --frontend $frontendDir
$env:SAFEMATE_TEST_PYTHON = (Get-Command python).Source  # 백엔드 의존성이 설치된 환경
node scripts/check_team_workflow.cjs $teamUrl $frontendDir $privateOutputDir
```

검증기는 `team_https`와 `local_rehearsal`을 구분한다. `stage=connection`으로 종료하면 평가표 저장 및 출력 시험까지 도달하지 않은 것이다.

### 매장 호스트에서 배포할 때

매장에서는 `$runtimeDir = Join-Path $env:USERPROFILE 'SafeMate\TeamServer'`를 사용한다. `runtime-paths.json`의 `runtime_profile`이 `store`이면 기존 MySQL과 Ollama를 사용하는 매장 실행기를 선택한다. 배포 시 API와 팀 게이트웨이만 재시작한다. 일반 로그인 시에는 이미 배포한 정적 파일을 사용한다.

검색 원본 이전 전 `search_backend=disabled`인 설치에서는 검증 결과에 `assessment_entry=manual_awaiting_corpus`를 기록한다. 직접 작성, MySQL 저장, 실제 모델을 사용한 TBM 변경, PPTX 대조까지 검사한다. E5 연결 후에는 기본 검사인 `e5_draft`가 선택한 근거와 초안 실행 기록까지 대조한다. 수동 점검 명령에 `--awaiting-corpus`를 지정한 경우에도 서버가 실제 검색 비활성 상태인지 검사한다.


## 별도 계정·알림 DB 운영 준비 · 2026-11-13

권한·알림 API는 별도 MySQL DB를 사용한다. 기존 업무 스냅샷에 포함되지 않는다. 최초 관리자 비밀번호는 운영자가 비표시 입력하며 팀원 이메일·Tailscale 승인을 앱 계정으로 자동 변환하지 않는다. 비공개 설정·계정 DB 백업은 Git 밖에 보관한다. 서버 이전 시 별도 이전 검증이 필요하다. 현재 변경은 API 구현·격리 DB 검증이며 기존 프론트의 전체 인증을 활성화한 배포가 아니다. 설정·백업 명령과 남은 프론트 인계는 [AUTH_NOTIFICATION_API.md](AUTH_NOTIFICATION_API.md)를 따른다.


## 후속 적용 — Tailscale 기반, 별도 로그인 없음

별도 앱 로그인은 사용하지 않는다. 승인된 Tailscale 구성원 정보로 알림 권한만 식별하도록 실제 API·게이트웨이에 적용했다. 비밀번호 계정 bootstrap은 사용하지 않는다. 기존 검색·저장·출력을 강제 로그인으로 막지 않는다. 최신 운영 설정과 프론트 연결은 [TAILSCALE_NOTIFICATION_HANDOFF.md](TAILSCALE_NOTIFICATION_HANDOFF.md)가 앞선 계정 준비 기록에 우선한다.


## 계정·알림·체류 시간 DB 복원 후속

별도 빈 DB만 대상으로 하는 복원 도구와 체크섬 포함 백업 형식을 추가했다. 기존 데이터를 삭제·덮어쓰는 기능은 없다. 복원 세션은 모두 폐기한다. 운영 DB 복원이나 집 PC 이전은 실행하지 않았다. [ACCESS_DB_RESTORE.md](ACCESS_DB_RESTORE.md)에 절차와 실제 격리 MySQL 검증 결과를 정리했다.


## 계정·알림·체류 시간 추가 운영 점검

`scripts.check_access_service`로 별도 DB 스키마·실행 Tailscale 식별·기존 업무 접근·본인 알림함·체류 집계 권한·수집 계약을 읽기 전용 확인한다. 데이터 삽입·알림 발송·모델 호출은 하지 않는다. [ACCESS_SERVICE_CHECK.md](ACCESS_SERVICE_CHECK.md)의 명령과 한계를 따른다.

## WBS 담당 전수 대조·검토시간 관찰 지원 · 2026-11-17

[담당 101개 항목](WBS_OWNER_REVIEW_20261117.md)을 대조하고 WBS 188행의 [관리자 검토 관찰 API](REVIEW_ACTIVITY_20261117.md)를 보완했다. 실제 검토 결정과 평가표 버전을 연결하며 반복 활동·대기·미측정을 구분한다. 기존 계정 DB 표를 재사용하고 프론트/분석은 변경하지 않는다. 운영 확인과 잔여 공동 작업은 두 문서에 기록한다.

## 종단 추적·전체 회귀 후속 · 2026-11-18

[후속 인계서](WORKFLOW_CLOSEOUT_20261118.md)에 Windows 테스트 8건 수정, 승인 버전별 종단 추적 API, 실제 HTTPS 시간순 검증 실행기와 배포 증빙을 기록한다. 과거 승인 묶음과 현재 승인 묶음의 완전성을 구분하며 합성 API 시험을 실제 사용자 교육·조치 완료로 계산하지 않는다.

## 현재 DB 명세·변경 절차 · 2026-11-18

[DB 구조 인계](SCHEMA_HANDOFF_20261118.md)의 읽기 전용 명령으로 실제 구조·버전과 코드 명세를 대조한다. [생성 명세/물리 관계도](SCHEMA_REFERENCE_20261118.md)는 업무 DB와 계정 DB를 구분한다. 업무 행을 내보내거나 스키마를 자동 변경하지 않는다.
