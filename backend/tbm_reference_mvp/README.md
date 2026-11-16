# TBM 공식자료 검색·검토 MVP

별도 브랜치 `feature/tbm-reference-mvp-1116`, 시작점 `3996fde`. 기존 프론트·분석·운영 애플리케이션 파일을 수정하지 않는다. 새 UI와 API는 이 폴더에만 있으며 기존 PPTX 렌더러를 읽기 전용으로 재사용한다.

## 제공하는 흐름

작업 설명 → 실제 로컬 LLM 분류 → 사용자가 조건·날짜 확인 → 공식 자료 검색·원문 선택 → LLM이 관련 점검 항목 선택 → **공식 문장을 그대로 가져온 초안** → 사용자 검토·수정 → MySQL 버전 저장 → 저장본 PPTX 다운로드.

LLM이 새 안전대책을 자유롭게 쓰는 기능은 이번 릴리스에 포함하지 않는다. 초기 재서술 시험에서 원문의 시점을 바꾸거나 장문을 반복하는 문제가 발견되어, 모델은 항목 ID만 선택하고 서버가 확인한 원문을 그대로 연결한다. 사용자 수정 내용과 원문·모델 선택 기록은 각각 보존한다. 질문 선택의 현장 적합성·안전성은 전문가 검토가 필요하다.

## 실제 자료와 한계

