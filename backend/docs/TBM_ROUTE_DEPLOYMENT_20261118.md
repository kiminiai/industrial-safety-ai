# 서버·로컬 TBM 화면이 다른 이유 — 2026-11-18

후속 원격 변경: UI 브랜치 `1854690`에 개발 서버용 `dev-tbm-bridge.mjs`가
추가됐다. 해당 UI를 pull하고 `npm run dev`를 재시작하면 `/tbm` 메뉴는
팀 HTTPS `/tbm/`로 이동한다. Tailscale 연결/접근권한이 필요하며 로컬
로그인 토큰·입력은 넘기지 않는 구성이다. 이는 서버 앱으로 이동하는
방식으로, 아래의 **로컬에서 TBM 앱 자체를 실행**하는 구성과 다르다.
`npm run preview`에는 적용되지 않는다. 이번 백엔드 작업에서는 해당
프론트 코드를 변경/배포하거나 팀원 PC의 동작을 직접 검증하지 않았다.
아래 원인 분석은 이 UI 후속 변경 전의 화면 차이를 설명한다.

브라우저 캐시 문제로 단정할 수 없다. 현재 저장소와 실행 구성이 서로 다른 TBM 화면을 제공한다.

|접속 방식|화면을 제공하는 코드|연결|
|---|---|---|
|UI 개발 서버|`integration/safemate-ui-1111`의 `src/pages/TBMPage.jsx`|React `/tbm` 라우트. Vite 프록시는 `/api/v1/`, `/ready`, `/health`만 연결|
|현재 통합 서버|별도 `fix/tbm-context-generation-1117` 브랜치의 `tbm` 앱|`tbm/run-integrated.py` → `tbm_reference_mvp.integration`이 `/tbm`을 먼저 mount하고 나머지는 기존 gateway에 전달|

통합 서버는 프론트 번들을 교체한 방식이 아니다. `integration.py`의
`ServiceBridge`가 HTML에 `/tbm/assets/main-navigation.js`를 연결해 TBM 메뉴를
별도 앱으로 이동시킨다. 따라서 UI 브랜치만 pull하거나 `npm run dev`를
재시작하는 것으로 서버와 같은 TBM 화면이 나타나지는 않는다. 기존 화면이
보인다는 사실만으로 pull 실패나 백엔드 API 오류라고 판단할 수 없다.

## 같은 화면을 확인하려면

1. 공용 화면 확인은 현재 팀 HTTPS `/tbm/`를 사용한다.
2. 로컬 재현은 위 TBM 브랜치의 `tbm` 코드도 별도 체크아웃해야 한다. UI 브랜치의 TBMPage를 덮어쓰지 않는다.
3. 해당 앱의 기존 설치 안내에 따라 비공개 DB/계정·공식 자료 corpus·로컬 모델을 준비하고 별도 TBM 앱 또는 통합 gateway를 실행한다. 다른 PC의 DB 경로·암호·모델 경로를 그대로 복사하지 않는다.
4. 통합 gateway가 `/tbm`을 우선 제공하는 주소로 접속한다. React 개발 서버 5173의 `/tbm`과 같은 주소라고 가정하지 않는다.

확인한 코드: `frontend-work/vite.config.js`, `src/App.jsx`, `src/pages/TBMPage.jsx`,
별도 TBM 체크아웃의 `tbm/run-integrated.py`,
`tbm/backend/tbm_reference_mvp/integration.py`,
`tbm/MAIN_SERVICE_INTEGRATION_20261117.md`.
이는 현재 PC의 코드/구성 확인이다. 팀원 PC의 실제 실행 포트·설정은 아직
확인하지 않았으며, 해당 PC의 설정이 잘못됐다고 단정하지 않는다.

별도로 서버가 502이면 화면 불일치와 분리해 gateway/API/DB 리스너와
기존 시작 작업을 확인한다. 이미 살아 있는 시작 프로세스를 중복 실행하거나
기존 DB를 새로 초기화하지 않는다.
