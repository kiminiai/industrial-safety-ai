# 현장·작업 대화 입력 미리보기

요구사항 정의서(다경) No.2의 LLM 대화형 입력을 위한 백엔드 계약이다. 최신 프론트 원격 `c312e03`은 `TaskInputPage.jsx`에서 항목명 기반으로 입력을 나누고 검색한다. 이 문서의 새 API를 그 화면에 연결한 것은 아니다. 프론트·분석은 읽기만 한다.

## 요청과 응답

`POST /api/v1/work-input/preview`

```json
{
  "message": "현장명: 시험 창고\n작업명: 상자 운반\n작업 내용: 수동 대차로 상자를 옮깁니다.\n작업조건: 통로가 좁습니다.",
  "filled_fields": ["site_name"]
}
```

`message`는 원문 그대로 최대 6,000자다. 공백뿐인 입력, NUL, 잘못된 유니코드는 거절한다. `filled_fields`는 사용자가 이미 확인해 입력한 필드명이며 중복 없이 최대 5개다. 이전 대화 전체나 기존 필드 값을 보내지 않는다. 매 요청은 독립적이다.

응답 `proposals[]`는 `field`, `label`, `text`, `action`, `requires_confirmation:true`를 가진다. `text`는 입력 원문의 연속 부분 문자열이어야 한다. 새 값은 `set`, 이미 입력된 필드는 `replace` 후보지만 서버가 값을 적용하지 않는다. 분류된 항목이 틀릴 수 있으므로 원문과 필드 모두 사용자가 확인한다. 원문과 다른 문장·중복 필드·저장 필드 길이 초과는 결과 전체를 502로 거절한다. 잘라서 성공 처리하지 않는다.

| field | 확인 후 사용할 기존 저장 필드 | 최대 길이 |
|---|---|---|
| site_name | SiteInput.name | 300 |
| site_location | SiteInput.location | 500 |
| task_name | TaskInput.name | 300 |
| task_description | TaskInput.description | 10,000 |
| task_conditions | TaskInput.conditions | 5,000 |

추가 응답:

- `request_sha256`: 원문과 filled_fields 요청을 UTF-8 JSON으로 정렬·압축 직렬화한 SHA256. 화면은 요청 당시 입력과 현재 입력이 같은지도 대조해 늦게 도착한 후보를 자동 적용하지 않는다.
- `questions`: 채워졌다고 전달받지 않았고 이번 후보에도 없는 필드에 대한 고정 질문 최대 2개. AI가 안전 질문을 생성한 것이 아니다.
- `review_status:needs_user_confirmation`, `saved:false`, `search_performed:false`, `facts_verified:false`, `safety_assessed:false`.
- `model`, `contract:work-input-preview-v1`, 원문 확인 안내. `Cache-Control:no-store`.

빈 후보도 정상 응답이다. 빈 값을 “없음”, “안전”, 임의 작업명으로 채우지 않는다. 위치에서 현장 ID를 찾거나 기존 현장을 자동 덮어쓰지 않는다. 원문 일치 검사는 사실·안전성·분류 의미의 정확성 검증이 아니다.

## 연결 순서

백엔드 소유 클라이언트 `clients/risk-api.mjs`에 `previewWorkInput(body, options)`를 제공한다. 이 미리보기는 Idempotency-Key가 필요 없고 자동 재시도·저장이 없다.

1. 선택한 현장/확인된 입력의 필드명을 포함해 미리보기를 요청한다.
2. 사용자에게 분류 후보를 제시하고 항목·값을 수정/거절할 수 있게 한다. 기존 값 교체도 명시적으로 확인한다.
3. 현장은 기존 선택 또는 `POST /sites`, 수정은 기존 `PUT /sites/{id}` 충돌 계약으로 처리한다. 이 API에는 site_id가 없다.
4. 확인한 작업명·내용·조건을 기존 검색 요청에 사용한다. 검색된 근거와 사용자가 선택한 초안·직접 입력 위험요인을 기존 평가표 저장 계약에 전달한다.
5. 서버는 이 미리보기를 대화 이력이나 평가표로 저장하지 않는다. 미리보기 재요청에 따른 모델 결과 차이를 별도 버전 저장처럼 표시하지 않는다.

## 실행 설정과 오류

기본 비활성. `WORK_INPUT_ASSISTANT_ENABLED=1`일 때 활성화하며, `WORK_INPUT_MODEL`이 있으면 이 API에만 별도 로컬 모델을 사용한다. 미지정이면 기존 위험성평가 모델을 사용한다. 팀 시작 도구는 비공개 `runtime-paths.json`의 `work_input_assistant_enabled`, `work_input_model`을 전달한다. 현재 확인한 모델은 설치된 Ollama `qwen2.5:7b`다. 이 설정은 위험성평가 초안·TBM 모델 선택을 바꾸지 않는다. 모델 다운로드나 외부 전송을 하지 않는다.

기존 API 접근 제어를 적용한다. 비활성/모델 미설정 503, 입력 형식 422, 모델 사용 중 429, 잘못된 모델 응답 502, 시간 초과 504다. 검색·TBM 생성과 같은 세마포어를 사용한다. `MODEL_TIMEOUT_SECONDS`로 전체 호출 시간을 제한하고 제한 뒤 잠금을 해제한다. `capabilities.work_input`에 설정·모델·확인 범위를 공개한다.

## 실제 검증과 한계

실제 MySQL과 로컬 Qwen 7B로 합성 입력 4건(항목명 입력, 기존 조건 수정, 모르는 입력, 자연어 입력)을 확인했다. 원문 일치·교체 표시·빈 응답·추가 질문이 통과했고 미리보기 전후 전체 업무 DB와 운영 DB가 같았다. 확인한 값을 기존 SiteInput/TaskInput 저장 규격에 대입했다. 모델 분류 품질의 일반화나 실제 사용자 현장 자료 검증이 아니다.

팀 HTTPS에도 실행 코드 `39f4089`를 적용하고 같은 4건을 검증했다. 기존 Chrome 화면의 평가표 저장→TBM 구성 변경→8장/10장 PPTX는 별도 기존 흐름 검사이며, 새 입력 API의 화면 연결을 검증한 것은 아니다. 전체 백엔드 1,077개 통과·권한 조건부 2개 생략, 클라이언트 85개 통과다. 비공개 원문과 시험 응답은 서버 검증 폴더에 두고 Git에는 올리지 않는다.
