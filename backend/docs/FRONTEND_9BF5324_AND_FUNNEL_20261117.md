# 최신 프론트 연동 검증과 다음 백엔드 작업 (2026-11-17)

프론트 9bf5324를 pull했다. 백엔드 fed4fa3와 분석 e0a5850는 최신이었다. 프론트 애플리케이션/분석 코드는 수정하지 않았다. 검증용 프론트 테스트는 저장소 외부 output에 보관하며 프론트 브랜치에 커밋하지 않는다.

## 연동 검증

최신 UI 검증 서버에서 띄어쓰기가 포함된 작업명/작업 내용/작업 조건이 분리되어 실제 검색·AI 초안·평가표에 전달되는 것을 확인했다. 5개 위험요인의 개별 조치·등급·담당자·부서·기한, 신규 추가와 다른 항목 삭제 후 5건 저장·재열기·Excel·원래 v1 보존을 확인했다. 기존 저장 API로 호환되므로 새 저장 API를 만들지 않았다. 합성 모델/API 단위 검사와 실제 E5/LLM UI 검사를 구분한다.

선택된 A 위험요인을 삭제하면 B가 선택돼도 조치 입력에 A 값이 남는 UI 결함을 재현했다. B의 DB 원본은 정상이며 해당 재현 편집본은 저장하지 않았다. MeasureEditor의 useState 초기값과 taskIndex:riskIndex 키 재사용을 점검하도록 프론트에 요청한다. 사용자가 프론트 담당자 수정을 선택했으므로 직접 수정하지 않았고 최신 프론트 운영 교체도 보류한다.

## 새 백엔드: 이슈 #14 단계 관측 집계

기존 관리자 GET /api/v1/admin/kpi/funnel 응답에 funnel_summary를 추가했다. 필수 from_ts/to_ts/flow_version/ui_version 및 기존 items는 유지한다. 워커 403. DB 스키마 변경·원시 이벤트 수정·신규 이벤트 수집은 없다.

- assessment-v3-*와 tbm-v4-*의 현재 단계 계약만 집계한다. 다른 계약은 supported=false, 기존 원시 items는 유지한다. flow_id/flow_version/ui_version별로 분리한다.
- 조회 수신 구간에서 첫 step_enter가 관측된 사용자/attempt만 observed_started_attempts에 넣는다. 편집·구간 밖 시작·누락은 attempts_without_observed_start로 분리한다. 완전한 이력 검증을 한 신규 건수는 아니다.
- 시작 이후 flow_complete가 관측된 건수와 관측 분모 기준 완료율을 제공한다.
- 단계별 reached_attempts/advanced_attempts/conversion_percent와 not_observed_advancing을 제공한다. 다음 단계의 event_index는 현재 진입보다 커야 한다. 미진행 관측을 실제 이탈로 확정하지 않는다.
- 단계별 활동시간 중앙값은 방문별 마지막 event_index의 active_ms만 합산한 뒤 시도별 중앙값을 낸다. 화면 가시·포커스·비대기 관측이며 실제 집중 시간이나 품질 통과를 의미하지 않는다.
- 완전 이력 검증·이탈 자동 판정·품질 합격·오류율의 미확보 분모는 임의 추정하지 않는다.

## 검증

관련 백엔드 119개, 프론트 기존 27개·빌드 통과. 별도 서버에서 원시 DB 이벤트 84건과 신규 집계를 대조해 시작 2건·각 단계 도달 수 일치, 워커 403을 확인했다. 최신 UI의 표시 결함 해결/운영 교체 완료로 표현하지 않는다. 기존 메인 서비스와 별도 졸라맨 TBM 연결은 유지한다. 실제 UX·안전성·KPI 달성 판정은 포함하지 않는다.

참조: https://github.com/kiminiai/industrail-safety-ai/issues/14
