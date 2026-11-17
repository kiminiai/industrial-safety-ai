# E5 검색 및 안전대책 근거 처리 모듈 인계

## 1. 목적

위험성평가표 작성 지원 서비스에서 사용자 작업정보를 이용해
관련 위험요인을 검색하고, 기업 원본 문서의 안전조치와
추가 위험감소 대책을 출처와 함께 제공한다.

본 모듈은 위험성평가표의 최종 승인이나
안전대책의 현장 적합성 판단을 수행하지 않는다.

## 2. 관련 파일

- src/retrieval/dense_search.py
- src/retrieval/search_risk_candidates.py
- src/generation/build_evidence_bundle_v2.py
- reports/experiments/E5_BACKEND_HANDOFF.md

입력 데이터:
- data/processed/risk_documents.jsonl

기업 데이터 및 검색 원본은 GitHub에 업로드하지 않는다.

## 3. 처리 흐름

1. 사용자 작업정보로 E5 검색 실행
2. 원시 Top-20 검색
3. 동일 위험요인 문장 통합 후 최대 Top-5 반환
4. 원본 document_id로 검색 문서 조회
5. 문서별 작업정보·안전조치·출처 보존
6. 검토용 위험요인 및 대책 후보 반환

## 4. E5 검색 실행

python src/retrieval/search_risk_candidates.py \
  --method dense-b \
  --query "물류센터에서 수동 대차로 물품 운반" \
  --pool-k 20 \
  --top-k 5 \
  --json

검색 결과 주요 필드:
- query
- retrieved_documents
- candidates
  - risk_factor
  - representative_document_id
  - score
  - metadata
  - source_ids
  - supporting_documents

Top-5는 최대 개수이며, 중복 통합 후
실제 반환 후보는 5개보다 적을 수 있다.

검색 점수는 위험등급이나 사고 발생 확률이 아니다.

## 5. 근거 구조화 모듈

사용 함수:

from src.generation.build_evidence_bundle_v2 import (
    load_documents,
    build_bundle,
)

documents = load_documents(
    Path("data/processed/risk_documents.jsonl")
)

result = build_bundle(search_result, documents)

위 예시는 Path 및 search_result가 준비되어 있다고 가정한다.

반환 구조:
- query
- retrieval_method
- retrieved_documents
- candidates
  - risk_factor
  - representative_document_id
  - reference_documents
  - current_measure_candidates
  - additional_measure_candidates
  - current_measure_evidence_status
  - additional_measure_evidence_status
  - draft
  - review_status
  - human_review_required
  - approved

대책 후보별 보존 정보:
- text
- document_id
- source_ids
- work_step

현재 구현은 문서별 원문을 보존하며
대책의 의미적 중복 제거는 수행하지 않는다.

## 6. 근거 부족 및 검토 처리

근거 상태:
- available: 검색 범위 내 관련 필드가 존재
- not_found_in_pool: 검색 범위 내 관련 필드가 없음

not_found_in_pool은 전체 데이터에 대책이
없다는 뜻이 아니다.

검토 전 기본 상태:
- draft.current_measure = null
- draft.additional_measure = null
- draft.llm_suggestion = null
- review_status = pending
- human_review_required = true
- approved = false

지원 문서의 대책을 대상 작업에 자동 확정하지 않는다.
대표 문서와 지원 문서의 작업조건은 각각 유지한다.

## 7. LLM 적용 관련 판단

Qwen2.5-1.5B-Instruct 실험:
- 기존 대책 재작성: 30건
- 근거 제공 여부 A/B: 20쌍, 생성 40건

확인된 오류 유형:
- 기존 안전조치 반복
- 참고 대책 일부 누락
- 조치 의미·대상 변경
- 근거 없는 추가 내용 생성

따라서 현재 버전에서 Qwen 생성 대책을
최종 추가 위험감소 대책으로 자동 승인하지 않는다.

LLM 기능을 연결한다면:
- 원본 근거와 별도 필드 사용
- 원본 대책 덮어쓰기 금지
- 사람 검토 필요 상태 유지

LLM을 사용한 최종 서비스 품질은 미검증이다.

## 8. 백엔드 연동 시 주의사항

1. 검색 로그가 JSON 표준 출력에 혼입되지 않도록 처리
2. NaN 등 비표준 JSON 값을 null로 변환
3. 검색 결과가 0건이거나 근거가 비어 있는 경우 처리
4. document_id로 원본을 찾지 못하면 오류 처리
5. 검색 후보 수가 5개 미만이어도 정상 처리
6. 중복 대책과 서로 다른 문서의 조치를 임의로 병합하지 않음
7. 점수만으로 위험성 또는 현장 적합성을 판단하지 않음
8. 기업 원본 데이터 접근 권한과 배포 환경 별도 확인

## 9. 현재 검증 범위

테스트 질의:
물류센터에서 수동 대차로 물품 운반

결과:
- 검색 문서: 20건
- 고유 위험요인 후보: 4건
- 문서별 출처 보존: 통과
- 원본 대책 일치: 통과
- 검토 전 자동 승인 방지: 통과

미검증:
- 실제 백엔드 API 호출
- 프론트엔드 연동
- 동시 요청 및 성능
- 현장 안전관리자 검토
- 실제 E5 검색과 Qwen 생성의 전체 서비스 품질

## 10. 개발팀 확인 필요

- 백엔드에서 검색·근거 처리 함수를 직접 호출할지
- API 응답에 어떤 필드를 노출할지
- 원본 JSONL 및 E5 캐시의 배포 위치
- 검토 상태와 승인 처리의 담당 시스템
- LLM 제안을 현재 개발 범위에 포함할지
