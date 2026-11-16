# 관리자·실무자 저장·PPTX 검증 인계 · 2026-11-17

## 현재 결론

**백엔드 로그인 DB·두 역할 API는 실제 팀 HTTPS에서 동작한다. 최신 프론트 로그인 화면과의 연결은 아직 완료되지 않았다.** 프론트·분석 코드는 읽기만 했으며 이번 변경은 백엔드 검증 도구와 인계 문서다. 실행 중인 서버 애플리케이션 변경이나 인증 모드 전환은 하지 않았다.

- 팀 주소: https://desktop-qtp7f26.tailf0cb1c.ts.net
- 실제 실행 코드: `bdeb2ba68291647f10714d6df520c4dca7f97cee`.
- 로그인 DB: `risk_login_current_20261117`. 초기 계정 비밀값은 기존 서버 비공개 파일에서만 읽었다.
- 현재 모드: `password_login_enabled=true`, `access_enforced=true`, `password_login_required=false`.
- Bearer 토큰이 있으면 그 계정의 DB 역할을 적용한다. 토큰이 없으면 기존 승인 Tailscale 사용자로 접속한다. 잘못된 토큰은 Tailscale 권한으로 대체하지 않는다.

## 프론트 최신본 읽기 확인

`git fetch --all --prune --no-tags` 후 관련 원격 브랜치에 추가 변경이 없음을 확인했다.

| 브랜치 | 확인한 커밋 | 로그인 상태 |
|---|---|---|
| `integration/safemate-ui-1111` | `3760cc6f56aa823419076eb1d9178305ecd6ad46` | `src/App.jsx`에 로그인 화면/진입 제어 없음. `src/api/connection.js`는 `getAccessToken` 없이 API를 생성함. |
| `feature/frontend` | `8061cef23eb8bf1d0d5fb7fecb06f42b2f571a16` | `LoginPage.jsx`에서 `VITE_ADMIN_*`, `VITE_WORKER_*` 값과 비교한 뒤 `sessionStorage` 역할을 설정함. 실제 `/auth/login` 호출 없음. |

따라서 API 검증 통과를 **프론트 로그인 연동 완료**로 기록하면 안 된다. 브라우저의 임의 역할 값으로 백엔드 권한을 판단하지 않는다. 현재 통합 화면은 기존 Tailscale 접속 흐름으로 시험했다.

## 이번 백엔드 보완

`scripts/check_role_login.py --verify-workflow`를 확장했다. 이전에는 worker가 저장/PPTX를 만들고 admin은 Excel/CSV만 받았다. 이제 admin과 worker가 각각 동일한 전체 흐름을 수행한다.

1. 역할별 로그인·현재 사용자·기능 권한 확인. worker의 관리자 역할 로그인·관리자 API·역할 헤더 위조를 차단하는지 확인.
2. 실제 E5 검색 → 선택한 근거로 실제 로컬 모델 초안 → 평가표 작성 준비 → 저장·재조회 및 원본 초안 연결 확인.
3. 동일 저장 요청 재전송 시 같은 문서 반환. admin Excel/CSV의 제목·위험요인·시험 조치 내용 확인, worker는 403 확인.
4. 평가표와 원본 근거를 참조하는 TBM 저장 → 교육자료 구성 → 실제 모델로 변경 요청 해석 → 미리보기만으로는 저장되지 않음을 확인 → 변경본 저장.
5. 동일 변경 재전송, 오래된 버전의 다른 변경 요청 차단, 이전 버전 보존, 변경 전후 PPTX 본문·출처·버전·입력 해시 대조.
6. 정상·실패 경로에서 로그인 세션을 로그아웃 처리. 로그아웃 토큰 및 잘못된 토큰 거절 확인. 필수 로그인 모드/병행 모드를 현재 capabilities에 맞춰 구분.

비밀번호·토큰·원본 문장은 결과 로그에 출력하지 않는다. 다운로드 파일은 서버 비공개 검증 폴더에 저장한다. 시험 데이터는 `[역할 API 검증]` 또는 기존 `배포시험` 제목으로 구분하고 기존 업무 자료를 삭제하거나 덮어쓰지 않는다.

## 실행한 검증 결과

| 항목 | admin | worker |
|---|---|---|
| 로그인·현재 사용자·workspace 역할 | 통과 | 통과 |
| 실제 E5 → 로컬 모델 초안 → 평가표 저장·재조회 | 통과 | 통과 |
| 동일 평가표 저장 요청 재전송 | 같은 문서 반환 | 같은 문서 반환 |
| Excel/CSV 출력 | 파일 내용 대조 통과 | 403 거절 |
| 관리자 현황 | 허용 | 403 거절 |
| TBM 변경 요청 → 미리보기 → 저장 | 통과 | 통과 |
| 오래된 버전으로 변경 | 409, 최신본 유지 | 409, 최신본 유지 |
| PPTX 변경 전 v2 / 변경 후 v3 | 9장 / 11장 대조 통과 | 9장 / 11장 대조 통과 |
| 로그아웃 후 재사용 | 401 | 401 |

