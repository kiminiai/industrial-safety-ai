# 분석 평가 재개 및 대화형 UI 백엔드 인계

## 현재 확인 범위

프론트 1835eeb, 백엔드 b8551e4, 실제 E5와 Python CPU Qwen, MySQL을 사용하는 매장 사설 HTTPS 환경이다. 실제 화면에서 검색·대책 생성·근거 확인·검토·저장, 같은 저장본의 일반 Chrome Excel 다운로드와 내용 대조를 완료했다. 한 작업의 기능 시험이며 전체 평가 질의·사용자 환경의 품질을 검증한 것은 아니다. 매장 PC가 실행 중이어야 접속되며 집 PC 이전은 미완료다.

현재 서버 자료는 사용자 제공 비식별 재구성 2,608행/2,501문서다. 분석팀 원본·기존 평가셋과 동일하다고 가정하지 않는다. 평가 전 GET /api/v1/capabilities의 search 모델·코퍼스·원본 SHA256을 기록하고 기존 평가와의 동일성을 확인한다.

## 민석님 평가 순서

1. 승인된 Tailscale 계정으로 현재 팀 HTTPS 주소에 접속한다. 고정 평가 입력과 작업조건, 모델·자료 버전, 검색 후보와 선택한 근거 ID를 기록한다.
2. 선택 근거로 새 초안을 생성한다. 이전 실행 결과는 새 프롬프트로 자동 갱신되지 않는다. 비교 시험은 각각 새로운 실행 ID로 구분한다.
3. 작성 화면의 AI 제안·참고 근거에서 실제 생성 대책과 과거 조치 참고, 원문·행·관리번호를 함께 확인한다. 평가표 입력란이 빈 상태와 생성 대책이 없는 결과를 구분한다.
4. POST /api/v1/drafts 응답의 run_id로 아래 JSON 또는 CSV를 조회해 원래 생성 문구와 인용 근거를 보관한다. CSV의 evidence 및 대책 배열은 JSON 문자열이다.
5. 기존 대책 반복, 작업조건 적합성, 원문 직접 지지 여부, 근거에 없는 주장, 위험요인 누락을 각각 기록한다. 생성된 대책 개수나 인용 ID 존재 자체를 안전성 점수로 사용하지 않는다.
6. 문제 공유에는 run_id, 후보 번호, 입력 조건, 선택 chunk_id, 문제 문구와 판정 이유를 포함한다. 원문·평가 라벨은 승인된 비공개 방식으로 공유하고 Git에는 집계·방법·코드만 올린다.

```text
GET /api/v1/drafts/{run_id}/review
GET /api/v1/drafts/{run_id}/review.csv
```

JSON/CSV 조회는 기존 API 인증과 사설 게이트웨이 허용 목록을 사용하며 모델 재호출·평가표 저장을 하지 않는다. generated_unreviewed는 미검증 문구가 생성됐다는 뜻, no_proposal는 대책이 없다는 뜻이다. 이전 기록에는 항목 기본값 때문에 필드 생략과 명시적 빈 배열을 구분할 수 없는 한계가 있다. 이번 기능 시험에서도 원문이 직접 뒷받침하지 않는 제안이 관찰돼 분석 검토 과제로 남겼다. 자동 안전성 판정이나 사후 문구 보정으로 감추지 않는다.

## 다경님 대화형 LLM UI에 제공하는 기존 계약

공유 대화에서 대화형 UI 전환 방향을 확인했다. 화면 구성·버튼·자동 입력 여부는 프론트/팀에서 결정하며 백엔드는 아래 기존 계약을 지원한다. 프론트 소스는 수정하지 않는다.

| 단계 | 백엔드 계약 | 구분할 내용 |
|---|---|---|
| 위험요인 검색 | POST /api/v1/search/risk-candidates | E5 검색이며 LLM 대책 생성과 별도 |
| LLM 초안 생성 | POST /api/v1/drafts, work_text와 선택 chunk_ids | run_id, data.candidates, evidence를 반환 |
| 실제 생성 대책 | data.candidates[].proposed_reduction_measures | 과거 조치 suggested_current_measures와 별도 |
| 작성용 변환 | POST /api/v1/drafts/{run_id}/assessment-preview | 선택 후보를 변환하고 review.items에 제안·원문을 보존, payload의 실제 조치는 자동 확정하지 않음 |
| 평가용 원본 확인 | GET /api/v1/drafts/{run_id}/review 또는 review.csv | 기존 실행의 생성 문구·근거를 읽기 전용 제공 |
| 저장 | POST /api/v1/assessments | 사용자가 확인한 payload, Idempotency-Key 필요 |
| 수정 | PUT /api/v1/assessments/{assessment_id} | expected_version과 Idempotency-Key로 충돌·중복 처리 |
| Excel | GET /api/v1/assessments/{assessment_id}/export.xlsx?expected_version=N | 저장본의 명시 버전만 출력. 작성중이면 먼저 저장본으로 저장 |

백엔드 형식·인증·인용 연결·저장·출력 오류는 백엔드에서 수정한다. 화면 잘림·스크롤·배치·제안 적용 동작은 재현 정보를 전달하고 프론트 담당자가 수정한다. 새 UI에서 추가 API가 필요하면 요청·응답 요구를 맞춘 뒤 백엔드에만 구현한다.
