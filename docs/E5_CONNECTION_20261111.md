# E5 위험요인 후보 화면 연결 — 2026-11-11

분석 이슈 #3 최신 인계에 맞춰 capabilities.risk_candidates.enabled이면 POST /api/v1/search/risk-candidates를 사용합니다.
원시 20개 문서에서 묶은 위험요인 최대 5개를 표시하고 대표·보조 문서의 조치와 출처를 분리합니다.
직접 선택한 문서의 chunk ID만 기존 초안 API에 전달하며 최대 10개입니다. 실패 시 BM25 자동 대체는 없습니다.
E5 미설정 서버는 기존 문서 검색 API를 사용합니다.

검증: production build 통과. tests/e5-candidates-ui.cjs 실제 Chrome/합성 API 시험 통과(선택 근거·10개 제한·모바일·오류 처리).
후속 검증에서 실제 E5·MySQL·로컬 Qwen·Chrome으로 검색→초안→검토·저장→수정→재접속 조회→XLSX/CSV 출력이 통과했습니다.
실행 API의 search.engine=e5와 새 후보 endpoint 응답을 실제로 확인했습니다. 저장된 위험항목의 초안 실행 ID·선택한 인용 근거도 대조했습니다.
다운로드 XLSX 내부의 제목·현재/추가 조치·담당자와 파일 무결성도 확인했습니다. 엘리스클라우드 배포나 전문가 안전성 검증은 포함하지 않습니다.
재현: SAFEMATE_RUNTIME_DIR=비공개설정폴더, SAFEMATE_EXPECT_SEARCH=e5, SAFEMATE_TEST_OUTPUT=e5-integration-1111 설정 후 node tests/live-integration.cjs.
서버 설정/모델 고정 버전/검증 범위는 feature/backend의 backend/docs/ISSUE3_E5_HANDOFF.md를 참고하세요.
