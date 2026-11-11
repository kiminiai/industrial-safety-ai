최신 안내: backend v0.8.0 / 2026-11-10
docs/BACKEND_INTEGRATION_V08.txt에 현재 API 연결·Excel 설정·브라우저 점검을 정리했다.
아래 v0.3은 당시 실행/이관 기록이다. 현재 선택 초안 변환·입력 점검·검토용 Excel,
선택적 TBM 준비/교육자료/PPTX는 추가되어 있으므로 최신 안내와 각 기능 문서를 우선한다.
실제 MySQL·LLM·프론트 화면 연결 완료를 뜻하지 않는다.

김장전 위험성평가 작성 지원 백엔드 v0.3 / 2026-11-04 (당시 기록)

기준: 공유 스프레드시트, 사용자 승인 MySQL 전환, 분석 이슈 #3 및 PR #2.
backend/만 변경한다. main, frontend/, src/ 및 기업 원본은 변경하지 않는다.
실제 MySQL 서버·LLM·Docker·프론트 통합 검증은 아직 남아 있다.

1. 실행 환경
- Python 3.13 기준. backend 디렉터리에서:
  python -m pip install -r requirements-dev.txt -r requirements-search.txt
- .env.example의 MYSQL_*, BACKEND_API_KEY를 실제 프로세스 환경에 설정한다.
  .env는 Python에서 자동 로드하지 않는다. 비밀키/실제 DB/원본/검색 JSONL은 Git에 올리지 않는다.
- MYSQL_HOST, MYSQL_PORT, MYSQL_DATABASE, MYSQL_USER, MYSQL_PASSWORD 사용.
  DATABASE_URL을 직접 설정하는 경우 mysql+pymysql 형식이어야 한다.
- MySQL 8.4/InnoDB/utf8mb4, schema version 2. SQLite 자동 대체 없음.
- 새 개발 DB 초기화: python -m app.manage init
- 구조 확인: python -m app.manage check
- API 시작: python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
- API 문서: /docs, 런타임 OpenAPI: /openapi.json
- /health는 프로세스 확인, /ready는 DB 준비상태다. 모델 연결 여부는 인증된 /api/v1/capabilities에서 별도 확인한다.

2. 원본 이관
API 워커를 중지하고 승인된 개발 MySQL 대상에서:
  python -m app.manage migrate-sqlite --source "<private original.sqlite3>" --dry-run
  python -m app.manage migrate-sqlite --source "<private original.sqlite3>"
원본은 읽기 전용. 대상이 비어 있거나 동일해야 하며 다른 데이터를 덮어쓰지 않는다.
새 XLSX 적재: python -m app.ingest --source "<private original.xlsx>"
공란·미평가를 해석하여 채우지 않고 원문과 출처 연결을 보존한다.
원본 사례는 실제 현장/담당자/완료 이력이 아니다.

3. 분석 BM25 연결
별도 검색 서버 없이 분석 Python 함수를 직접 호출한다.
설정·의존 경로·응답 필드는 docs/ANALYSIS_HANDOFF.txt 참조.
분석 PR #2가 미병합이면 검토된 별도 분석 체크아웃 경로를 지정한다.
백엔드가 분석 src/를 복사하여 커밋하거나 순위/토큰화/평가셋을 변경하지 않는다.
기본 SEARCH_BACKEND=disabled는 503을 반환한다. JSONL을 등록목록으로 대신 검색하지 않는다.

4. Docker 준비 (실제 빌드·기동 미검증)
  docker compose --env-file .env up -d mysql
  docker compose --env-file .env --profile api run --rm --build api python -m app.manage init
  docker compose --env-file .env --profile api up --build -d api
BM25 활성화 시 compose.search.yaml을 추가하고 읽기 전용 분석 코드/JSONL 경로를 지정한다.
  docker compose --env-file .env -f compose.yaml -f compose.search.yaml --profile api up --build

5. 테스트
  python scripts/verify_backend.py
실제 MySQL은 운영 DB가 아닌 risk_test_* 이름의 폐기 가능한 별도 DB만 사용한다.
  TEST_MYSQL_URL을 개인 환경에 설정한 뒤 python scripts/verify_backend.py --mysql
--mysql은 URL이 없으면 실패하며 가짜 통과로 바꾸지 않는다.
일반 pytest 결과: 193 passed, 8 skipped. skipped 8개는 MySQL 미실행이며 통과에 포함하지 않는다.
검증 상세: docs/VERIFICATION.txt

6. 백업·복구
  python -m app.manage backup --output "<private directory>/snapshot.backup.json"
  python -m app.manage restore --source "<private backup path>"
백업에는 기업자료가 포함된다. 신규 파일만 생성하며 복구는 빈 대상 또는 동일 대상만 허용한다.
중단된 생성 기록 확인:
  python -m app.manage recover-stale-drafts --older-than-minutes 10
모든 워커를 중지한 뒤에만 --apply --confirm-workers-stopped 추가.
복구는 failed 처리이며 모델 자동 재호출/안전조치 완료 판정이 아니다.

7. 범위
단일팀 개발용 프로젝트 접근키이며 실제 사용자 로그인/멀티테넌트 권한은 아니다.
텍스트 검색·근거·초안·사용자 수정·저장 지원만 제공한다.
사진 API, TBM, 자동 위험등급/승인, 공개배포, 기업자료 외부 LLM 전송은 활성화하지 않는다.
추가 승인 항목은 docs/APPROVALS_PENDING.txt에 유지한다.
