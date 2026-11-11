# Issue #3 E5 Dense-B 연결 인계 — 2026-11-11

## 반영 기준
- 이슈: https://github.com/kiminiai/industrail-safety-ai/issues/3
- 분석팀 최신 인계: https://github.com/kiminiai/industrail-safety-ai/issues/3#issuecomment-6788529110
- 분석 브랜치 고정 커밋: ce3a14b99a5c6aa85190bb3fb8f16226e20ed4e2
- dense_search.py Git blob: afc68afbc95e08b7cda1a5bc1458fd53bba0c8c3
- search_risk_candidates.py Git blob: 93b75f845287e031687e822327ec0518f4125bf7
- BM25 공통 모듈 blob: 69639d688423eadb6d2867bd7282fbc208fb1b6e
분석 src/는 수정하지 않았다. 해당 코드가 바뀌면 자동 채택하지 않고 재검토를 요구한다.
E5는 분석팀이 선정한 서비스 1차 모델이다. 9개 질의의 AI 잠정 P@5 0.111은 일반 성능·안전성 검증이 아니다.

## 변경
1. SEARCH_BACKEND=e5 어댑터: Dense-B 원본 검색 순서와 cosine 점수를 그대로 전달한다.
   검색 입력은 search_text_work_risk, passage/query 접두사와 정규화는 분석 코드가 담당한다.
2. POST /api/v1/search/risk-candidates
   요청: {"query":"작업명·작업조건","expected_search_fingerprint":"선택적 SHA256"}
   원시 Top20 → 공백만 정규화한 동일 위험요인 그룹 → 최초 검색순 최대 5개.
   응답 contract_version=risk-candidates-v1, result_stage=risk_candidate_recommendation.
   counts는 원시 문서 수 / 풀 내 고유 위험요인 수 / 반환 후보 수를 구분한다.
3. 대표 metadata/source_ids/source_records를 보조 문서와 합치지 않는다.
   supporting_documents에는 대표 문서도 포함되며, 각 문서의 전체 metadata·evidence·출처가 별도로 있다.
   group_source_ids/group_source_records/group_source_count만 전체 그룹 출처를 표현한다.
   DOC ID·원본 행·record_id·catalog_id·citation_chunk_id를 보존한다.
4. 기존 GET /search와 POST /search/candidates는 문서 단위 계약을 유지한다.
   새 후보 API는 E5 미연결 시 503. E5 실패를 BM25 결과로 위장하지 않는다.
5. 화면은 capabilities.risk_candidates.enabled일 때 새 API를 호출한다.
   대표/보조 문서를 펼쳐 개별 선택하고, 실제 선택한 chunk만 초안 API에 전달한다(최대 10개).
   검색 실패 시 오류를 표시하고 다른 검색기로 자동 재요청하지 않는다.
6. 검색 identity는 모델 revision·모델 manifest·임베딩·코퍼스·분석/후처리 버전을 포함한다.
   expected fingerprint 불일치는 추론 전 409. 조회는 no-store, 접근키 필요.

## 모델·실행 설정
모델: intfloat/multilingual-e5-small
고정 revision: 614241f622f53c4eeff9890bdc4f31cfecc418b3
model.safetensors SHA256: 1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477
원격 자동 다운로드 없이 사전 준비한 로컬 모델 경로를 사용한다.
model 폴더의 backend-model-manifest.json:
{"model":"intfloat/multilingual-e5-small","revision":"614241f622f53c4eeff9890bdc4f31cfecc418b3","files":{"모델파일 상대경로":"파일 SHA256"}}
파일 목록은 app/e5_search.py MODEL_FILES와 일치해야 한다.
캐시는 revision/코퍼스SHA256 경로로 분리하며 384차원·유한값·정규화 여부를 확인한다.

환경변수:
- SEARCH_BACKEND=e5
- ANALYSIS_REPO_PATH=검토된 분석 체크아웃
- BM25_DATA_PATH=DB와 일치하는 검색 JSONL (이전 환경변수명을 호환 유지)
- BM25_SOURCE_SHA256=이미 DB에 적재한 원본 XLSX SHA256
- E5_MODEL_PATH=고정 모델 로컬 폴더
- E5_CACHE_PATH=쓰기 가능한 전용 캐시 폴더
- HF_HUB_OFFLINE=1, TRANSFORMERS_OFFLINE=1
- 기존 MYSQL_* / BACKEND_API_KEY / CORS_ORIGINS / LLM 설정 유지
선택 의존성: requirements-e5.txt. CPU torch는 공식 CPU wheel index에서 별도 설치 가능.
동일 고정 버전으로 현재 Windows CPU 환경의 실제 E5 추론 및 전체 화면 연결을 검증했다.
start_local_stack.py의 private runtime-paths.json에 search_backend/e5_model_path/e5_cache_path로 지정 가능.
Docker 기본 파일은 E5 모델/자료 mount 및 선택 의존성을 포함하지 않는다. 해당 컨테이너 실행은 미검증이다.

