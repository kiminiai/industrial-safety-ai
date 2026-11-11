# E5 위험요인 후보 화면 연결 — 2026-11-11

분석 이슈 #3 최신 인계에 맞춰 capabilities.risk_candidates.enabled이면 POST /api/v1/search/risk-candidates를 사용합니다.
원시 20개 문서에서 묶은 위험요인 최대 5개를 표시하고 대표·보조 문서의 조치와 출처를 분리합니다.
직접 선택한 문서의 chunk ID만 기존 초안 API에 전달하며 최대 10개입니다. 실패 시 BM25 자동 대체는 없습니다.
E5 미설정 서버는 기존 문서 검색 API를 사용합니다.

검증: production build 통과. tests/e5-candidates-ui.cjs 실제 Chrome/합성 API 시험 통과(선택 근거·10개 제한·모바일·오류 처리).
실제 E5 모델 추론 시험은 Windows App Control의 scipy DLL 차단으로 미완료입니다. 합성 UI 시험을 실제 E5 통합 완료로 표시하지 않습니다.
서버 설정/모델 고정 버전/검증 범위는 feature/backend의 backend/docs/ISSUE3_E5_HANDOFF.md를 참고하세요.
