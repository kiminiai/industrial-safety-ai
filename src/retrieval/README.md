# BM25 위험성평가 사례 검색 모듈 — 실행 및 백엔드 연동 가이드

> 현재 구현 상태: BM25-A/B 검색 가능. 검색 관련성 라벨링 및 품질 비교는 진행 예정입니다.
>
> **기업 원본 및 가공 데이터는 GitHub에 포함하지 않습니다.** 접근 권한이 있는 팀원만 승인된 방법으로 동일한 원본 Excel을 준비하여 아래의 전처리 명령어를 실행하세요.

## 1. 파일 구조 및 역할

프로젝트 루트(`industrail-safety-ai/`) 기준입니다.

```text
industrail-safety-ai/
├── data/
│   ├── raw/
│   │   └── risk_assessment.xlsx        # 각자 로컬에 배치 (Git 추적 제외)
│   └── processed/
│       └── risk_documents.jsonl       # 전처리 실행 시 생성 (Git 추적 제외)
├── src/
│   ├── preprocessing/
│   │   └── build_documents.py         # Excel → JSONL 생성
│   └── retrieval/
│       ├── bm25_search.py             # 검색 함수 및 CLI
│       └── README.md                  # 이 문서
└── .gitignore
```

- `build_documents.py`: 필수 8개 컬럼을 검증하고, 관리번호를 제외한 7개 필드가 동일한 행만 통합합니다. 원본 관리번호는 `source_ids`로 보존합니다.
- `bm25_search.py`: JSONL을 읽어 BM25 인덱스를 생성한 뒤 사용자 문장을 검색합니다.
- `data/raw/`, `data/processed/`, `data/evaluation/`은 `.gitignore` 대상입니다. 파일이 GitHub에 없다는 것은 오류가 아닙니다.

## 2. Windows PowerShell 환경 준비

**프로젝트 루트**에서 실행합니다.

```powershell
cd C:\projects\industrail-safety-ai

# 가상환경이 없는 경우에만 생성
py -m venv .venv

# 현재 가상환경의 Python을 직접 사용 (활성화 불필요)
.\.venv\Scripts\python.exe -m pip install pandas openpyxl rank-bm25
```

`py` 명령을 사용할 수 없다면 설치된 Python의 `python -m venv .venv`로 대체할 수 있습니다. FastAPI 등 백엔드 자체 의존성은 별도로 설치해야 합니다.

## 3. 원본 Excel 배치 및 검색 문서 생성

1. 기업 데이터 접근·이용 권한이 있는 팀원은 **이미 전달받은 원본 Excel**을 로컬의 `data/raw/risk_assessment.xlsx`에 배치합니다. 파일명이 다르면 `--input` 경로를 변경합니다.
2. 프로젝트 루트에서 다음 명령을 실행합니다.

```powershell
.\.venv\Scripts\python.exe src/preprocessing/build_documents.py --input data/raw/risk_assessment.xlsx
```

출력 파일의 기본 경로는 `data/processed/risk_documents.jsonl`입니다. 다른 위치에 생성하려면 `--output`을 사용합니다.

```powershell
.\.venv\Scripts\python.exe src/preprocessing/build_documents.py --input data/raw/risk_assessment.xlsx --output data/processed/risk_documents.jsonl
```

현재 분석에 사용한 원본 파일 버전에서는 2,608개 원본 기록이 2,501개 검색 문서로 변환되고, 동일 내용 107건이 통합되었습니다. 원본 파일 버전이 다르면 결과 개수가 달라질 수 있습니다.

원본 파일에는 다음 8개 컬럼이 있어야 합니다: `관리번호`, `작업 단계`, `유해·위험요인`, `사고 유형`, `현재 안전조치`, `추가 위험감소 대책`, `위험등급`, `위험성 산정내역`.

**주의:** 전처리 코드는 지정한 JSONL 출력 파일을 새로 작성합니다. 기존 JSONL을 보관해야 하면 별도 백업 또는 `--output` 경로를 사용하세요.

## 4. 자연어 검색 실행 (CLI)

### BM25-A: 작업 단계 기반 검색

```powershell
.\.venv\Scripts\python.exe src/retrieval/bm25_search.py --mode A --query "물류 창고에서 수동 운반 대차로 물품 운반" --top-k 5
```

### BM25-B: 작업 단계 + 유해·위험요인 기반 검색

```powershell
.\.venv\Scripts\python.exe src/retrieval/bm25_search.py --mode B --query "물류 창고에서 수동 운반 대차로 물품 운반" --top-k 5
```

- `--data`: 검색용 JSONL 경로 (생략 시 `data/processed/risk_documents.jsonl`)
- `--mode`: `A` 또는 `B` (생략 시 `A`)
- `--query`: 자연어 검색어 (**필수**)
- `--top-k`: 최대 검색 문서 수 (생략 시 5, 1 이상)

CLI 결과는 검색 문서 수, 검색 방식, 검색 결과 수와 함께 각 결과의 점수·문서 ID·작업 단계·위험요인·사고 유형·현재 안전조치·원본 관리번호를 출력합니다. 특정 질의의 실제 검색 순위와 결과는 검색 방식 및 데이터에 따라 달라집니다.

