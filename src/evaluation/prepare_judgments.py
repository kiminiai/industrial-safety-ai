
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT / "src" / "retrieval"))

from bm25_search import BM25Retriever, load_documents


def main():
    data_path = ROOT / "data/processed/risk_documents.jsonl"
    query_path = ROOT / "data/evaluation/queries.csv"
    output_path = ROOT / "data/evaluation/judgments.csv"

    documents = load_documents(data_path)

    retriever_a = BM25Retriever(documents, mode="A")
    retriever_b = BM25Retriever(documents, mode="B")

    with query_path.open(
        encoding="utf-8-sig", newline=""
    ) as f:
        queries = list(csv.DictReader(f))

    if not queries:
        raise ValueError("평가 질의가 없습니다.")

    doc_lookup = {
        doc["document_id"]: doc
        for doc in documents
    }

    rows = []

    for item in queries:
        query_id = item["query_id"]
        query = item["query"].strip()

        if not query:
            raise ValueError(
                f"{query_id}: 질의가 비어 있습니다."
            )

        results_a = retriever_a.search(query, top_k=5)
        results_b = retriever_b.search(query, top_k=5)

        # A/B 검색 결과를 합치고 중복 제거
        candidate_ids = sorted(
            set(
                r["document_id"]
                for r in results_a + results_b
            )
        )

        for doc_id in candidate_ids:
            doc = doc_lookup[doc_id]
            meta = doc["metadata"]

            rows.append({
                "query_id": query_id,
                "query": query,
                "document_id": doc_id,
                "work_step": meta["work_step"],
                "risk_factor": meta["risk_factor"],
                "accident_type": meta["accident_type"],
                "current_measure": meta["current_measure"],
                "relevance": "",
                "notes": "",
            })

    if not rows:
        raise ValueError("평가 후보가 생성되지 않았습니다.")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:
        writer = csv.DictWriter(
            f, fieldnames=rows[0].keys()
        )
        writer.writeheader()
        writer.writerows(rows)

    print("평가 후보 생성 완료")
    print("평가 질의 수:", len(queries))
    print("평가 대상 질의-문서 쌍:", len(rows))
    print("저장 경로:", output_path)


if __name__ == "__main__":
    main()
