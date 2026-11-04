
"""
BM25 기반 위험성평가 사례 검색

A: 작업 단계만 검색
B: 작업 단계 + 위험요인 검색
"""

import argparse
import json
import re
from pathlib import Path

from rank_bm25 import BM25Okapi


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_DATA_PATH = (
    PROJECT_ROOT / "data/processed/risk_documents.jsonl"
)

SEARCH_FIELDS = {
    "A": "search_text_work",
    "B": "search_text_work_risk",
}


def load_documents(path: Path):
    """검색용 JSONL 파일을 읽습니다."""
    documents = []

    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                documents.append(json.loads(line))

    if not documents:
        raise ValueError("검색 문서가 비어 있습니다.")

    return documents


def tokenize(text: str):
    """
    기초 토큰화:
    한글, 영문, 숫자를 추출하고 영문은 소문자로 변환합니다.
    """
    return re.findall(
        r"[가-힣]+|[a-zA-Z]+|[0-9]+",
        str(text).lower()
    )


class BM25Retriever:
    def __init__(self, documents, mode="A"):
        if mode not in SEARCH_FIELDS:
            raise ValueError("mode는 A 또는 B여야 합니다.")

        self.documents = documents
        self.mode = mode
        self.search_field = SEARCH_FIELDS[mode]

        # 검색 문서 토큰화
        self.tokenized_corpus = [
            tokenize(doc[self.search_field])
            for doc in documents
        ]

        if any(not tokens for tokens in self.tokenized_corpus):
            raise ValueError("토큰이 없는 검색 문서가 있습니다.")

        # BM25 인덱스 생성
        self.bm25 = BM25Okapi(self.tokenized_corpus)

    def search(self, query, top_k=5):
        """질의에 관련된 상위 K개 문서를 반환합니다."""
        if top_k < 1:
            raise ValueError("top_k는 1 이상이어야 합니다.")

        query_tokens = tokenize(query)

        if not query_tokens:
            return []

        scores = self.bm25.get_scores(query_tokens)

        ranked_indices = sorted(
            range(len(scores)),
            key=lambda idx: (-scores[idx], idx)
        )

        results = []

        for idx in ranked_indices:
            # 양수 점수가 있는 결과만 반환
            if scores[idx] <= 0:
                break

            doc = self.documents[idx]

            results.append({
                "document_id": doc["document_id"],
                "score": float(scores[idx]),
                "metadata": doc["metadata"],
                "source_ids": doc["source_ids"],
            })

            if len(results) >= top_k:
                break

        return results


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--data",
        type=Path,
        default=DEFAULT_DATA_PATH
    )

    parser.add_argument(
        "--mode",
        choices=["A", "B"],
        default="A"
    )

    parser.add_argument(
        "--query",
        type=str,
        required=True
    )

    parser.add_argument(
        "--top-k",
        type=int,
        default=5
    )

    args = parser.parse_args()

    documents = load_documents(args.data)

    retriever = BM25Retriever(
        documents=documents,
        mode=args.mode
    )

    results = retriever.search(
        query=args.query,
        top_k=args.top_k
    )

    print(f"검색 문서 수: {len(documents)}")
    print(f"검색 방식: BM25-{args.mode}")
    print(f"검색 결과 수: {len(results)}")

    for rank, result in enumerate(results, start=1):
        metadata = result["metadata"]

        print(f"\n[{rank}위]")
        print("점수:", round(result["score"], 4))
        print("문서 ID:", result["document_id"])
        print("작업 단계:", metadata["work_step"])
        print("위험요인:", metadata["risk_factor"])
        print("사고 유형:", metadata["accident_type"])
        print("현재 안전조치:", metadata["current_measure"])
        print("원본 관리번호:", result["source_ids"])


if __name__ == "__main__":
    main()
