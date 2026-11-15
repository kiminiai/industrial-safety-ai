# 원본 Excel로 검색 자료 준비 · 2026-11-15

원본 Excel이 있으면 분석팀의 기존 전처리로 `risk_documents.jsonl`을 다시 만들 수 있다. **원본과 JSONL을 반드시 함께 받아야 하는 것은 아니다.** [분석 인계 이슈 #3](https://github.com/kiminiai/industrail-safety-ai/issues/3)의 절차에 맞춰 백엔드에서 준비·검증 명령을 제공한다. 분석 소스나 검색 순위·모델 선택은 변경하지 않는다.

현재 PC에서는 기업 원본을 확보하지 못했다. 이 도구의 합성 자료 검증과 실제 기업 자료의 E5 연결·검색 품질 검증을 구분한다. 준비 성공은 운영 DB 적재나 검색 활성화가 아니다.

## 준비 명령

승인된 백엔드 브랜치의 `backend` 폴더에서 실행한다. 기본 백엔드 설치 후 아래 선택 의존성을 설치한다.

```powershell
..\.venv\Scripts\python.exe -m pip install -r requirements-source.txt
git fetch origin refs/heads/feature/data-analysis:refs/remotes/origin/feature/data-analysis
..\.venv\Scripts\python.exe -m scripts.prepare_search_source --source '<원본 Excel 절대 경로>' --analysis-repo '..' --output-dir '<Git 밖의 로컬 보관 폴더>'
```

위 fetch는 분석 작업 폴더를 바꾸지 않고 백엔드 저장소에 원격 객체·추적 참조를 받는다. 도구 자체는 네트워크 요청이나 Git 변경을 하지 않는다. `--analysis-repo`는 아래 고정 객체를 보유한 Git 저장소이며, 현재 백엔드 저장소를 사용할 수 있다.

- 분석 커밋: `ce3a14b99a5c6aa85190bb3fb8f16226e20ed4e2`
- 읽는 파일: `src/preprocessing/build_documents.py`
- 검토한 Git blob: `72d88aaa0f980cf67ecf2e824435fc060088195f`

작업 폴더의 파일 대신 고정 Git 객체 바이트를 읽고 해시를 대조한 후 그 전처리를 그대로 호출한다. 향후 분석 인계가 바뀌면 새 코드를 검토하고 고정값과 호환 검사를 함께 갱신해야 한다.

## 입력과 결과

현재 지원하는 입력은 기존 백엔드의 **한 시트·8개 원래 열 이름** 규격이다. 관리번호, 작업 단계, 유해·위험요인, 사고 유형은 필수이며 나머지 빈 값은 원래대로 보존한다. 수식·숫자·날짜·불리언 셀, 중복 관리번호, 추가 데이터 열 등 지원하지 않는 구조를 추측해 고치지 않는다. 빈 중간 행처럼 분석 코드의 행 번호와 원본 행 번호가 달라지는 자료도 출처 대조에서 거절한다.

원본은 한 번 읽어 보관한 동일 바이트로 두 읽기 경로를 실행한다. 원본 보존용 bundle은 공백·빈 값·행 번호를 유지하고, 검색 JSONL은 기존 분석 코드의 문자열 정리·동일 내용 통합 규칙을 따른다. 모든 원본 행의 관리번호·내용·검색 본문·중복 그룹·누락을 대조한 후에만 새 `prepared-<무작위 값>` 폴더를 만든다. 기존 파일을 덮어쓰지 않는다.

| 파일 | 용도 |
|---|---|
| `original.xlsx` | 받은 원본과 바이트가 같은 보관 사본 |
| `source-bundle.json` | 기존 백엔드 적재기에 전달할 원래 값·행 번호·원본 SHA |
| `risk_documents.jsonl` | 검토한 분석 코드가 생성한 검색 자료 |
| `manifest.json` | 파일 해시·분석 버전·실행 의존성 버전·행/문서 수 |

출력은 Git 밖의 로컬 폴더에만 쓴다. Git 밖이라는 경로 검사만으로 운영체제 접근 권한이나 클라우드 동기화 제한이 설정되는 것은 아니므로 팀에서 허용한 보관 폴더를 지정한다. 도구는 DB, 모델 추론, 운영 설정, 프론트 및 분석 작업 폴더를 변경하지 않는다.

## 이후 연결

1. 현재 운영 DB를 백업하고, 준비 파일을 별도 시험 DB에 `app.ingest`로 적재한다. 반환되는 `source_sha256`과 JSONL을 같은 자료로 연결한다.
2. 고정 E5 모델과 기존 분석 검색 모듈로 원본 행·검색 근거 연결을 검사한다. `BM25_DATA_PATH`·`BM25_SOURCE_SHA256`은 기존 설정 키 이름이며, E5에서도 사용한다. 이름 때문에 BM25로 모델을 되돌리지 않는다.
3. 실제 자료 검색→근거 선택→평가표 저장·재조회→TBM 변경→저장 버전과 PPTX 대조를 수행한다. 운영 전환은 기존 기록 보존 검사를 통과한 뒤 진행한다.
4. 원본을 재구성하는 대신 정상 서버의 DB·검색 묶음을 받을 수 있으면 [이관/복원 절차](SERVER_TRANSFER.md)를 사용한다. 원본 Excel이나 정상 이관 묶음을 받으면 이전 PC 자체는 필수가 아니다.

기존 전처리는 데이터를 검색 문서로 바꾸는 작업이며 모델 학습이나 관련성·안전성 검증이 아니다. `database_imported`, `search_connected`, `relevance_or_safety_validated`는 준비 명령 결과에서 모두 `false`다.

## 자동 검사 실행

```powershell
$env:BACKEND_PREPROCESS_TEST_REPO = (Resolve-Path '..').Path
..\.venv\Scripts\python.exe -m pytest tests/test_prepare_search_source.py tests/test_ingestion.py -q
```

전처리 통합 검사는 위 선택 의존성과 검토한 Git 객체가 필요하다. 환경 변수를 지정하지 않으면 해당 통합 검사는 생략된다. 테스트 데이터는 모두 합성이며 기업 데이터 수치로 사용하지 않는다.

## 이번 실행 결과

2026-11-15 현재 코드로 전체 백엔드 검사 1,150개가 통과했고 Windows 심볼릭 링크 권한이 필요한 기존 2개는 생략됐다. 이후 출력 bundle 크기 제한을 추가하고 준비·저장 관련 28개 검사를 다시 통과했다. 기존 Starlette/AnyIO 사용 중단 예정 경고 1건이 있다.

별도 실제 MySQL `risk_stage_prep_1115_36edf18f`에서 **합성 Excel 21행→중복 통합 검색 문서 20건→실제 E5 검색→선택 근거 ID를 포함한 평가표 저장/재조회→실제 로컬 7B 모델의 TBM 생성/제목 변경→v2/v3 PPTX 각 2장**을 확인했다. 원본과 검색 문서의 전체 행 대조, 중복 적재 방지, 미리보기 무저장, 명시 저장 재전송, 이전 버전 보존, 오래된 버전 변경 거절, PPTX 본문·노트·출처와 저장본 일치를 검사했다.

이 시험에서 운영 업무 DB와 기존 합성 시험 DB는 모든 행이 동일했다. 팀 HTTPS 설정·실행 프로세스·운영 검색은 변경하지 않았다. 프론트·분석 작업 폴더도 수정하지 않았다. 새 도구를 운영에 적용한 결과나 기업 원본으로 검증한 결과는 아니다.

민감 설정을 제외한 결과는 작업 공간 `output/source-preparation-1115/stage-verification.json`에, 합성 준비물·PPTX·상세 기록은 서버 로컬 `source-preparation-checks/stage-9c982bcebf67`에 남겼다. 원본 기업 자료, 검색 관련성 판정, 전문가의 안전성 검증은 여전히 미완료다.
