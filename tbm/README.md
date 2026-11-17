# TBM 작업조건 기반 안전교육 생성 · 팀 테스트

**최신 운영 인계: [작업조건 기반 자동 생성 v13](HANDOFF_CONTEXT_20261117.md).**

현재 수정 브랜치는 `fix/tbm-context-generation-1117`입니다. 기존 7B 모델로 작업단계·조건부 위험 설명을 생성하고, 원문 수칙과 출처를 연결해 검토·MySQL 저장·졸라맨 이미지 포함 PPTX 출력을 제공합니다. 현장 확인 질문의 주제는 해당 원문 수칙의 범위에서 선택합니다.

운영 주소에서 기존 세 시나리오의 새 생성·저장·재조회·PPTX 출력이 모두 통과했고, 백엔드 회귀 시험은 73개 통과했습니다. [실행 기록](tests/results/context_generation_20261117.json)에는 이전 운영 실패와 고정장치 직접 선택 회귀 결과도 구분해 보존했습니다.

프론트·분석 코드는 변경하지 않았습니다. 원문만 나열하는 우회나 수동 교육안 대체를 사용하지 않습니다. 새 안전대책이나 현장 이행 완료를 근거 없이 생성하지 않습니다.

이전 자료 확장 기록은 [2026-11-17 인계](HANDOFF_20261117.md)에 있습니다.

---

## 2026-11-16 초기 버전 기록

아래 내용은 초기 버전의 범위와 검증 이력입니다. 현재 생성 방식과 운영 결과는 위 최신 인계 문서를 확인하세요.

별도 브랜치 `feature/tbm-reference-mvp-1116`, 시작점 `3996fde`. 기존 프론트·분석·운영 애플리케이션 파일을 수정하지 않는다. 새 UI와 API는 이 폴더에만 있으며 기존 PPTX 렌더러를 읽기 전용으로 재사용한다.

## 제공하는 흐름

작업 설명 → **LLM 추가 질문·답변** → 모호한 장비 후보 추정·사용자 확인 → 조건·날짜 확인 → 보유 공식 자료 검색·선택 → 원문 기반 TBM 초안 또는 일반 TBM 기본 진행안 → 검토·수정 → MySQL 버전 저장 → PPTX 다운로드.

LLM이 새 안전대책을 자유롭게 쓰는 기능은 이번 릴리스에 포함하지 않는다. 초기 재서술 시험에서 원문의 시점을 바꾸거나 장문을 반복하는 문제가 발견되어, 모델은 항목 ID만 선택하고 서버가 확인한 원문을 그대로 연결한다. 사용자 수정 내용과 원문·모델 선택 기록은 각각 보존한다. 질문 선택의 현장 적합성·안전성은 전문가 검토가 필요하다.

## 실제 자료와 한계