별도로 저장소의 **기존 `scripts/check_team_workflow.cjs` 그대로** 실제 Chrome에서 실행했다. 최신 통합 UI에서 E5·모델 → 평가표 저장 → Excel → TBM 변경 → v2 8장/v3 10장 PPTX를 대조했다. 합성 저장 실패 후 입력 유지·재시도와 검증용 행동 이벤트의 DB 적재도 통과했다. 이 브라우저 시험은 Tailscale 관리자 식별이며 로그인 화면 시험이 아니다. 팀원에게 알림을 보내지 않았다.

관련 백엔드 회귀 시험 **49개**, 백엔드 제공 클라이언트 시험 **12개** 통과. 전체 시험 묶음을 전부 실행한 것은 아니다. 새 검증 도구의 첫 실행은 생성 응답 `status=draft`와 저장 실행 기록 `status=succeeded`를 혼동해 중단됐다. API 계약대로 생성 응답과 저장 실행 기록을 따로 확인하도록 수정한 뒤 두 역할 검증을 통과했다. 첫 실행은 초안 실행 기록만 남겼고 평가표/TBM은 생성하지 않았다. 최종 역할 API 시험과 브라우저 시험에서 평가표/TBM을 각각 3건 추가했다.

## 증거와 재실행

서버 비공개 폴더 `C:\Users\wlsdu\SafeMate\TeamServer\login-checks\role-full-1117`:

- `verification.json`: 실제 API 두 역할 결과.
- `role-workflow/admin/`, `role-workflow/worker/`: 역할별 원본·변경본 PPTX 및 관리자 Excel/CSV.
- `browser/verification-kKJQry/verification.json`: 실제 Chrome 흐름 결과와 다운로드 파일.

저장소 `backend`에서 기존 가상환경 Python으로 다음 모듈을 실행한다. 계정 암호를 명령 인자에 적지 않는다. 매 실행은 명시적 시험 평가표/TBM을 역할별 1건씩 추가한다.

```text
python -X utf8 -m scripts.check_role_login --runtime-dir C:/Users/wlsdu/SafeMate/TeamServer --origin https://desktop-qtp7f26.tailf0cb1c.ts.net --output <서버 비공개 검증 폴더>/verification.json --verify-workflow
```

## 남은 연결 작업

프론트 담당이 [로그인 API 계약](ROLE_LOGIN.md)에 따라 실제 로그인 호출, 토큰 전달, 서버가 반환한 역할로 화면 분기, 로그아웃·401·403 처리를 연결해야 한다. 백엔드 제공 `clients/risk-api.mjs`에는 `login`, `currentUser`, `logout`, `workspace`, `getAccessToken` 지원이 있다. `/api/v1/capabilities`와 `/ready`는 앱 로그인 전 확인 가능하다. 로그인 전 유효 토큰을 요구하는 `/api/v1/workspace`, `/api/v1/sites` 등의 업무 API를 호출하면 필수 로그인 모드에서 401이 발생한다. 이전 인계의 `/ready`를 보호 API로 분류한 설명은 정정했다.

프론트 연결 후 두 역할을 **실제 로그인 화면에서** 검증하고 `password_login_required=true` 전환 및 공동 시험을 수행한다. 현재 화면에는 그 연결이 없어 필수 모드를 켜지 않았다. 로그인 전체 항목은 WBS 75%를 유지한다. 사용자별 문서 소유권 분리, 고객사 격리, 제출/승인 흐름, 현장 안전성·검색 품질 평가는 이번 역할 기능 검증과 별도이며 완료로 처리하지 않는다.

## WBS 반영 완료

공유 WBS의 백엔드 담당 8개 행(70·71·72·73·74·76·91·92)에서 상태와 근거 링크만 갱신했다. 이번 검증 결과, 최신 프론트 로그인 미연결, 남은 공동 시험을 구분했다. 로그인 `Z76 =3/4`(75%)를 포함한 진행률·일정·달력 수식·다른 셀의 내용·서식은 그대로 유지했다. 변경 후 644개 셀을 대조하고 실제 Google Sheets 화면에서 로그인 진행률·상태·근거 링크와 저장 완료 표시를 확인했다. 로컬 `output/role-full-1117/wbs-verification.json`에 대조 결과를 보관했다.
