# 현재 운영 DB와 별도 TBM 저장 구조 — 2026-11-20

## 후속: 자료형·NULL 대조까지 확인

별도 TBM6표를 `scripts.check_standalone_tbm_contract`로 다시 검사했다. 앱을 import/생성하지 않고 고정 소스의 스키마 선언 구간 해시를 확인한 뒤, MySQL `START TRANSACTION READ ONLY`에서 메타데이터만 조회했다. 열 순서·SQL 자료형·문자열 길이·DATETIME(6) 정밀도·NULL·PK 순서·물리FK·필수request_id UNIQUE·InnoDB가 계약과 일치했다. 관측 지문은 아래 기존 지문과 동일하다. 실제 업무 행 조회나 저장 구조 변경은 없다. 아래의 ‘전체 SQL 자료형/NULL 동등성 미검증’은 초기 검사 당시 한계이며 이번 대조로 보완됐다. Collation 의미·DEFAULT/CHECK·추가 인덱스/고유제약·JSON 연결·동시DDL·실제 버전 숫자는 검증 대상이 아니다.

운영 읽기 전용 검사 실행 예:

```powershell
python -X utf8 -m scripts.check_standalone_tbm_contract --runtime-dir <비공개-runtime> --output-dir <새-검사폴더> --database-name tbm_reference_mvp_1116 --mysql-user tbm_mvp --mysql-port 3307
```

기존 출력 폴더는 덮어쓰지 않는다. 오류 메시지는 드라이버의 주소·비밀번호를 포함하지 않도록 예외 종류만 출력한다. 이 도구는 초기화·마이그레이션·백업복원 도구가 아니다.

## 스키마 변경 시 백엔드 절차

1. 메인 업무22표·계정13표·별도TBM6표·공개체험SQLite 중 변경 대상을 먼저 고정한다. DB 간 JSON 참조를 물리 FK로 표시하지 않는다.
2. 현재 구조/코드/출력 버전을 보존하고 변경 열·데이터 이관·롤백·영향 API를 명시한다. 자료형 차이를 도구의 자동 수정으로 숨기지 않는다.
3. 별도 복사본에 명시적 변경을 적용하고 저장·불변 버전·중복요청·출력 및 복원 시험을 수행한다. 운영에 `create_all()`만 실행한 것을 이관 완료로 간주하지 않는다.
4. 검토된 새 계약과 ERD를 함께 갱신한다. 운영 변경은 해당 이관 범위의 승인을 확인한 뒤 진행한다. 현재 운영 DB는 이번 검사로 변경하지 않았다.
5. 변경 후 구조 검사와 원본/이관 결과 대조를 남기고 팀 최종 수용을 기록한다. 기술 대조 완료만으로 WBS24·64의 팀 ERD 합의를 완료 처리하지 않는다.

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