## 검증 사실
- 백엔드 전체: 752 passed / 2 skipped (Windows symlink 조건). 실제 MySQL 시험 DB 포함.
- 신규 20개: cosine 음수·0 허용, 잘못된 결과/캐시 거부, Top20/5 그룹, 조치 분리, 출처 연결,
  인증·기존 API 호환·버전 충돌·설정 누락 실패 확인.
- 검토된 분석팀 실제 aggregate_candidates 코드와 후보 순서/보조 문서/출처 일치 확인.
  이 시험의 검색 결과는 합성 자료이며 실제 E5 추론 성능 시험이 아니다.
- 실제 Chrome + 합성 API: 새 endpoint, 대표·보조 명시 선택 → 정확한 초안 chunk_ids,
  최대 10개 제한, 오류 시 자동 BM25 전환 없음, 390px/1280px 배열 통과.
- Vite production build 통과.
- 새 코드 반영 후 실제 MySQL·BM25·Qwen 화면 회귀 시험 통과: 검색→초안→검토→저장→버전2 수정→재접속 조회→XLSX/CSV 출력. TBM 템플릿/PPTX도 통과. E5 추론 시험과 구분한다.
- 모델 파일 다운로드 및 파일 해시 확인 완료.

## 실제 E5 통합 검증 완료 — 2026-11-11 후속 검증
초기 Windows DLL 차단 이후 현재 사용자 실행 환경에서 동일 공식 배포본으로 재검증했다.
이전 실행 미완료 상태는 아래 실제 시험으로 해소됐다. 현재 로컬 서비스는 SEARCH_BACKEND=e5로 구동한다.
엘리스클라우드 배포 시험은 아니다.

- 모델: intfloat/multilingual-e5-small, 위 고정 revision 유지.
- 실제 DB 2,608개 원본 행 → 2,501개 검색 문서의 384차원 정규화 임베딩 생성·캐시 완료.
- 실제 API capabilities: search.engine=e5, risk_candidates.enabled=true, storage=mysql.
- 고정 질의 HTTP 시험: 원시 20문서 → 고유 위험요인 4개.
  분석팀 실제 aggregate_candidates와 대표·보조 문서 순서/조치/출처 일치.
  반환 근거 문서 20개의 chunk/catalog API 연결 확인, 반복 검색 응답 동일, 버전 충돌 409 확인.
- 실제 Chrome 시험: 입력 질의에 원시 20문서 → 위험요인 후보 5개.
  E5 후보 선택 → 실제 로컬 Qwen 초안 → 사용자 검토 → MySQL 저장 → 버전2 수정 →
  재접속 조회 → XLSX/CSV 다운로드까지 통과.
- MySQL 저장 위험항목의 origin_run_id와 실제 초안 실행 기록,
  선택한 E5 citation_chunk_id 연결을 추가 대조했다.
- 다운로드 XLSX: ZIP 무결성, openpyxl 읽기, 평가표 제목·검토한 현재/추가 조치·담당자 일치 확인.
- TBM 준비·추출식 템플릿·PPTX 출력도 통과. 실제 교육 실시나 LLM TBM 생성 검증은 아니다.
- 실제 자료는 사용자가 제공한 비식별 재구성 자료다. 분석팀 원본과 동일 코퍼스라는 주장은 하지 않는다.
- 백엔드 전체 752 passed / 2 skipped는 앞선 전체 시험 결과이며 실제 E5 화면 시험과 별도로 기록한다.
- 현장 전문가의 관련성·누락·대책 적절성·안전성 검증은 별도다.
- Docker/엘리스클라우드 배포, 외부 접속 공개 운영은 이번 검증에 포함되지 않는다.

프론트 재현 시험:
SAFEMATE_RUNTIME_DIR=비공개_실행설정_폴더
SAFEMATE_EXPECT_SEARCH=e5
SAFEMATE_TEST_OUTPUT=e5-integration-1111
node tests/live-integration.cjs
시험은 API 모델이 실제 e5인지 먼저 확인하며, 새 후보 endpoint 응답을 검증한다.
보고서/화면 캡처/다운로드 파일은 로컬 output/e5-integration-1111에 보관하고 Git에 올리지 않았다.
모델·기업 자료·DB·캐시·비밀키는 Git에 포함하지 않았다.
