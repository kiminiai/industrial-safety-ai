# 실행 코드와 인계 문서의 배포 점검 — 2026-11-19

인계서만 커밋한 뒤 `check_team_release`를 실행하면 현재 Git HEAD와 서버 시작 시 기록한 커밋이 달라
실제 실행 코드가 같아도 점검이 실패했다. 기본 최신 HEAD 검사는 유지하고, 운영자가 검증한 실행 커밋을
명시해 문서 변경 여부를 함께 확인하는 `--expected-backend` 옵션을 추가했다.

## 판정 범위

- `--served-dist`에서만 사용하며, 로컬에 존재하는 전체 커밋 SHA를 지정한다. 서버가 반환한 SHA를 기대값으로 자동 채택하지 않는다.
- 지정한 커밋이 현재 깨끗한 체크아웃의 조상이어야 한다. 차이는 `backend/docs/` 아래 `.md` 파일만 허용한다.
- 코드·스크립트·설정·Excel 양식·JSON 실행 계획·다른 파트 변경은 거절한다. 미커밋 변경이나 검사 도중 체크아웃 변경도 거절한다.
- 실제 HTTPS의 API와 게이트웨이 둘 다 지정한 커밋이어야 한다. 기존 프론트 파일 내용·시작 시 지문 대조는 그대로 수행한다.
- 출력에 `checkout_commit`, `expected_backend`, `documentation_only_changes`를 나누어 남긴다.
- DB 쓰기, 프론트 빌드, 자동 배포, 정책 변경은 하지 않는다. 옵션이 없으면 기존처럼 HEAD와 일치해야 한다.

```text
python -m scripts.check_team_release --url https://desktop-qtp7f26.tailf0cb1c.ts.net --served-dist ../../frontend-current/dist --expected-build bb6728baa42c5411f89d0d9784506cba3e1f2de27ae6169e558b2158aebdcd79 --expected-backend 9b6454beeaccd7ccac69085b77c3d92d089d741c
```

이 명령은 `backend` 폴더에서 실행한다. 코드가 추가 변경되면 위 과거 커밋 지정은 실패해야 한다.
새 코드 배포 후 검증된 실행 커밋으로 갱신한다. 기본 모드의 문서 커밋 불일치는 서비스 장애가 아니라
기대 버전 불일치이며, 지정 모드는 그 차이가 문서뿐인지를 확인하는 별도 검증이다.

## 이번 검증

승인 브랜치를 fetch한 결과 시작 시 로컬·원격 모두 `8c1b237`이었다. 최신 WBS 공통·공동·백엔드·도준
114행 중 완료 기재 79/잔여 35를 다시 읽었다. 이슈 12·14의 최신 댓글과 검색/측정 계약을 확인했다.
프론트·분석 코드를 수정하지 않았으며 GitHub 댓글이나 Discord 메시지는 보내지 않았다.

- 새 경계 사례 **20개**를 포함한 관련 **151시험 통과**, 실패·오류·생략 0, 33.25초.
  이전 양식 작업의 151개와 별도 실행이며 두 수를 합산하지 않는다. 기존 AnyIO 폐기 예정 경고 1건은 남는다.
- 이 PC `DESKTOP-QTP7F26`의 API·게이트웨이에 `9b6454beeaccd7ccac69085b77c3d92d089d741c`를 반영했다.
  실제 HTTPS 점검에서 같은 실행 버전, 기존 프론트 4파일과 위 지문 일치를 확인했다.
- 실제 E5 검색→로컬 모델 초안→MySQL 평가표 저장·보완·재제출·승인→TBM 변경→PPTX v2 9장/v3 11장의
  내용·순서·출처·참조 버전을 대조했다. 권한 없는 변경과 오래된 수정은 거절되고 이전 버전은 보존됐다.
- 선택 샘플 Excel도 임시저장 v1→저장 v2→수정 v3으로 다시 확인했다. 임시/오래된 버전 출력 409,
  worker 403, admin·developer 200, 긴 본문 보존·예산/서명 공란·같은 v3 파일 지문 일치를 확인했다.
- 작업 전후 기존 업무 19표의 행·사용자·기타 접근 기록·설정·프론트를 대조해 보존을 확인했다.
  새 합성 평가표 2건·TBM 1건·AI 실행 1건만 해당 업무 표에 추가됐다. 알림 추가·발송은 없다.

이번 실제 시험은 HTTPS API/DB 검증이다. 공동 브라우저 조작, 사람의 작업시간·내용 품질, 실제 교육·개선 이행,
OS 재부팅은 검증하지 않았다. 매장 `DESKTOP-DVRJEGP`의 원본 DB 이전·동기화·매장 배포도 수행하지 않았다.

## 증빙 위치

비공개 런타임 `C:\Users\wlsdu\SafeMate\TeamServer` 아래:

|파일|내용 / SHA-256|
|---|---|
|`workflow-release-reference-1119/verification.json`|실제 전체 흐름 / `6cf579ac3b4f2381d970fad07898285bac4f4394a5f2a7d38091c72c287bdf88`|
|`company-form-release-reference-1119/verification.json`|샘플 Excel / `d5141f0392492791ccb842bc767c8744a11dcdfd1b5c19104cef840050423c64`|
|`company-form-release-reference-1119/saved-v3.xlsx`|수정 저장본 / `f2ba9fe9d5510a2bdc859b43433f5709baaa608131f4bf8c5be76a9e6b0529bb`|
|`release-reference-state-1119/preservation.json`|기존 자료·계정·설정·화면 보존 대조|

작업공간의 `output/release-reference-1119/tests.xml`은 자동 시험 원본이다.
계정 파일·DB 백업·합성 업무 출력은 Git에 올리지 않는다.

## WBS와 남은 범위

WBS 218행 `BE-RELEASE-CHECK-01`에 완료한 배포 점검 보완을 기록했다. 기존 서식·상대 참조 일정 수식과
완료 녹색·오늘 빨강 규칙을 한 행 확장했다. 시작/종료 11/19, 100%, 11/19의 ●는 일정 기준 자동 표식이다.
기존 수동 표식과 이전 완료 이력은 그대로다. 48·74·92행은 근거만 추가하고 75%를 유지했다.

관련 행은 하위 증빙 추가로 115행(완료 기재 80/잔여 35)이 됐다. 부모·하위·타임라인 중복을 포함하며
프로젝트 완료율을 뜻하지 않는다. 이 개발로 다른 공동 작업을 완료 처리하지 않았다.

- 실제 참가자 시험·품질 채점·최신 화면 공동 검수·팀 범위/정책 합의는 해당 담당 근거가 필요하다.
- 별도 결과보고서/PPTX 양식, 분석 정제 공공 원문·근거 비교는 샘플 평가표 Excel 완료와 구분한다.
- WBS 104행의 작업조건 혼재 건은 사용자 해소 확인이 기재돼 있어 원본 재요청·차단 사유에서 제외한다.
- 매장 원본 자료, 재부팅/Docker·팀 실행환경 검증, 보류한 Chroma/BM25 채택은 그대로 남는다.

WBS: <https://docs.google.com/spreadsheets/d/18kSq5qEN11qTe1cbc4baklQsGDjF8-L6XnXUng2T0Eo/edit#gid=111600116>
