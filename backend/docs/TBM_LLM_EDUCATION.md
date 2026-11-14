# TBM LLM 생성안 API · 2026-11-15

작업계획표 No.74의 백엔드 장표 내용 생성·변경 요청을 구현했다. 저장된 사용자 입력·선택 근거·현재 교육자료를 로컬 모델에 전달하여 **미리보기 → 명시적 저장 → 선택 버전 PPTX**로 연결한다. 기존 발췌 템플릿과 구성 변경 API도 유지한다. 프론트·분석 소스는 변경하지 않는다.

## 활성화

`TBM_PREPARATION_ENABLED=1`, 초기화된 TBM 테이블, 기존 로컬 LLM 설정이 필요하다. 새 기능은 기본 비활성이고 `TBM_LLM_EDUCATION_ENABLED=1`로 켠다. `TBM_LLM_MODEL`을 지정하면 동일한 로컬 서버의 해당 모델을 생성안에만 사용한다. 위험성평가 초안·기존 구성 변경 모델과 E5 검색 모델은 바뀌지 않는다. 모델 슬롯은 기존 생성 작업과 공유한다.

팀 시작 설정 `runtime-paths.json`의 `tbm_llm_education_enabled: true`, 선택적 `tbm_llm_model`이 위 환경 설정으로 전달된다. 모델은 먼저 별도로 설치해야 하며 앱이 자동 다운로드하지 않는다. `capabilities.tbm_preparation.llm_generation`은 설정된 연결 여부, `llm_generation_model`은 모델 이름이다. 현장 적합성이나 생성 품질 보증 값은 아니다.

## 생성·변경 미리보기

`POST /api/v1/tbm/preparations/{tbm_id}/education/generate-preview`

```json
{"expected_version":1,"instruction":"처음 작업하는 사람이 이해할 두 항목으로 구성해 주세요."}
```

API 키 또는 팀 게이트웨이의 기존 접근 방식으로 호출한다. 미리보기는 DB를 쓰지 않으며 Idempotency-Key가 필요 없다. 현재 교육자료가 있으면 변경할 초안으로 함께 전달한다. 선택 원본 스냅샷은 그대로 유지하고, 근거의 현재 현장 적용성은 별도 검토 대상이다.

응답에는 `expected_version`, `context_sha256`, `sections`, `model_name`, `prompt_version`, `request_sha256`, `unknown_fields`를 포함한다. `saved=false`, `model_generated=true`, `review_status=needs_human_review`, `facts_verified/safety_assessed/meeting_recorded=false`다. 각 항목은 `kind=ai_proposal`이며 출력문을 사실 확인 완료 자료로 표시하지 않는다. 모델명·요청 해시는 미리보기 진단 정보이며 저장본의 모델 실행 감사기록 또는 전문가 승인 증명은 아니다.

요청은 1,000자, 전체 생성 문맥은 UTF-8 24,000바이트 이하다. 출력 항목은 최대 12개, 항목 본문은 600자다. 모델의 출력 토큰 한도 때문에 길게 요청하면 실패할 수 있으며 잘린 응답은 저장 가능한 결과로 반환하지 않는다. 문맥 초과 시 내용을 몰래 자르지 않고 422를 반환한다.

오류: 비활성·모델 미설정 503, 모델 처리 중 429, 생성 전후 버전 변경 409, 빈 생성안·문맥 초과 422, 잘린 출력·잘못된 JSON·미선택 출처 인용 502, 모델 시간 초과 504. 실패 응답은 입력·근거·교육자료를 변경하지 않는다. 유효한 출처 ID라는 검사는 해당 문장을 실제로 뒷받침한다는 의미가 아니다.

## 검토본 저장과 출력

미리보기의 문장·질문·인용을 확인한 다음 기존 `PUT /api/v1/tbm/preparations/{tbm_id}/education`에 `expected_version`, `context_sha256`, `sections`만 보낸다. `Idempotency-Key`는 필수다. 현재 버전 및 입력·근거 해시를 다시 확인하고 같은 요청 재전송은 동일 저장본을 반환한다. 입력하지 않은 날씨·변경사항 등은 입력 필드에 채우지 않는다.

`ai_proposal`이 포함되면 `education.format_version=tbm-education-v2`, `mode=user_edited`, `education.model_generated=true`, 문서의 `model_generated=true`로 보존한다. 이 표시는 AI 제안이 포함됐다는 분류이며 사람이 실제로 검토했다는 증명은 아니다. 기존 v1/LLM 미사용 자료·과거 버전 조회·백업 복원은 유지된다. 새 DB 테이블은 없다.

`GET /api/v1/tbm/preparations/{tbm_id}/education.pptx?version=N`은 저장한 정확한 버전을 출력한다. 장표에 **AI 생성 제안 · 사실·현장 적합성 검토 필요**를 표시하고 노트에 원문·출처·버전·AI 포함 여부를 넣는다. 사용자 입력·참석·교육 실시·조치 이행 상태를 자동 변경하지 않는다.

백엔드 제공 클라이언트: `previewTbmEducation(id, version, instruction)` → 기존 `editTbmEducation(...)` → `downloadTbmEducation(id, savedVersion)`. 프론트 화면에서 이 새 API를 호출하는 연결 작업은 포함하지 않았다.

## 호환성과 중단

기존 발췌 템플릿의 `generateTbmEducation`은 계속 v1 자료를 만든다. 새 생성안을 저장한 이후에는 v2를 해석하지 못하는 구형 백엔드로 단순 되돌리면 안 된다. 기능만 중단할 때는 현재 코드를 유지한 채 `TBM_LLM_EDUCATION_ENABLED=0`으로 재시작한다. 기존 v2 기록은 계속 읽고 출력할 수 있다. 운영 기록을 덮어쓰거나 삭제하는 복원은 이 작업에 포함하지 않는다.

