# 위험요인 후보 제외·재조회 — 백엔드 2026-11-12

POST /api/v1/search/risk-candidates의 기존 query에 선택 필드 excluded_candidate_ids를 추가했다.
제외 요청에는 직전 응답의 expected_search_fingerprint를 함께 보낸다. 제외 ID는 응답의 candidate_id다.
최대 20개, 중복 불가다. 검색 버전이 바뀌거나 해당 검색 풀에 없는 ID는 409, 버전 누락·잘못된 입력은 422다.
같은 query와 누적 제외 ID를 보내면 동일 상위 20문서 풀의 위험요인 그룹에서 제외하고 원래 순서대로 최대 5개를 반환한다.
제외한 그룹의 모든 보조 문서도 함께 제외되므로 같은 위험요인이 다른 문서로 재등장하지 않는다.
풀이 소진되면 no_results다. 범위 밖 검색·임의 후보 보충·분석 순위 수정·자동 관련성 점수화는 하지 않는다.
기존 counts 필드와 원본/보조 출처는 유지한다. selection에 제외 목록·남은 고유 위험 개수·풀 범위를 추가했다.

## 검토 경고

- 전체 review_flags: FEWER_THAN_FIVE_CANDIDATES, RAW_POOL_DOMINATED_BY_DUPLICATE_RISKS.
- 후보 review_flags: CONDITION_ALIGNMENT_UNREVIEWED, REPRESENTATIVE_CURRENT_MEASURE_MISSING, REPRESENTATIVE_ADDITIONAL_MEASURE_MISSING.
- review_status는 needs_human_review다. 조치가 없으면 null을 유지하고 다른 문서의 조치로 채우지 않는다.
- 이 플래그는 결측·개수 사실과 미검토 상태이며 현장 적합성·안전성 판정이 아니다.

## 프론트 인계

기존 요청은 계속 동작한다. 새 제외·재조회 버튼은 프론트에서 위 필드를 보내도록 연결해야 한다.
현재 화면의 체크박스로 초안에 넣을 근거를 선택하는 기능과 별개다. 이번 변경에서 프론트 화면을 수정하지 않았다.
분석 파트의 src/ 코드는 수정하지 않았다.

실제 사설 HTTPS E5 검증: 대차 시나리오 4개 후보 중 2개 제외 시 2개만 반환, 전체 제외 시 0개 반환. 검색 버전 동일·DB 쓰기 없음 확인.
최종 회귀 시험: 848개 통과, 2개 건너뜀. 서버 연결 점검 16개 통과.

## 프론트 인계용 호출 모듈 추가

backend/clients/risk-api.mjs의 excludeRiskCandidates(snapshot, rejectedIds)를 사용한다.
riskCandidateExclusionRequest는 직전 query·search_fingerprint와 누적 제외 ID를 유지하고 현재 응답에 없는 선택을 거부한다. 원본 응답은 수정하지 않는다.
기존 searchRiskCandidates 직접 호출도 유지한다. 빈 결과가 오면 새 후보를 만들거나 자동 반복하지 않는다.
capabilities.risk_candidates.human_exclusion과 exclusion_requires_search_fingerprint, review_flags로 기능 지원을 확인할 수 있다.
게이트웨이 오류에 백엔드 X-Request-ID가 없으면 X-Team-Request-ID를 오류 추적 번호로 사용한다.
이번 단계는 백엔드 소유 호출 모듈 인계이며 프론트의 버튼·경고 표시 적용은 별도다.
검증: 호출 모듈 82개 통과, E5·실제 HTTP 경계 시험 27개 통과·1개 건너뜀. 실제 E5 API를 호출 모듈로 재조회해 제외·검색 버전 보존을 확인했다. DB 쓰기는 하지 않았다.

## 화면 연결 완료 — 후속 갱신

위의 프론트 별도 적용 상태는 후속 작업으로 해소했다. integration/safemate-ui-1111 브랜치에 제외·초기화·검토 경고 화면을 연결했다. 실제 HTTPS E5 화면에서 후보 제외, 남은 선택 보존, 제외된 근거 선택 해제, 전체 소진, 초기화 복구를 확인했다. 프론트 빌드와 호출 모듈 시험 8개 통과. 이번 시험은 모델 생성·DB 저장을 다시 실행한 시험이 아니다.
