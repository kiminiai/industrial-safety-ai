"""E5 검색 결과를 문서별 출처와 작업 맥락을 보존한 근거 묶음으로 변환."""

import argparse
import json
import math
from pathlib import Path


def clean(value):
    if value is None:
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value or value.lower() in {"nan", "none", "null", "미기재"}:
            return None
    return value


def load_documents(path):
    documents = {}

    with path.open(encoding="utf-8") as f:
        for line in f:
            doc = json.loads(line)
            document_id = doc["document_id"]

            if document_id in documents:
                raise ValueError(f"중복 문서 ID: {document_id}")

            documents[document_id] = doc

    return documents


def build_bundle(search_result, documents):
    output = []

    for candidate in search_result["candidates"]:
        references = []
        current_candidates = []
        additional_candidates = []

        for support in candidate["supporting_documents"]:
            doc_id = support["document_id"]

            if doc_id not in documents:
                raise ValueError(f"원본 문서 없음: {doc_id}")

            original = documents[doc_id]
            metadata = original.get("metadata") or {}

            work_step = clean(metadata.get("work_step"))
            current = clean(metadata.get("current_measure"))
            additional = clean(metadata.get("additional_measure"))

            source_ids = support.get("source_ids") or []

            reference = {
                "document_id": doc_id,
                "source_ids": source_ids,
                "rank": support.get("rank"),
                "retrieval_score": support.get("score"),
                "work_step": work_step,
                "risk_factor": clean(metadata.get("risk_factor")),
                "current_measure": current,
                "additional_measure": additional,
                "applicability_status": "not_reviewed",
            }

            references.append(reference)

            if current:
                current_candidates.append({
                    "text": current,
                    "document_id": doc_id,
                    "source_ids": source_ids,
                    "work_step": work_step,
                })

            if additional:
                additional_candidates.append({
                    "text": additional,
                    "document_id": doc_id,
                    "source_ids": source_ids,
                    "work_step": work_step,
                    "applicability_status": "not_reviewed",
                })

        output.append({
            "risk_factor": candidate["risk_factor"],
            "representative_document_id": candidate[
                "representative_document_id"
            ],
            "reference_documents": references,
            "current_measure_candidates": current_candidates,
            "additional_measure_candidates": additional_candidates,
            "current_measure_evidence_status": (
                "available" if current_candidates else "not_found_in_pool"
            ),
            "additional_measure_evidence_status": (
                "available" if additional_candidates else "not_found_in_pool"
            ),
            "draft": {
                "current_measure": None,
                "additional_measure": None,
                "llm_suggestion": None,
            },
            "review_status": "pending",
            "human_review_required": True,
            "approved": False,
        })

    return {
        "query": search_result["query"],
        "retrieval_method": search_result.get("method"),
        "retrieved_documents": search_result.get("retrieved_documents"),
        "candidates": output,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--search", type=Path, required=True)
    parser.add_argument("--documents", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    if args.output.exists():
        raise FileExistsError(f"기존 결과 보호: {args.output}")

    search = json.loads(args.search.read_text(encoding="utf-8"))
    documents = load_documents(args.documents)

    result = build_bundle(search, documents)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )

    print("저장:", args.output)
    print("위험요인 후보:", len(result["candidates"]))

    for i, c in enumerate(result["candidates"], 1):
        print(
            f"후보 {i}: "
            f"출처 {len(c['reference_documents'])}건, "
            f"기존 조치 {len(c['current_measure_candidates'])}건, "
            f"추가 대책 {len(c['additional_measure_candidates'])}건"
        )


if __name__ == "__main__":
    main()
