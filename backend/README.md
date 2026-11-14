# Backend — MySQL + analysis search integration

- [현재 개발·배포·이관 상태 인계](docs/INTEGRATION_HANDOFF_20261111.md)
- [공식 TBM 파일 수집 오류 수정·실검증](docs/PUBLIC_DOWNLOAD_VERIFICATION_20261114.md)

- [현재 PC의 사설 HTTPS 팀 개발 서버](docs/TEAM_SERVER.md)
- [팀 서버 진단·비공개 백업·검증](docs/TEAM_OPERATIONS.md)

위험성평가 작성 지원 백엔드. MySQL 전환은 사용자 승인에 따른 변경입니다.

- [Issue #3 최신 E5 연결·검증·실행 병목](docs/ISSUE3_E5_HANDOFF.md)
- [매장 PC 첫 실행·다른 PC 인수·팀 서버 제안](docs/STORE_QUICKSTART.md)
- [실행·이관 안내](README.txt)
- [분석 이슈 #3 연동 안내](docs/ANALYSIS_HANDOFF.txt)
- [API 계약](docs/API_CONTRACT.txt)
- [검증 범위](docs/VERIFICATION.txt)
- [남은 승인·연결 조건](docs/APPROVALS_PENDING.txt)
- [최신 화면/API 연결 안내](docs/FRONTEND_API_HANDOFF.txt)
- [AI 초안 선택·검토·저장 연결](docs/ASSESSMENT_PREVIEW_HANDOFF.txt)
- [최신 백엔드 v0.8 실행·API·검증 안내](docs/BACKEND_INTEGRATION_V08.txt)
- [11/11 현장 수정·서버 CSV 출력 연결](docs/FRONTEND_CONNECTION_20261111.txt)
- [실제 MySQL·로컬 LLM 실행 환경](docs/LOCAL_ENVIRONMENT_20261111.txt)

백엔드 코드만 포함합니다. 원본 XLSX, 검색 JSONL, 실제 DB, 환경 비밀키는 포함하지 않습니다.
분석 모듈은 별도 체크아웃 또는 팀 병합 후 읽기 전용으로 사용하며, src/ 코드를 변경하지 않습니다.
실제 MySQL 서버·모델·프론트 통합 검증과 로컬 기능 검증은 구분합니다.
