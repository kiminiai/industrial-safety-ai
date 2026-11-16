# TBM 시험 재현

저장소 루트 기준. 기존 프론트·분석 파일을 수정하지 않는다. 시험 산출물·개인 설정·원본 PDF·모델 키는 Git 밖에 둔다.

## 빠른 회귀 시험

```powershell
& ../local-runtime/backend-venv/Scripts/python.exe -m unittest discover -s tbm/tests -v
```

단위·API 회귀에는 명시적인 모의 모델/SQLite를 사용한다. 아래 실제 모델·MySQL 시험 건수와 섞어 보고하지 않는다.

## 실제 팀 공유 화면

```powershell
node tbm/tests/browser_intake.cjs ../frontend-work ../output/tbm-reference-mvp-1116/intake-v2-team
node tbm/tests/browser_work_variants.cjs ../frontend-work ../output/tbm-reference-mvp-1116/work-variants-team
node tbm/tests/browser_feedback.cjs ../frontend-work ../output/tbm-reference-mvp-1116/feedback-v2-team
& ../local-runtime/backend-venv/Scripts/python.exe tbm/module.py tbm_reference_mvp.verify_downloads ../output/tbm-reference-mvp-1116/intake-v2-team
```

Playwright 설치물은 기존 프론트에서 읽기만 한다. 실제 승인된 운영자 계정의 Tailscale HTTPS 주소에서 브라우저 입력·다운로드 이벤트·저장 파일을 확인한다. 팀원 본인 PC 시험 완료와는 구분한다.

## 실제 LLM 100개 입력 조합

이 시험은 20개 업무 유형에 표현·환경 5가지를 조합한 100개 시나리오다. 각 건은 실제 LLM 질문/자료 항목 선택, 실제 MySQL 저장·중복 재시도, 실제 PPTX 파일·원문·대화 기록 대조를 수행한다. 장비명 추정은 사용자 확인 전에 적용하지 않고, 잘못된 후보는 실제 예상 장비로 정정하는 답변을 사용한다. 파일을 만들었다는 이유만으로 예상 장비와 다른 근거를 통과시키지 않는다.

팀 테스트와 분리된 DB `tbm_reference_soak_1116_100`에 기존 TBM 전용 계정의 SELECT/INSERT/UPDATE/CREATE만 부여한다. 운영 DB를 초기화하지 않는다.

독립 실행창에서 같은 로컬 가중치를 CPU 2스레드로 실행한다. 실제 키 값은 로그나 명령에 쓰지 않고 비공개 파일 경로만 사용한다.

```powershell
& ../local-runtime/llama/llama-server.exe --model ../local-runtime/qwen2.5-1.5b-instruct-q4_k_m.gguf --host 127.0.0.1 --port 8054 --alias tbm-qwen-soak --ctx-size 8192 --threads 2 --parallel 1 --jinja --api-key-file ../output/tbm-reference-mvp-1116/model-key.txt --cors-origins http://127.0.0.1:8053
```

API는 별도 실행창에서 `TBM_MVP_DB_NAME=tbm_reference_soak_1116_100`, `TBM_MVP_PORT=8053`, `TBM_MVP_MODEL_ALIAS=tbm-qwen-soak`, `TBM_MVP_MODEL_ENDPOINT=http://127.0.0.1:8054/v1/chat/completions`와 기존 비공개 설정·코퍼스·키 파일 환경변수를 설정하고 `python tbm/run.py`로 실행한다. 팀 공유 설정은 지정하지 않는다. 모델·API·시험 실행창을 분리하여 시험만 중지해도 모델이 같이 종료되지 않게 한다.

```powershell
& ../local-runtime/backend-venv/Scripts/python.exe tbm/tests/llm_100.py ../output/tbm-reference-mvp-1116/llm-100-run
# 실패한 입력만 재검증할 때
& ../local-runtime/backend-venv/Scripts/python.exe tbm/tests/llm_100.py ../output/tbm-reference-mvp-1116/llm-100-retest --ids 013,014,015
```

실제 모델 사전 요청이 성공해야 시작한다. 결과는 건마다 `report.json`에 저장한다. 실패를 숨기거나 이전 성공으로 덮지 않는다. 보고서는 최신 시도를 우선하며, 미완료·최신 실패가 있으면 완료로 출력하지 않는다.

```powershell
& ../local-runtime/backend-venv/Scripts/python.exe tbm/tests/summarize_100.py tbm/tests/results/llm_100_20261116.json ../output/tbm-reference-mvp-1116/llm-100-run ../output/tbm-reference-mvp-1116/llm-100-retest
```

이 결과는 기능·입력 조합·근거 보존 검증이다. 전문가 안전성 검증, 실제 사용자 효과, 검색 모델의 정답률을 뜻하지 않는다. 일반 진행안은 작업별 위험·대책을 확보한 결과와 구분한다.
