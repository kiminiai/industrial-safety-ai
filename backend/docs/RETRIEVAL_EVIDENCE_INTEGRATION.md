# 분석 근거 모듈 백엔드 연동

분석 e0a585016a92705ee03ae87a5f6acae3b4e5bb68의 src/generation/build_evidence_bundle_v2.py를 backend/app/vendor/analyst_evidence.py에 원문 그대로 보관했다. Git blob f1a0ca250528d0c796925cd52f5a92e5c8235bbe를 검사하고 build_bundle 함수를 직접 호출한다. 원본 분석 브랜치는 수정하지 않는다. 변경된 분석 모듈은 재검토 후 해시를 갱신해야 한다.

## 질문에 대한 결정

1. Python 함수 직접 호출로 연동한다. E5 모델·JSONL·임베딩은 기존 서버 초기화 경로를 유지하고 매 요청마다 다시 읽거나 별도 CLI를 실행하지 않는다. 이미 원본 DB와 대조한 검색 문서의 메타데이터·출처를 근거 모듈에 전달한다. 검색 순위·공백 기준 통합·최대 5개 정책은 그대로다.
2. 기존 POST /api/v1/search/risk-candidates 응답(contract_version=risk-candidates-v1, items)은 유지한다. 분석 모듈 결과를 각 items[].evidence_bundle에 추가한다. 기존 프론트가 쓰는 candidate_id, search_fingerprint, citation_chunk_id, catalog_id, supporting_documents, source_records는 제거하지 않는다.

evidence_bundle은 분석 모듈의 current_measure_candidates/additional_measure_candidates/reference_documents/evidence_status/draft/review_status/human_review_required/approved 구조를 유지한다. 각 문서·대책 후보에는 document_uid, source_records, citation_chunk_id, catalog_id를 추가해 기존 백엔드 근거 매핑을 연결한다. DOC-...는 검색 문서 ID, citation_chunk_id는 DB 인용 ID이므로 서로 대체하지 않는다.

추가 대책은 원본 문서별 후보로 유지하며 대표·보조 문서의 조치를 합쳐 확정하지 않는다. draft의 세 값은 null, approved=false, pending 상태다. LLM 제안은 기존 drafts 및 review API에서 별도로 유지하고 이 묶음에 원본처럼 넣지 않는다. not_found_in_pool은 검색된 범위에서 필드가 없다는 뜻이며 전체 자료에 대책이 없다는 뜻이 아니다. 검색 점수·출처 연결이 안전성·현장 적합성을 보증하지 않는다.

응답 상위 evidence_processing에 모듈 계약·분석 커밋·blob을 기록하고 기존 snapshot_id에 포함한다. retrieval 자체의 기존 고정 코드·모델 식별과 구분한다. API 추가 필드로 프론트가 자동 표시되는 것은 아니다.

기본 합성 시험은 문서별 원문·순서·출처·결측·변경 독립성·자동 승인 거절을 확인한다. 실제 HTTPS 시험은 원본 코퍼스 E5 검색→모듈 결과 대조→모델 초안→MySQL 저장→Excel→TBM/PPTX와 기존 Batch API를 확인한다. 이는 현장 안전관리자의 의미적 적합성 판정과 별개다.
