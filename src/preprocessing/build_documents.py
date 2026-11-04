
"""
기업 위험성평가 데이터를 검색용 JSONL로 변환합니다.

원본 Excel은 수정하지 않으며,
관리번호를 제외한 7개 컬럼이 동일한 기록만 통합합니다.
"""

import argparse
import json
from collections import OrderedDict
from pathlib import Path

import pandas as pd


# 프로젝트 루트
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# 필수 컬럼
REQUIRED_COLUMNS = [
    "관리번호",
    "작업 단계",
    "유해·위험요인",
    "사고 유형",
    "현재 안전조치",
    "추가 위험감소 대책",
    "위험등급",
    "위험성 산정내역",
]

# 관리번호를 제외한 실제 내용 비교 컬럼
CONTENT_COLUMNS = [
    col for col in REQUIRED_COLUMNS
    if col != "관리번호"
]


def normalize_value(value):
    """결측값과 앞뒤 공백을 정리합니다."""
    if value is None or pd.isna(value):
        return None

    value = str(value).strip()
    return value if value else None


def load_data(input_path):
    """Excel 로딩 및 컬럼 검증"""
    df = pd.read_excel(
        input_path,
        dtype=str,
        keep_default_na=False,
    )

    df.columns = df.columns.str.strip()

    if df.columns.duplicated().any():
        raise ValueError("중복된 컬럼명이 있습니다.")

    missing = set(REQUIRED_COLUMNS) - set(df.columns)

    if missing:
        raise ValueError(f"필수 컬럼 누락: {sorted(missing)}")

    # 분석용 복사본만 정규화
    df = df[REQUIRED_COLUMNS].copy()

    for col in REQUIRED_COLUMNS:
        df[col] = df[col].map(normalize_value)

    if df[["작업 단계", "유해·위험요인"]].isna().any().any():
        raise ValueError(
            "작업 단계 또는 유해·위험요인이 비어 있습니다. "
            "해당 행을 확인한 후 처리 기준을 결정하세요."
        )

    return df


def build_documents(df):
    """동일 내용 기록을 통합하여 검색 문서를 생성합니다."""

    # 삽입 순서를 유지하는 그룹
    groups = OrderedDict()

    for row_number, values in enumerate(
        df[REQUIRED_COLUMNS].itertuples(
            index=False, name=None
        ),
        start=2,  # 첫 번째 행은 Excel 헤더라고 가정
    ):
        record = dict(zip(REQUIRED_COLUMNS, values))

        # 관리번호를 제외한 7개 컬럼 비교
        key = tuple(
            record[col] for col in CONTENT_COLUMNS
        )

        source = {
            "source_id": record["관리번호"],
            "source_row": row_number,
        }

        if key not in groups:
            groups[key] = {
                "record": record,
                "sources": [],
            }

        groups[key]["sources"].append(source)

    documents = []

    for idx, group in enumerate(groups.values(), start=1):
        record = group["record"]
        sources = group["sources"]

        work_step = record["작업 단계"]
        risk_factor = record["유해·위험요인"]

        doc = {
            "document_id": f"DOC-{idx:05d}",

            # A안: 작업 단계만
            "search_text_work": (
                f"작업 단계: {work_step}"
            ),

            # B안: 작업 단계 + 위험요인
            "search_text_work_risk": (
                f"작업 단계: {work_step}\n"
                f"유해·위험요인: {risk_factor}"
            ),

            # 검색 결과에 반환할 전체 정보
            "metadata": {
                "work_step": work_step,
                "risk_factor": risk_factor,
                "accident_type": record["사고 유형"],
                "current_measure": record["현재 안전조치"],
                "additional_measure": record["추가 위험감소 대책"],
                "risk_level": record["위험등급"],
                "risk_assessment_detail": record["위험성 산정내역"],
                "source_type": "company_risk_assessment",
            },

            # 원본 연결 정보
            "source_ids": [
                source["source_id"] for source in sources
            ],
            "source_records": sources,
            "source_count": len(sources),
        }

        documents.append(doc)

    return documents


def validate_documents(df, documents):
    """변환 결과의 기본 무결성을 검증합니다."""

    # 원본 행 수가 모두 보존되었는지
    source_count = sum(
        doc["source_count"] for doc in documents
    )

    assert source_count == len(df), (
        "원본 기록 수와 연결된 기록 수가 다릅니다."
    )

    # 문서 ID 중복 여부
    doc_ids = [d["document_id"] for d in documents]

    assert len(doc_ids) == len(set(doc_ids)), (
        "문서 ID가 중복되었습니다."
    )

    # 각 원본 행이 정확히 한 번 연결됐는지 확인
    source_rows = [
        source["source_row"]
        for doc in documents
        for source in doc["source_records"]
    ]

    expected_rows = list(range(2, len(df) + 2))

    assert sorted(source_rows) == expected_rows, (
        "원본 행 연결에 누락 또는 중복이 있습니다."
    )

    # 핵심 검색 텍스트가 비어 있지 않은지 확인
    for doc in documents:
        assert doc["search_text_work"].strip()
        assert doc["search_text_work_risk"].strip()

    print("[검증 통과] 데이터 무결성 확인 완료")


def save_jsonl(documents, output_path):
    """한 줄에 한 개의 JSON 객체를 저장합니다."""
    output_path.parent.mkdir(
        parents=True, exist_ok=True
    )

    with output_path.open(
        "w", encoding="utf-8"
    ) as f:
        for doc in documents:
            f.write(
                json.dumps(doc, ensure_ascii=False) + "\n"
            )


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="기업 원본 Excel 파일 경로",
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "data/processed/risk_documents.jsonl",
    )

    args = parser.parse_args()

    print("검색용 문서 생성 시작")

    df = load_data(args.input)
    documents = build_documents(df)

    validate_documents(df, documents)
    save_jsonl(documents, args.output)

    duplicate_count = len(df) - len(documents)

    print("-" * 40)
    print(f"원본 기록 수: {len(df):,}")
    print(f"검색 문서 수: {len(documents):,}")
    print(f"통합된 중복 행 수: {duplicate_count:,}")
    print(f"출력 파일: {args.output}")
    print("-" * 40)


if __name__ == "__main__":
    main()