- 고용노동부/대한민국 정책브리핑 공식 문서 3건, 발췌 6건. `sources.json`에 다운로드 ID·발행일·승인된 PDF SHA256을 고정했다.
- [2026-08-30 제조업 기계·기구 점검자료](https://www.korea.kr/briefing/pressReleaseView.do?newsId=156775997): 지게차 4쪽, 크레인 6쪽, 컨베이어 8쪽의 번호형 점검 항목을 초안 근거로 사용한다. 제조업 자료를 물류센터 전체 문제로 일반화하지 않는다.
- [2026-08-04 지게차 추락 사례](https://www.korea.kr/briefing/pressReleaseView.do?newsId=156773268): 사고사례 참고용. 단독으로 대책 초안을 만들지 않는다.
- [2024-04-29 TBM 안내](https://www.korea.kr/briefing/pressReleaseView.do?newsId=156627842): 일반 진행 참고용. 과거 보도자료를 현재 법령 자문으로 제공하지 않는다.
- 각 원문 페이지의 **텍스트에 한한 공공누리 제1유형** 고지를 확인했다. 사진·이미지는 사용하지 않는다. 이용조건이 확인되지 않은 시트의 물류창고 매뉴얼·기존 TBM 가이드 PDF는 본문 적재에서 제외했다.
- 원본 점검표의 크레인·컨베이어 페이지 하단에 지게차 문구가 반복되어, 해당 하단 문구는 생성 근거에서 제외했다. 원본 PDF와 전체 페이지 텍스트는 별도로 보존한다.
- 검색은 검수한 소수 자료의 장비 태그 매칭이며 E5나 인터넷 전체 검색이 아니다. 정비·이물질 제거/보행 동선/인양 조건은 공식 항목 안에서 관련어로 후보를 좁힌다. 검색 결과는 안전 적합성 점수가 아니다.
- 선반·손수레·롤테이너용 직접 대책 근거는 현재 없다. 이 경우 2024년 공식 보도자료의 TBM 정의 단락만 인용한 **기본 TBM 진행안**을 만든다. 작업내용 공유·현장 위험 확인·안전 작업방법 논의의 틀이며, 작업별 위험·대책은 미확인 항목으로 남긴다. 관련 없는 장비 점검표나 가상의 대책으로 채우지 않는다.

## 실행 환경

- 팀 공유 주소: **https://desktop-dvrjegp.tailf0cb1c.ts.net:8443/**. 기존 승인된 Tailscale 계정으로 연결한다. 별도 앱 로그인은 없다.
- 로컬 API/UI: `http://127.0.0.1:8051/`. 기존 8000/8001/8040 서비스와 443 공유 설정은 유지하고 TBM용 8443 프록시만 추가했다. Funnel은 켜지 않았다.
- 모델: 이미 로컬에 보유한 `qwen2.5-1.5b-instruct-q4_k_m.gguf`, 별도 llama.cpp `8052`, alias `tbm-qwen`, temperature `0`, max_tokens `600`, context `8192`, CPU 4 threads.
- 실제 가중치 SHA256: `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`; 크기 1,117,320,736 bytes. llama.cpp build `b12282-aa75ff323`.
- 입력 분류 지시 버전 `tbm-reference-condition-v1` (`service.py`의 PROMPT), 교육 항목 선택 지시 버전 `tbm-official-discussion-v1` (`preview` 내부). 기존 평가표 프롬프트나 민석님 실험은 변경하지 않는다.
- 별도 MySQL DB `tbm_reference_mvp_1116`, 계정 `tbm_mvp`, 테이블 `tbm_mvp_intakes`, `tbm_mvp_previews`, `tbm_mvp_documents`, `tbm_mvp_revisions`. 운영 DB 자료는 사용·변경하지 않는다.
- 원본 PDF·추출문·모델 키·실제 시험 출력은 Git 밖 작업공간 `output/tbm-reference-mvp-1116/`에 보관한다. 비밀번호·모델 가중치·원본 PDF는 커밋하지 않는다.

## 팀원 테스트 순서

1. 기존 팀 Tailscale 계정으로 로그인하고 연결한다. 새 계정·새 기기 등록이 필요한 사람은 기존 팀 네트워크 참여부터 완료한다.
2. **https://desktop-dvrjegp.tailf0cb1c.ts.net:8443/** 를 연다. 주소의 `:8443`을 포함한다. 포트를 생략한 기존 서비스 주소와 다르다.
3. 작업을 입력하고 **AI와 작업조건 확인**을 누른다. 모르는 장비·작업방법·주변 환경을 AI가 하나씩 묻는다. 답변 후 정리된 작업조건 확인·날짜 입력 → 공식 자료 검색 → 원문 선택 → 초안 준비를 진행한다.
4. 원문과 현장 적용성을 검토·수정하고 검토 확인 → 저장 → PPTX 다운로드한다. 저장본 다시 열기와 수정 후 새 버전 저장도 가능하다.
5. 지게차·컨베이어·크레인으로 시험한다. 선반·롤테이너·수작업은 직접 대책자료 대신 일반 TBM 기본 진행안으로 출력할 수 있다. 작업별 대책이 검증된 결과와 구분해서 검토한다.

승인된 두 팀원과 운영자만 접근하도록 설정했다. Tailscale Serve의 신원 헤더를 localhost 프록시에서 확인하며, 토큰과 동일 출처 검증도 유지한다. 두 팀원 PC는 배포 시험 시 오프라인이어서 **팀원 본인 PC에서의 실제 확인은 아직 별도**다. 운영자 계정으로 실제 공유 HTTPS의 Chrome 검색·저장·다운로드 3개 시나리오를 통과했다.

이 PC와 TBM/API·MySQL·모델 프로세스가 켜져 있어야 한다. PC를 끄면 주소도 동작하지 않는다. 집 PC 이전이나 자동 재부팅 복구까지 완료한 상태는 아니다.

## 폴더 구성

```text
tbm/
  frontend/                   # 기존 프론트와 분리한 HTML/CSS/JS
  backend/tbm_reference_mvp/   # API, 모델 연결, 공식 자료 수집, 파일 검증
  tests/                      # 별도 회귀 시험
  run.py                      # TBM 서버 실행
  module.py                   # TBM 유틸리티 실행
  start.ps1                   # TBM만 백그라운드 실행, 다른 프로세스 종료 안 함
  requirements.txt
  PLAN_20261116.md
  HANDOFF_20261116.md
```

`backend/app/tbm_export.py` 및 관련 스키마는 기존 파일을 수정하지 않고 가져와 사용한다. 원본 PDF·모델·DB 비밀번호·키 파일은 이 폴더나 Git에 넣지 않는다.

## 실행·재현

저장소 루트에서 명령을 실행한다. 아래 경로는 현재 작업공간의 런타임 예시이며 다른 PC에서는 Python·비공개 설정·모델·자료 경로를 실제 위치로 바꾼다.

```powershell
# TBM 런타임 패키지
& ../local-runtime/backend-venv/Scripts/python.exe -m pip install -r tbm/requirements.txt
# 공식 자료 재수집·고정 해시·이용조건 검증
& ../local-runtime/backend-venv/Scripts/python.exe tbm/module.py tbm_reference_mvp.acquire ../output/tbm-reference-mvp-1116/repro-acquired
# 회귀 시험
& ../local-runtime/backend-venv/Scripts/python.exe -m unittest discover -s tbm/tests -v
# 실제 공유 HTTPS를 통한 Chrome 시험 / 기존 프론트 도구는 읽기만 함
node tbm/backend/tbm_reference_mvp/browser_test.cjs ../frontend-work ../output/tbm-reference-mvp-1116/team-https https://desktop-dvrjegp.tailf0cb1c.ts.net:8443/
& ../local-runtime/backend-venv/Scripts/python.exe tbm/module.py tbm_reference_mvp.verify_downloads ../output/tbm-reference-mvp-1116/team-https
```

MySQL 별도 DB·계정 준비는 이전 인계와 같다. `TBM_MVP_PRIVATE_CONFIG` 파일의 `mysql_password`로 별도 `tbm_mvp` 계정에 연결한다. root 계정이나 운영 DB로 실행하지 않는다.

모델은 별도 터미널에서 localhost 8052에 실행한다. 키 파일은 Git 밖에 난수로 준비하며 값을 문서·로그에 노출하지 않는다.

```powershell
& ../local-runtime/llama/llama-server.exe --model ../local-runtime/qwen2.5-1.5b-instruct-q4_k_m.gguf --host 127.0.0.1 --port 8052 --alias tbm-qwen --ctx-size 8192 --threads 4 --parallel 1 --jinja --api-key-file ../output/tbm-reference-mvp-1116/model-key.txt --cors-origins http://127.0.0.1:8051
```

서버 시작 시 `TBM_MVP_PRIVATE_CONFIG`, `TBM_MVP_CORPUS`, `TBM_MVP_MODEL_KEY_FILE`, `TBM_TEAM_HOST`, `TBM_TEAM_USERS`를 설정하고 `python tbm/run.py`로 실행한다. `TBM_TEAM_HOST`는 위 공유 주소의 호스트와 `:8443`, `TBM_TEAM_USERS`는 승인된 Tailscale 로그인 이메일의 쉼표 구분 목록이다. 운영 이메일 목록은 비공개 런타임 환경에 두고 저장소에 넣지 않는다. 같은 설정을 인자로 받는 `tbm/start.ps1`로 백그라운드 실행할 수도 있다.

추가 공유 명령은 `tailscale serve --bg --https=8443 http://127.0.0.1:8051`. **`serve reset`이나 기존 443 경로를 바꾸는 명령을 쓰지 않는다.** TBM 공유만 중지할 때는 `tailscale serve --https=8443 off`를 사용한다.

## API 계약

동일 출처 `/api/status`에서 받은 세션 토큰을 POST 요청의 `X-TBM-Token`에 넣는다. 지정 TBM 호스트에서는 승인된 Tailscale 신원을 요구하고 그 외 외부 호스트는 거절한다. CORS를 개방하지 않는다. 별도 로그인 화면은 없다.

| API | 역할 |
|---|---|
| GET `/api/status` | DB·모델·자료 수·세션 토큰 |
| POST `/api/intake` | `{message}`로 시작, `{turn_id, answer}`로 답변. asking/ready·질문·정리된 작업조건 반환 |
| POST `/api/conditions` | `{message}` → 원문 부분 문자열만 분류 |
| POST `/api/search` | `{work_text}` → 원문·출처·페이지·해시·이용조건 |
| POST `/api/preview` | `title, work_date, work_text, conditions_confirmed, reference_ids` → 원문 초안·preview_id |
| POST `/api/documents` | 위 필드 + `preview_id, reviewed, review_text, expected_version, request_id, document_id?` → 저장 스냅샷 |
| GET `/api/documents` | 저장 문서 목록 |
| GET `/api/documents/{id}?version=N` | 저장된 버전 조회, 생략 시 최신 |
| GET `/api/documents/{id}/export.pptx?version=N` | 명시한 저장 버전만 출력 |

새 문서는 `expected_version=0`, 수정은 조회한 버전을 보낸다. 버전 불일치는 409. 재시도는 같은 request_id와 동일 본문을 사용한다. 조건·제목·날짜·근거가 preview 이후 바뀌면 새 preview가 필요하다. 원문 스냅샷과 사용자 수정·최초 모델 선택 기록을 분리한다. 원본 인용·발행처·URL·페이지·해시·버전은 PPT 본문과 발표자 노트에 보존된다.

미입력 날짜·날씨·현재 안전조치·교육 실시·조치 이행 완료는 자동 확정하지 않는다. 최종 버튼은 준비자료 저장이며 회의 승인·교육 실시 확인이 아니다.


## 추가 질문·후보 추정의 처리 기준

- 원문만으로 부족한 사용 장비, 작업 대상·방법, 주변 환경을 순서대로 확인한다. 원문에 충분히 있는 내용은 다시 묻지 않는다.
- `intake.py`의 `tbm-condition-dialogue-v2`을 사용한다. 기존 서비스 모델·민석님 대책 실험은 변경하지 않는다.
- 모호한 장비 설명은 고정된 공식 장비 정의와 대조하여 LLM이 후보를 낸다. 확인 질문 후 사용자가 동의한 경우에만 표준 장비명을 검색에 반영한다. 거절하면 실제 답변을 사용하고 잘못 추정한 장비는 확정하지 않는다.
- 포크리프트/forklift, 컨베어/conveyor, crane 등의 표현도 지원한다. ‘지게차 없이’처럼 사용하지 않는다고 한 장비는 검색 장비에서 제외한다.
- AI 질문 표현이 반복되거나 형식 검증에 실패하면 검토된 기본 질문으로 이어가며 `question_origin=reviewed_question_fallback`을 화면·기록에 명시한다. 이를 자유 생성 성공으로 기록하지 않는다. 모델 연결 자체가 실패하면 오류와 재시도 경로를 표시한다.
- 완료된 `turn_id`를 `intake_id`로 preview·save에 보낸다. 작업조건을 임의로 바꾼 경우 대화 기록과 불일치하면 저장 전 다시 확인한다.
- 질문 원문·답변·후보 확인은 별도 DB와 PPTX 발표자 노트에 보존한다. 사용자가 모른다고 답한 사실을 완료된 안전조치로 바꾸지 않는다.

## 반복 시험

`tbm/tests/llm_100.py`는 **20개 업무 유형 × 5개 표현/환경 = 100개 입력 조합**을 실제 로컬 LLM에 연결하여 시험한다. 모의 모델을 쓰지 않는다. 각 시나리오는 추가 질문·후보 확인 → 보유 공식 자료 선택 → MySQL 저장·중복 재시도 → 실제 PPTX 파일·원문·질문·답변 대조까지 확인한다. 안전 전문가 검증이나 실제 교육 효과 검증은 아니다.

팀원 테스트와 분리하기 위해 100회 시험 전용 DB `tbm_reference_soak_1116_100`, localhost API 8053, 동일 가중치의 별도 CPU 모델 8054(alias tbm-qwen-soak)를 사용한다. 팀 공유 서버의 8051/8052는 유지한다. 출력·진행/실패 기록은 Git 밖 `output/tbm-reference-mvp-1116/llm-100-run1/`에 남긴다. 재시험은 `--ids 001,002`처럼 실패한 시나리오만 지정할 수 있다. 합계·실패·보완 결과는 인계서에 실제 기록 기준으로 갱신한다.

`/api/status`의 `intake_prompt_version`과 `runtime_code_sha256`은 시작 시 고정한 대화 버전·service.py+intake.py 해시다. 배포할 파일과 실제 응답 해시가 같은지 확인한다. 숨김 프로세스 실행기의 PID가 아니라 실제 8051 포트를 소유한 Python 프로세스를 확인한다.


## 2026-11-16 최종 검증 결과

최종 대화형 v2에서 **100개 입력 조합 100건 통과**. 초기 3건을 보완하고 처음 통과했던 입력도 v2에서 전부 재검증했다. 실제 LLM·MySQL·PPTX 시험이며, 장비별 근거 60건과 일반 기본 진행안 40건으로 구분한다. 질문 기록 275개 중 LLM 작성 242개, 검토된 질문 대체 23개, 후보 확인 10개다.

[100건 결과·각 PPTX 해시](tests/results/llm_100_20261116.json) / [최종 인계](HANDOFF_20261116.md) / [재현 방법](tests/README.md).

회귀 시험 15건과 실제 팀 HTTPS Chrome 5개 시나리오도 통과했다. 100회 시험은 팀 자료·모델과 분리한 전용 환경에서 진행했으며 전문가 안전성 검증과 구분한다. 시험용 프로세스는 완료 후 종료하고 팀원용 서버는 유지한다.
