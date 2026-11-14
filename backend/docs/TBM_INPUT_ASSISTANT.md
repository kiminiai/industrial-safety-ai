# TBM 대화 입력 · 작업 날짜 지원

요구사항 정의서(다경) No.9의 당일 작업·날짜·날씨 대화 입력을 지원한다. `POST /api/v1/tbm/assistant`는 입력 후보만 반환하고 DB 저장·검색·실제 교육 기록을 하지 않는다. 화면은 프론트 담당자가 연결하며 이번 변경에서 프론트·분석 코드는 수정하지 않았다.

## 호환성과 날짜 선택

기존 요청에는 작업 날짜 후보를 반환하지 않는다. 날짜 입력을 연결하는 클라이언트가 `include_work_date:true`를 보내야 한다. 생략하면 기존 6개 텍스트 필드와 응답 형태를 유지한다. 백엔드 소유 클라이언트의 기존 `suggestTbmFields(body)`를 그대로 사용할 수 있다.

```json
{
  "message": "작업 날짜를 2028년 2월 29일로 바꿉니다.",
  "filled_fields": ["work_text", "work_date"],
  "include_work_date": true
}
```

날짜 제안은 다음 항목을 반환한다.

```json
{
  "field": "work_date",
  "label": "작업 날짜",
  "text": "2028-02-29",
  "source_quote": "2028년 2월 29일",
  "normalization": "explicit_calendar_date",
  "requires_confirmation": true,
  "action": "replace"
}
```

`source_quote`는 입력 원문에 존재하는 연속 문자열이다. 서버가 달력상 유효성을 확인한 뒤 `text`를 저장 필드의 ISO 형식으로 변환한다. 원문에 없는 ISO 날짜를 모델이 만들어 반환하면 사용하지 않는다. `action`은 기존 입력이 있다고 전달받은 경우 `replace`, 그 외 `set`이며 서버가 기존 값을 바꾸지 않는다.

지원 형식은 연·월·일이 모두 있는 `YYYY-MM-DD`, `YYYY/M/D`, `YYYY.M.D`, `YYYY년 M월 D일`이다. 0 채움 없는 월/일도 지원한다. 윤년을 확인한다. “내일”, “다음 금요일”, 연도 없는 날짜, 날짜 범위, 존재하지 않는 날짜는 자동 해석·보정하지 않는다. 현재 PC 날짜·날씨를 조회하거나 채우지 않는다.

날짜 후보의 형식이 맞지 않거나 날짜 후보가 중복되면 해당 후보를 제외하고 `issues`에 `EXPLICIT_DATE_REQUIRED`를 반환한다. 모델이 아예 날짜 후보를 반환하지 않은 경우에는 `issues`가 비어 있을 수 있다. 두 경우 모두 날짜 값이 자동 생성되지 않는다. 원문과 일치하는 다른 텍스트 입력 후보는 유지한다. 날짜 모드 응답에는 `date_policy:explicit_year_month_day_only`, `requires_confirmation:true`, `facts_verified:false`가 포함된다.

7개 지원 필드: `work_text`, `work_date`, `weather`, `work_plan`, `company_rules`, `changes`, `additional_notes`. 날짜 외 `text`는 원문을 그대로 인용하며 기존 응답 모양을 유지한다. 모델의 필드 분류가 의미상 정확한지와 입력 사실의 진위는 사람이 확인한다. 날짜 변환 성공은 교육 실시·예정 확정 증명이 아니다.

## 저장·수정·출력

1. 사용자가 원문과 후보를 확인한 뒤 날짜 후보 `text`를 `PreparationInput.work_date`에 명시적으로 적용한다. 확인하지 않은 후보는 버린다.
2. 기존 `POST /tbm/preparations` 또는 `PUT /tbm/preparations/{id}`로 전체 입력을 저장한다. 요청 키와 수정 시 `expected_version`을 유지한다.
3. 입력 날짜를 수정하면 기존 교육자료를 그대로 새 날짜에 재사용하지 않는다. 기존 계약에 따라 교육자료가 비워지며 명시적으로 재생성한다.
4. `/education.pptx?version=N`은 해당 버전의 날짜를 표시한다. 과거 버전과 과거 PPTX는 원래 날짜를 유지한다.

미리보기는 `saved:false`, `Cache-Control:no-store`이며 저장 요청 키가 없다. 모델 분류 과정에서 DB를 변경하지 않는다. 제목·현장 선택과 사용자 확인은 기존 입력/저장 절차를 사용한다.

## 모델과 운영 설정

`TBM_PREPARATION_ENABLED=1`이 필요하다. `TBM_INPUT_MODEL`을 지정하면 TBM 입력 분류만 해당 로컬 모델을 사용한다. 미지정 시 기존 위험성평가 모델을 사용한다. 팀 실행 설정은 비공개 `runtime-paths.json`의 `tbm_input_model`이다. 현재 실제 확인한 모델은 기존 설치된 `qwen2.5:7b`다. 일반 위험성평가 초안, TBM 내용 생성, TBM 구성 변경 모델 설정은 바꾸지 않는다.

기존 로컬 전용 모델 경로와 공유 생성 잠금을 사용하며 `MODEL_TIMEOUT_SECONDS`로 호출 시간을 제한한다. 시간 초과 후 잠금을 해제한다. capabilities의 `tbm_preparation.conversational_input`, `input_model`, `input_date`를 확인한다. 날짜 지원은 명시적 opt-in이고, 기능 비활성/모델 미설정 시 기존 503 처리를 따른다.

## 검증 범위

분리된 실제 MySQL과 로컬 Qwen 7B에서 합성 입력 4건(한국어 전체 날짜, ISO 날짜 수정, 상대 날짜, 잘못된 날짜)을 검증했다. 미리보기 단계의 DB 무변경을 확인한 뒤 시험자가 확인한 값을 별도 저장했다. v2의 `2028-02-29`, 변경·재생성한 v4의 `2028-03-01`이 각 7장 PPTX 전체 페이지와 발표자 노트에 반영됐으며 과거 v2 재출력도 원래 날짜를 유지했다. 저장 재전송 결과가 같고 기존 DB 행도 보존됐다.

팀 HTTPS에도 실행 코드 `3260b0f`를 적용하고 같은 실제 모델 4건 및 날짜 저장·변경 전/후 각 7장·과거 버전 재출력을 검증했다. 기존 Chrome의 평가표 저장·TBM 구성 변경·8장/10장 출력은 별도 기존 흐름 검사다. 전체 백엔드 1,110개 통과·권한 조건부 2개 생략, 클라이언트 85개 통과다. 기존 업무 기록·접근 DB·프론트 파일을 보존했다. 현장 분류 품질 일반화·새 사용자 화면 연결·실제 교육 수행 검증은 아니다.