## 검증 기록

전체 회귀검사는 최초 구현 기준 1,037개 통과·권한 조건부 2개 생략이다. 이후 생성 지시·600자 제한·전용 모델 선택을 반영한 관련 검사 100개와 백엔드 클라이언트 검사 10개가 통과했다. 생성 전후 DB 무변경, 오래된 버전 거절, 생성 중 동시 수정, 미선택 인용·중복 인용·잘린 응답 거절, 저장 재시도, v1 이력 유지, v2 백업·복원 및 PPTX 본문·노트·AI 표시를 검사했다.

실제 로컬 1.5B 모델에서는 반복 출력으로 중단되거나 요청한 질문 형태를 놓치는 문제가 관찰됐다. 이를 성공으로 처리하지 않았으며 생성 모델 실검증 결과와 팀 HTTPS 적용 결과는 아래 후속 기록으로 구분한다. 기업 원본 자료 검색의 검증이나 안전 전문가 검수를 수행한 결과가 아니다.

### 별도 MySQL·실제 모델 검증

기존 위험성평가·구성 변경용 1.5B 모델은 유지하고, TBM 생성 전용으로 [Qwen2.5 7B의 공식 Ollama 모델](https://ollama.com/library/qwen2.5:7b)을 설치했다. 공개 가중치 다운로드만 외부 통신했으며 생성 요청은 기존 127.0.0.1 모델 서버에 전송했다. 기존 분석 E5 코드·가중치를 바꾸지 않았다.

합성 문서 20건이 있는 별도 `risk_stage_llm_1115_592466a3`에서 실제 E5 검색 후보 5건 확인 → 평가표 저장·재조회 → 평가표/검색 근거를 연결한 TBM 입력 저장 → 실제 7B 생성안 2항목 → v2 저장·2장 PPTX → 제목 앞에 '함께 확인' 추가 요청 → v3 저장·2장 PPTX를 확인했다. 두 PPTX의 본문·노트·인용·AI 표시가 각 DB 저장본과 일치했다. 미리보기의 DB 무변경, 저장 재전송, v2 이력 유지, 입력의 날씨·변경사항 미입력 유지, 기존 행 보존을 확인했다. 운영 DB와 원본 합성 시험 DB는 변경되지 않았다.

기록: 비공개 `llm-education-checks/stage-d88bcd3dbf99/verification.json`, 작업공간 `output/llm-education-1115/stage-verification.json`. 실제 기업 원본 검색이나 전문가 승인으로 보고하지 않는다. 이번 두 요청의 성공이 모든 자유 문장 요청의 정확성을 뜻하지 않으며 문장과 인용은 검토해야 한다.

### 팀 HTTPS 배포·검증

접속 주소는 [현재 팀 서버](https://desktop-qtp7f26.tailf0cb1c.ts.net)다. 승인된 Tailscale 팀 접근을 사용하며 별도 앱 비밀번호 로그인은 추가하지 않았다. 실행 중인 API와 게이트웨이의 코드 커밋은 `9c719c4c4978dc26cd01bc4573c2470391e9c460`이다. 이후 인계서만 갱신한 커밋과 실제 프로세스 커밋을 구분한다.

`scripts/deploy_team.ps1 -RuntimeDir <기존 비공개 런타임> -BackendOnly`로 업무·접근 DB 백업 후 API/게이트웨이만 재시작했다. 프론트 풀·빌드·복사를 하지 않았다. 기존 제공 파일 4개는 동일한 내용 식별자 `c9128b9326e97c741eb0deac941bf33bffa47bf57bf34735e633114f7d3a661b`를 유지했다.

| 확인 경로 | 실제 결과 |
|---|---|
| 기존 Chrome 화면 | 직접 작성 평가표 저장 → 기존 모델 구성 변경 → v2 8장/v3 10장 PPTX. 실제 MySQL 버전과 본문·노트·출처 일치 |
| 새 생성 API, 같은 팀 HTTPS | 합성 평가표·TBM 입력 저장 → 실제 `local:qwen2.5:7b`로 안내/확인 질문 2항목 → v2 저장·2장 PPTX → 제목에 '함께 확인' 추가 및 안내 문장의 질문형 변경 → v3 저장·2장 PPTX |
| 새 자료 검증 | 미리보기 DB 무변경, 명시적 저장·재전송, 입력·과거 버전 유지, 날씨/변경사항 입력값 미충전, 두 파일의 저장 원문·출처·AI 표시 일치 |
| 기존 기록 보존 | 배포 전 19개 업무 테이블의 모든 행 보존. 접근 DB 전체 동일. 프론트 체크아웃 `0d211c3` 및 제공 파일 동일. 본인 팀 식별 정상 |

합성 검증용 평가표와 TBM을 각 2건 추가해 현재 각각 7건이다. 실제 팀원 알림은 보내지 않았다. 원본 검색 자료가 0건이므로 운영 검색은 비활성이다. 실제 E5 검색 검증은 위의 별도 합성 자료 범위이며 기업 원본 연결 완료를 뜻하지 않는다. 프론트 새 생성 API 연결·실제 팀원 각자의 기기 접속·전문가 검수는 수행하지 않았다.

비공개 증거: `deploy-verifications/verification-ZorH3N`, `llm-education-checks/https-87132634080e`, 배포 전 보존 기준 `llm-education-checks/rollout-ddcdb1e8fd8c`. 작업공간 `output/llm-education-1115/deployment-verification.json`에 공개 가능한 결과 요약, `tbm-synthetic-reviewed-v3.pptx`에 합성 검증 출력본을 두었다. 비밀키·원본 DB·검색 파일·모델 가중치는 Git에 올리지 않았다.