- 고용노동부/대한민국 정책브리핑 공식 문서 3건, 발췌 5건. `sources.json`에 다운로드 ID·발행일·승인된 PDF SHA256을 고정했다.
- [2026-08-30 제조업 기계·기구 점검자료](https://www.korea.kr/briefing/pressReleaseView.do?newsId=156775997): 지게차 4쪽, 크레인 6쪽, 컨베이어 8쪽의 번호형 점검 항목을 초안 근거로 사용한다. 제조업 자료를 물류센터 전체 문제로 일반화하지 않는다.
- [2026-08-04 지게차 추락 사례](https://www.korea.kr/briefing/pressReleaseView.do?newsId=156773268): 사고사례 참고용. 단독으로 대책 초안을 만들지 않는다.
- [2024-04-29 TBM 안내](https://www.korea.kr/briefing/pressReleaseView.do?newsId=156627842): 일반 진행 참고용. 과거 보도자료를 현재 법령 자문으로 제공하지 않는다.
- 각 원문 페이지의 **텍스트에 한한 공공누리 제1유형** 고지를 확인했다. 사진·이미지는 사용하지 않는다. 이용조건이 확인되지 않은 시트의 물류창고 매뉴얼·기존 TBM 가이드 PDF는 본문 적재에서 제외했다.
- 원본 점검표의 크레인·컨베이어 페이지 하단에 지게차 문구가 반복되어, 해당 하단 문구는 생성 근거에서 제외했다. 원본 PDF와 전체 페이지 텍스트는 별도로 보존한다.
- 검색은 검수한 소수 자료의 장비 태그 매칭이며 E5나 인터넷 전체 검색이 아니다. 정비·이물질 제거/보행 동선/인양 조건은 공식 항목 안에서 관련어로 후보를 좁힌다. 검색 결과는 안전 적합성 점수가 아니다.
- 선반·손수레·롤테이너용 직접 근거는 현재 없다. 관련 없는 장비 점검표로 대체 생성하지 않는다.

## 실행 환경

- API/UI: `http://127.0.0.1:8051/` (이 PC 전용). 기존 8000/8001/8040 서비스와 Tailscale 설정은 변경하지 않았다.
- 모델: 이미 로컬에 보유한 `qwen2.5-1.5b-instruct-q4_k_m.gguf`, 별도 llama.cpp `8052`, alias `tbm-qwen`, temperature `0`, max_tokens `600`, context `8192`, CPU 4 threads.
- 실제 가중치 SHA256: `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`; 크기 1,117,320,736 bytes. llama.cpp build `b12282-aa75ff323`.
- 입력 분류 지시 버전 `tbm-reference-condition-v1` (`service.py`의 PROMPT), 교육 항목 선택 지시 버전 `tbm-official-discussion-v1` (`preview` 내부). 기존 평가표 프롬프트나 민석님 실험은 변경하지 않는다.
- 별도 MySQL DB `tbm_reference_mvp_1116`, 계정 `tbm_mvp`, 테이블 `tbm_mvp_previews`, `tbm_mvp_documents`, `tbm_mvp_revisions`. 운영 DB 자료는 사용·변경하지 않는다.
- 원본 PDF·추출문·모델 키·실제 시험 출력은 Git 밖 작업공간 `output/tbm-reference-mvp-1116/`에 보관한다. 비밀번호·모델 가중치·원본 PDF는 커밋하지 않는다.

## 재현 순서

아래 명령은 `TBM/backend`에서 실행한다. 기존 `backend/requirements.txt` 설치 환경에 이 폴더의 `requirements.txt`를 추가한다. 브라우저 시험은 기존 프론트의 Playwright 설치물을 읽기만 한다.

1. 공식 자료를 내려받고 검증한다.

```powershell
& ../../local-runtime/backend-venv/Scripts/python.exe -m tbm_reference_mvp.acquire ../../output/tbm-reference-mvp-1116/repro-acquired
```

2. MySQL 관리자가 별도 DB와 계정을 준비한다. 계정 비밀번호는 별도 비공개 설정의 `mysql_password`와 일치시킨다. 계정에는 이 DB의 SELECT, INSERT, UPDATE, CREATE만 부여한다. 기존 계정 권한·비밀번호나 운영 테이블을 바꾸지 않는다. `run_local.py`는 이미 준비된 계정으로 연결하며 root 권한으로 실행하지 않는다.

3. 모델 키 파일을 Git 밖에 만들고, 별도 터미널에서 모델을 실행한다. `model-key.txt`는 임의로 생성한 긴 난수이며 예시 문자열을 그대로 쓰지 않는다.

```powershell
& ../../local-runtime/llama/llama-server.exe --model ../../local-runtime/qwen2.5-1.5b-instruct-q4_k_m.gguf --host 127.0.0.1 --port 8052 --alias tbm-qwen --ctx-size 8192 --threads 4 --parallel 1 --jinja --api-key-file ../../output/tbm-reference-mvp-1116/model-key.txt --cors-origins http://127.0.0.1:8051
```

4. API/UI를 별도 터미널에서 실행한다.

```powershell
$env:TBM_MVP_PRIVATE_CONFIG=(Resolve-Path ../../local-runtime/private-config.json).Path
$env:TBM_MVP_CORPUS=(Resolve-Path ../../output/tbm-reference-mvp-1116/repro-acquired/corpus.json).Path
$env:TBM_MVP_MODEL_KEY_FILE=(Resolve-Path ../../output/tbm-reference-mvp-1116/model-key.txt).Path
& ../../local-runtime/backend-venv/Scripts/python.exe -m tbm_reference_mvp.run_local
```

5. 시험한다.

```powershell
& ../../local-runtime/backend-venv/Scripts/python.exe -m unittest discover -s tests/tbm_reference_mvp -v
node tbm_reference_mvp/browser_test.cjs ../../frontend-work ../../output/tbm-reference-mvp-1116/browser-release
& ../../local-runtime/backend-venv/Scripts/python.exe -m tbm_reference_mvp.verify_downloads ../../output/tbm-reference-mvp-1116/browser-release
```

이 로컬 시제품은 팀 공유 서버에 배포한 상태가 아니다. Tailscale 주소에서 새 화면이 보인다고 안내하면 안 된다. 기존 운영 화면 대체와 팀 접근권한·서버 자동 시작은 별도 작업이다.

## API 계약

동일 출처 `/api/status`에서 받은 세션 토큰을 POST 요청의 `X-TBM-Token`에 넣는다. 외부 호스트는 거절하며 CORS를 개방하지 않는다. 별도 로그인 화면은 없다.

| API | 역할 |
|---|---|
| GET `/api/status` | DB·모델·자료 수·세션 토큰 |
| POST `/api/conditions` | `{message}` → 원문 부분 문자열만 분류 |
| POST `/api/search` | `{work_text}` → 원문·출처·페이지·해시·이용조건 |
| POST `/api/preview` | `title, work_date, work_text, conditions_confirmed, reference_ids` → 원문 초안·preview_id |
| POST `/api/documents` | 위 필드 + `preview_id, reviewed, review_text, expected_version, request_id, document_id?` → 저장 스냅샷 |
| GET `/api/documents` | 저장 문서 목록 |
| GET `/api/documents/{id}?version=N` | 저장된 버전 조회, 생략 시 최신 |
| GET `/api/documents/{id}/export.pptx?version=N` | 명시한 저장 버전만 출력 |

새 문서는 `expected_version=0`, 수정은 조회한 버전을 보낸다. 버전 불일치는 409. 재시도는 같은 request_id와 동일 본문을 사용한다. 조건·제목·날짜·근거가 preview 이후 바뀌면 새 preview가 필요하다. 원문 스냅샷과 사용자 수정·최초 모델 선택 기록을 분리한다. 원본 인용·발행처·URL·페이지·해시·버전은 PPT 본문과 발표자 노트에 보존된다.

미입력 날짜·날씨·현재 안전조치·교육 실시·조치 이행 완료는 자동 확정하지 않는다. 최종 버튼은 준비자료 저장이며 회의 승인·교육 실시 확인이 아니다.
