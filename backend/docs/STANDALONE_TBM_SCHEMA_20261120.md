# 현재 운영 DB와 별도 TBM 저장 구조 — 2026-11-20

기존 ERD의 35개 표는 메인 업무22표와 계정13표다. 현재 `/tbm/api` 교육자료 서비스의 별도6표를 포함하면 관측 범위는 **3개 DB·41표**다. 하나의 DB에41표가 있거나 DB 간 FK가 연결돼 있다는 뜻이 아니다. 공개 QR의 격리 SQLite는 이 MySQL 명세 범위 밖이다.

## 읽기 전용 확인

- 메인35표는 기존 `scripts.check_schema_contract` 검사를 통과했다. 구조 지문 `e04ecb3fccd9c7a86fc706bf3355ce734468faa8e42806a823836873ecb6d99f`, 코어v2·TBM확장v1로 기존 명세와 같다.
- 별도 TBM은 운영 MySQL 메타데이터만 조회했다. 업무 행·계정 행·JSON 원문을 조회하지 않았고 DDL·INSERT·UPDATE·DELETE를 실행하지 않았다.
- 별도 TBM6표의 테이블 집합·열 이름·PK·request_id UNIQUE가 고정 소스 `c7855b424e4a5e4e6487085c2776b05dd26795ba`와 맞는지 대조했다. 실제 물리 FK는0개다. 숫자 버전 테이블이 없으므로 v번호를 만들지 않고 구조 지문으로 구분한다.
- 별도 TBM 관측 지문: `995b535e4a4a22274888bafcf9ac47f4be95ccdd7e0de5ae9cae7c0e38413ad5`.
- 전체 SQL 자료형/NULL의 소스 선언과 동등성, JSON 내부 구조·업무 행 참조·동시 DDL은 이번 추가 검사에서 검증하지 않았다. 아래 자료형/NULL은 관측 값이다.

## 흐름과 저장 경계

다음은 저장 역할과 응용 연결을 설명하는 흐름도다. 모든 화살표는 업무 흐름·응용 참조이며 물리 FK가 아니다. 메인 업무35표의 물리 FK는 기존 실행 명세를 참조한다.

```mermaid
flowchart LR
  UI[팀 React 화면] --> API[메인 API: 인증·권한·계측]
  API --> ACCESS[계정 DB 13표: 사용자·세션·이벤트·알림·승인 업무]
  API --> BUSINESS[업무 DB 22표: 평가표·불변 버전·검색 근거]
  UI --> TBM[별도 TBM API: 작업조건 확인·교육자료 생성]
  TBM --> INTAKE[별도 TBM DB: intakes / intake_replies]
  TBM --> PREVIEW[별도 TBM DB: previews]
  PREVIEW -. 사용자 검토 후 저장 .-> REV[별도 TBM DB: documents / revisions]
  REV -. 문서 보관상태 .-> STATE[별도 TBM DB: document_state]
  REV -. 불변 버전 기준 출력 .-> PPT[PPTX]
  ACCESS -. attempt / flow / UI 버전 응용 대조 .-> REV
```

`tbm_preparations` 등 메인 DB의 TBM 준비표와 `tbm_mvp_documents` 등 별도 교육자료 저장표를 같은 표로 합쳐 설명하지 않는다. 저장 성공과 사람의 검토·교육 실시·현장 대책 이행은 각각 별도 사실이다.

## 별도 TBM6표: 관측 필드

운영 소스는 `tbm/backend/tbm_reference_mvp/service.py`이며 이 문서 작성 중 해당 코드를 수정하거나 앱을 생성하지 않았다. 앱 생성 시 `create_all()`이 호출되므로 메타데이터 조회에 앱 초기화를 사용하지 않았다.

### tbm_mvp_document_state

|필드|관측 SQL 자료형|NULL|키|
|---|---|---|---|
|document_id|VARCHAR(36)|불가|PK|
|created_at|DATETIME(6)|허용||
|last_saved_at|DATETIME(6)|허용||
|archived_at|DATETIME(6)|허용||

물리 FK 없음.

### tbm_mvp_documents

|필드|관측 SQL 자료형|NULL|키|
|---|---|---|---|
|id|VARCHAR(36)|불가|PK|
|version|INTEGER|불가||

물리 FK 없음.

### tbm_mvp_intake_replies

|필드|관측 SQL 자료형|NULL|키|
|---|---|---|---|
|parent_id|VARCHAR(36)|불가|PK|
|answer_hash|VARCHAR(64)|불가||
|snapshot|LONGTEXT|불가||

물리 FK 없음.

### tbm_mvp_intakes

|필드|관측 SQL 자료형|NULL|키|
|---|---|---|---|
|id|VARCHAR(36)|불가|PK|
|snapshot|LONGTEXT|불가||

물리 FK 없음.

### tbm_mvp_previews

|필드|관측 SQL 자료형|NULL|키|
|---|---|---|---|
|id|VARCHAR(36)|불가|PK|
|snapshot|LONGTEXT|불가||

물리 FK 없음.

### tbm_mvp_revisions

|필드|관측 SQL 자료형|NULL|키|
|---|---|---|---|
|id|VARCHAR(36)|불가|PK|
|version|INTEGER|불가|PK|
|request_id|VARCHAR(80)|불가|UNIQUE|
|payload_hash|VARCHAR(64)|불가||
|snapshot|LONGTEXT|불가||

물리 FK 없음.

## 보존과 잔여 조건

스프레드시트 기존 가안 이미지와 11/19 비교 기록은 삭제하지 않고 새 운영 실측 탭에서 구분한다. 실제 필드 구조를 확인한 것이며 팀의 최종 ERD 승인, 회사별 양식 확정, 공공자료 확장 합의, 기존 JSON의 모든 연결 검증 또는 자동 복구 재부팅 성공을 대신하지 않는다. 이번 작업에서 DB·운영 서버·프론트/분석 코드를 변경하지 않았다.

관련: [기존35표 명세](SCHEMA_REFERENCE_20261118.md), [과거 가안 대조](ERD_STORE_COMPARISON_20261119.md), [참가자 TBM 불변 버전 대조](TBM_PARTICIPANT_QUALITY_HANDOFF_20261120.md).
