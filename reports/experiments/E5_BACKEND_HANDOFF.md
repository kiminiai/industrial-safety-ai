# E5 검색 모듈 백엔드 인계 명세

## 1. 선정 모델
- 모델: intfloat/multilingual-e5-small
- 검색 방식: Dense-B
- 데이터: 기업 위험성평가 검색 문서 2,501건
- 검색 필드: search_text_work_risk

## 2. 검색 파이프라인
1. 문서에 "passage: " 접두어 적용
2. 사용자 질의에 "query: " 접두어 적용
3. 임베딩 정규화 후 코사인 유사도 검색
4. 원시 Top-20 검색
5. 공백 정규화 후 동일 위험요인 문장 통합
6. 최초 검색 순서를 유지하며 Top-5 후보 반환

## 3. 관련 코드
- src/retrieval/dense_search.py
- src/retrieval/search_risk_candidates.py
- src/retrieval/bm25_search.py

실행 예시:
python src/retrieval/search_risk_candidates.py --method dense-b --query "물류센터에서 수동 대차로 물품 운반" --pool-k 20 --top-k 5 --json

## 4. 모델 선정 근거
9개 평가 질의, A_v3 AI 잠정 관련성 판정 기준:
- BM25-B: P@5 0.044
- E5 Dense-B: P@5 0.111
- Hybrid-RRF: P@5 0.067
- BGE-M3 Dense: P@5 0.067

E5 Dense-B가 비교 방식 중 가장 높은 점수를 기록하여
서비스 1차 검색 모델로 선정함.

단, 전문가 검증 전이며 실제 현장 안전성이나
전체 물류센터 작업에서의 성능을 보장하지 않음.

## 5. 백엔드 연동 주의사항
- 기존 BM25 전용 검색 어댑터를 E5에 맞게 변경해야 함
- 기존 document_id와 source_records 등 출처 연결 유지
- 최종 위험요인 후보는 여러 검색 문서를 통합할 수 있음
- 대표 문서의 안전조치를 다른 문서의 조치와 혼합하지 않음
- 검색 점수는 위험등급이나 사고 발생 확률이 아님
- 기존 문서 검색 API와 후보 단위 응답의 차이를 확인해야 함
- 기업 원본 데이터 및 검색 JSONL은 GitHub에 올리지 않음
