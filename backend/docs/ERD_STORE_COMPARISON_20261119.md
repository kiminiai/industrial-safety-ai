# ERD 가안과 매장 운영 구조 대조 — 2026-11-19

## 확인 근거

현재 매장 DB를 `scripts.check_schema_contract`로 읽기 전용 검사했다. 업무22표·계정13표, 코어v2·TBM확장v1이 코드와 일치했다. 계정DB는 숫자 버전 표가 없으며 구조 지문으로 구분한다.

전체 구조 지문: `e04ecb3fccd9c7a86fc706bf3355ce734468faa8e42806a823836873ecb6d99f`.
기존 [필드·물리 FK 관계도](SCHEMA_REFERENCE_20261118.md)의 지문과 일치하므로 그 명세는 현재 매장 구조에도 유효하다. 이 검사는 구조만 확인하며 업무 행을 읽거나 바꾸지 않았다.

스프레드시트 ERD시각화(도준)의 두 이미지를 화면에서 확인했다. 왼쪽은 `위험성 평가표 서비스 ERD(가안) v0.1`, 오른쪽은 위험성평가·TBM 통합 서비스의 과거 설계 가안이다. 과거 이미지는 삭제하지 않는다.

## 주요 차이

|대상|가안에 표시된 내용|현재 매장 메인 서비스|
|---|---|---|
|현장·평가표·작업·위험항목|왼쪽 `sites → assessments → assessment_tasks → risk_items`|현재 물리 테이블 및 FK와 대응. 이 연결만으로 전체 가안 일치라고 판단하지 않음|
|평가표 불변 버전|오른쪽 `evaluation.version` 중심 표현|`assessments` 현재본과 `assessment_revisions` 불변 버전을 분리 보관|
|로그인 사용자|오른쪽 `user.user_id BIGINT`, 관리자/현장안전/조회 역할|별도 계정DB `service_users.user_id VARCHAR(64)`, admin/worker/developer. 세션·로그인 방어·알림·계측도 별도 표|
|TBM|오른쪽 `tbm_meeting`, `tbm_participant`, `tbm_record`, 음성·번역 관련 필드|메인 API는 `tbm_preparations`, `tbm_preparation_revisions`, `tbm_preparation_requests`로 버전별 준비 자료를 보존. 과거 회의·음성·번역 설계를 현재 구현으로 소개하면 안 됨|
|개선조치·승인 업무|오른쪽 `action`과 FK 중심|현재 `service_work_items`와 `service_work_events`의 업무 종류·버전·이벤트로 관리. 평가표/TBM 연결은 DB 간 응용 계층에서 검증|
|계측·결과물 연결|과거 가안에 별도 표시 없음|`service_step_events`, `service_event_context`, `service_attempt_links`, `service_kpi_packets` 등. 실제 참가자 결과와 합성 verification을 구분|

## 현재 연결의 구분

```mermaid
flowchart LR
  sites[현장 sites] --> assessments[평가표 assessments]
  assessments --> tasks[작업 assessment_tasks]
  tasks --> risks[위험항목 risk_items]
  assessments --> revisions[불변 평가표 assessment_revisions]
  sites --> tbm[TBM 현재본 tbm_preparations]
  tbm --> tbmrev[불변 TBM tbm_preparation_revisions]
  users[별도 DB service_users] --> events[계측 service_step_events]
  users --> work[승인·조치 service_work_items]
  events -. 시도와 불변 버전 연결 .-> revisions
  work -. 승인된 평가표 버전 참조 .-> revisions
  tbmrev -. 스냅샷 내 평가표 버전 참조 .-> revisions
```

실선은 도해 방향의 물리 FK 연결이고 점선은 응용 계층 참조다. 상세 FK 방향·필드·복합키는 [실행 명세](SCHEMA_REFERENCE_20261118.md)를 따른다. `service_attempt_links` 등이 수행하는 연결을 도해에서는 간략화했다. 계정DB와 업무DB 사이에 실제 FK를 새로 만들었다는 뜻이 아니다. 별도 `/tbm/api` 앱 DB는 이번35표 명세 범위 밖이다.

## 남은 확인

현재 구조 검증과 가안 차이 정리는 완료했다. 팀이 최종 ERD를 승인했다거나 음성·번역·회의참석 기능까지 구현됐다는 의미는 아니다. WBS24·64의 팀 범위/변경절차 합의·공공자료 확장 범위는 남겨둔다. 현재 구현을 가안에 억지로 맞추기 위한 운영 DDL은 실행하지 않는다.
