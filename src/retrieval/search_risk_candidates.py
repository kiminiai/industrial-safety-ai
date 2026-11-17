"""검색 문서 중복을 묶어 위험요인 후보를 반환합니다.

사용 예시 (프로젝트 루트):
    python src/retrieval/search_risk_candidates.py \
        --method bm25-b --query "창고에서 수레로 물건 이동" --pool-k 20 --top-k 5

주의: 문장 일치 기반 중복 제거이며, 관련성·현장 안전 적합성 보증이 아닙니다.
"""

import argparse
import json
import re
from pathlib import Path

from bm25_search import BM25Retriever, load_documents

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA = PROJECT_ROOT / "data/processed/risk_documents.jsonl"


def normalize_risk(text):
    """공백 차이만 무시합니다. 의미가 다른 문장은 합치지 않습니다."""
    return re.sub(r"\s+", " ", str(text or "")).strip()


def aggregate_candidates(results, top_k=5):
    """검색 순위를 유지하며 위험요인 원문이 같은 문서를 묶습니다.

    원본 근거와 상충하는 안전조치가 섞이지 않도록, metadata는 1등 문서의
    값을 그대로 사용하고 나머지 문서는 supporting_documents로 구분합니다.
    """
    if top_k < 1:
        raise ValueError("top_k는 1 이상이어야 합니다.")

    groups = {}
    for rank, result in enumerate(results, start=1):
        risk = normalize_risk(result["metadata"].get("risk_factor"))
        # 비어 있는 위험요인을 하나의 후보로 통합하지 않습니다.
        key = risk if risk else f"__missing__:{result['document_id']}"
        if key not in groups:
            groups[key] = {
                "risk_factor": result["metadata"].get("risk_factor"),
                "representative_document_id": result["document_id"],
                "score": result["score"],
                "metadata": result["metadata"],
                "source_ids": [],
                "supporting_documents": [],
                "first_rank": rank,
            }
        candidate = groups[key]
        candidate["supporting_documents"].append({
            "document_id": result["document_id"],
            "rank": rank,
            "score": result["score"],
            "source_ids": result.get("source_ids", []),
            # 다른 문서의 안전조치는 대표 metadata와 섞지 않습니다.
            "current_measure": result["metadata"].get("current_measure"),
            "additional_measure": result["metadata"].get("additional_measure"),
        })
        for sid in result.get("source_ids", []):
            if sid not in candidate["source_ids"]:
                candidate["source_ids"].append(sid)

    # Python dict 삽입 순서 = 검색된 결과에서 최초로 발견된 순서
    return list(groups.values())[:top_k]


def get_retriever(documents, method):
    if method in ("bm25-a", "bm25-b"):
        return BM25Retriever(documents, mode=method[-1].upper())
    if method == "dense-b":
        # BM25 평가만 할 때 sentence-transformers를 로드하지 않음
        from dense_search import DenseRetriever
        return DenseRetriever(documents, mode="B")
    raise ValueError(f"지원하지 않는 검색 방식: {method}")


def search_risk_candidates(retriever, query, pool_k=20, top_k=5):
    """검색 Top-pool_k를 받아 서로 다른 위험요인 Top-top_k를 반환합니다."""
    if pool_k < top_k or top_k < 1:
        raise ValueError("pool_k는 top_k 이상이어야 하며 모두 1 이상이어야 합니다.")
    results = retriever.search(query=query, top_k=pool_k)
    return {
        "query": query,
        "retrieved_documents": len(results),
        "unique_risks_in_pool": len({
            normalize_risk(r["metadata"].get("risk_factor")) or f"__missing__:{r['document_id']}"
            for r in results
        }),
        "candidates": aggregate_candidates(results, top_k=top_k),
    }


def main():
    parser = argparse.ArgumentParser(description="위험요인 중복 제거 및 후보 검색")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--method", choices=["bm25-a", "bm25-b", "dense-b"], default="bm25-b")
    parser.add_argument("--query", required=True)
    parser.add_argument("--pool-k", type=int, default=20)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    args = parser.parse_args()

    if args.pool_k < args.top_k or args.top_k < 1:
        parser.error("--pool-k는 --top-k 이상이어야 하며 모두 1 이상이어야 합니다.")

    documents = load_documents(args.data)
    retriever = get_retriever(documents, args.method)
    output = search_risk_candidates(retriever, args.query, args.pool_k, args.top_k)
    output["method"] = args.method
    output["pool_k"] = args.pool_k

    if args.json:
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return

    print(f"검색 방식: {args.method} / 검색 문서: {output['retrieved_documents']}건")
    print(f"검색 후보 풀의 고유 위험요인: {output['unique_risks_in_pool']}개")
    print(f"최종 추천 후보: {len(output['candidates'])}개")
    for i, candidate in enumerate(output["candidates"], start=1):
        print(f"\n[{i}번 후보] {candidate['risk_factor']}")
        print("대표 문서:", candidate["representative_document_id"])
        print("대표 검색 점수:", round(candidate["score"], 4))
        print("묶인 검색 문서 수:", len(candidate["supporting_documents"]))
        print("원본 관리번호:", candidate["source_ids"])
        print("대표 안전조치:", candidate["metadata"].get("current_measure"))


if __name__ == "__main__":
    main()
