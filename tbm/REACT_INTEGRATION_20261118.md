# React 화면 통합

새 화면 소스는 같은 저장소 `integration/safemate-ui-1111`의 `src/pages/TbmReferencePage.jsx`, `src/styles/tbm-reference.css`, `src/tbm/reference-controller.mjs`에 있다. 기존 검증된 화면 동작을 React 생명주기와 로컬 DOM 범위로 옮겼다. iframe·외부 HTML·탐색 리다이렉트를 쓰지 않는다. 프론트 README에 실행/수정 위치가 있다.

게이트웨이는 프론트 `index.html`의 `safemate-tbm-ui=react-integrated` 마커가 있을 때 `/tbm` 및 `/tbm/`에 기존 메인 React 앱을 직접 제공한다. 이 모드에서는 `main-navigation.js`를 주입하지 않는다. `/tbm/api/*`와 자료 이미지/PPTX는 기존 TBM 서비스로 계속 연결한다. DB·생성 모델·저장/버전·출력 규격·토큰/Origin 경계는 바꾸지 않는다.

마커 없는 기존 빌드는 기존 HTML/이동 연결을 유지한다. 따라서 새 빌드와 이 게이트웨이를 함께 배포하고, 비공개 시작 설정의 검토된 TBM 체크아웃 커밋을 새 커밋으로 갱신해야 한다. 별도 DB 초기화나 모델 재시작은 필요 없다.

게이트웨이 합성 회귀 6개 통과. React 모드의 직접 200 응답·이동/주입 없음·기존 API·쓰기 토큰 보호와 기존 HTML 모드의 원래 연결·출력 흐름을 함께 검증했다. 운영 DB에 시험 문서를 추가하는 검증은 자동 승인 검토에서 거절돼 수행하지 않았으며 별도 격리 DB 검증과 구분한다.