**주의:** `top_k=5`는 최대 5개의 **문서**를 의미하며, 고유 위험요인 5종을 보장하지 않습니다. 양수 BM25 점수가 없는 문서는 반환하지 않으므로 5개 미만 또는 빈 리스트가 나올 수 있습니다.

## 5. Python 코드에서 직접 검색 함수 호출

FastAPI 백엔드와 같은 Python 프로세스에서 아래 모듈을 가져올 수 있습니다. 예제는 **프로젝트 루트를 현재 작업 디렉터리로 실행하는 경우**를 전제로 합니다.

```python
from pathlib import Path
from src.retrieval.bm25_search import BM25Retriever, load_documents

DATA_PATH = Path("data/processed/risk_documents.jsonl")

# 서버 시작 시 한 번 로드하고 인덱스를 생성해 재사용하는 것을 권장
_documents = load_documents(DATA_PATH)
_retriever = BM25Retriever(_documents, mode="B")


def search_risk_cases(query: str, top_k: int = 5) -> list[dict]:
    return _retriever.search(query=query, top_k=top_k)


results = search_risk_cases(
    "물류 창고에서 수동 운반 대차로 물품을 옮깁니다",
    top_k=5,
)

for item in results:
    print(item["document_id"], item["metadata"]["risk_factor"])
```

검색 함수의 반환값은 **Python `list[dict]`**이며, 각 원소는 아래 구조입니다. 아래는 *필드 구조 설명용 예시*로 실제 조회 결과가 아닙니다.

```json
[
  {
    "document_id": "DOC-00001",
    "score": 1.2345,
    "metadata": {
      "work_step": "(검색된 작업 단계)",
      "risk_factor": "(검색된 유해·위험요인)",
      "accident_type": "(사고 유형)",
      "current_measure": "(현재 안전조치)",
      "additional_measure": null,
      "risk_level": "(기존 위험등급)",
      "risk_assessment_detail": "(기존 산정내역)",
      "source_type": "company_risk_assessment"
    },
    "source_ids": ["(원본 관리번호)"]
  }
]
```

`metadata` 일부 값은 `null`일 수 있습니다. 원본 추적은 `source_ids`를 사용합니다. 반환 결과에 `source_records`나 `source_count`는 포함되지 않지만, 원본 JSONL 문서에는 존재합니다.

### 백엔드 연동 방식 제안

현 단계에서는 **별도 검색 API를 운영하지 않고 FastAPI에서 Python 모듈을 직접 import하는 방식**을 제안합니다.

1. FastAPI 서버 시작 시 `load_documents()` 실행
2. `BM25Retriever(documents, mode="B")` 인스턴스 한 번 생성
3. 클라이언트에서 받은 자연어를 `search(query, top_k)`에 전달
4. 반환된 위험요인·안전조치·출처 정보를 후속 추천/LLM 단계에 전달

구체적인 엔드포인트(`/search` 등), 요청·응답 스키마, 모델 모드(A/B)는 백엔드 담당자와 협의해 확정합니다. 이 문서의 Python 함수 호출 예시는 현재 코드와 대응하지만, API 엔드포인트가 구현된 것은 아닙니다.

## 6. 현재 한계 및 주의사항

- 현재 토큰화는 한글·영문·숫자의 연속 문자열을 추출하는 단순 규칙입니다. `수레`와 `운반 대차`의 동의어 관계를 자동 판별하지 않습니다.
- 검색 품질은 아직 검증 중이며, BM25-A/B 중 최종 방식은 확정되지 않았습니다.
- BM25 점수는 **문서의 안전성이나 위험도의 점수**가 아닙니다. 모드 A/B의 점수 크기를 직접 비교해 우열을 판단해서도 안 됩니다.
- 기존 기업 위험성평가 기록은 참고 사례일 뿐, 위험요인·안전조치의 정확성이나 현장 적합성을 보증하지 않습니다. 최종 위험성평가표는 담당자의 검토가 필요합니다.
- 검색 결과에는 유사·중복 위험요인이 포함될 수 있어 향후 후보 정리 로직이 필요합니다.
- 사내/기업 데이터의 외부 API, 클라우드, GitHub 또는 로그 전송은 별도 허용 여부를 확인해야 합니다. 가공 JSONL도 기업 데이터입니다.
- `src/evaluation/prepare_judgments.py`는 실행 시 `data/evaluation/judgments.csv`를 **덮어씁니다**. 사람이 입력한 라벨이 있으면 재실행 전에 백업하세요.

## 7. 백엔드 담당자 확인 사항

- [ ] 기업 원본 Excel에 접근할 수 있고 사용 허용 범위를 확인했는가?
- [ ] 원본 Excel을 `data/raw/risk_assessment.xlsx`에 배치했는가?
- [ ] 의존성 설치 및 JSONL 생성 명령어가 정상 완료됐는가?
- [ ] BM25-A/B CLI 자연어 검색이 정상 반환되는가?
- [ ] FastAPI에서 Python 모듈 직접 호출 방식으로 진행할지 합의했는가?
- [ ] 검색 결과의 전달 필드 및 위험요인 중복 처리 방식에 합의했는가?

> 코드 위치: `src/preprocessing/build_documents.py`, `src/retrieval/bm25_search.py`
