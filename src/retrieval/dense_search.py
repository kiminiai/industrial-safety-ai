
"""Dense Retrieval 기반 위험성평가 사례 검색."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer

from bm25_search import load_documents


ROOT = Path(__file__).resolve().parents[2]

DEFAULT_DATA = ROOT / "data/processed/risk_documents.jsonl"
DEFAULT_CACHE = ROOT / "data/processed/dense_cache"

MODEL_NAME = "intfloat/multilingual-e5-small"

SEARCH_FIELDS = {
    "A": "search_text_work",
    "B": "search_text_work_risk",
}


class DenseRetriever:
    def __init__(
        self,
        documents,
        mode="B",
        model_name=MODEL_NAME,
        cache_dir=DEFAULT_CACHE,
        batch_size=32,
    ):
        if mode not in SEARCH_FIELDS:
            raise ValueError("mode는 A 또는 B여야 합니다.")

        if not documents:
            raise ValueError("검색 문서가 비어 있습니다.")

        self.documents = documents
        self.mode = mode
        self.model_name = model_name

        # 임베딩 모델 로딩
        self.model = SentenceTransformer(model_name)

        # BM25-A/B와 동일한 검색 대상 필드
        search_field = SEARCH_FIELDS[mode]
        texts = [
            str(doc[search_field])
            for doc in documents
        ]

        # 문서·모델·검색방식 변경 시 캐시를 구분
        digest = hashlib.sha256()
        digest.update(model_name.encode("utf-8"))
        digest.update(mode.encode("utf-8"))

        for doc, value in zip(documents, texts):
            digest.update(
                json.dumps(
                    [doc["document_id"], value],
                    ensure_ascii=False,
                ).encode("utf-8")
            )

        cache_key = digest.hexdigest()[:20]
        cache_dir = Path(cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)

        self.cache_path = (
            cache_dir / f"dense_{mode}_{cache_key}.npy"
        )

        if self.cache_path.exists():
            # 기존 임베딩 재사용
            embeddings = np.load(
                self.cache_path,
                allow_pickle=False,
            )

            if embeddings.shape[0] != len(documents):
                raise ValueError(
                    "캐시와 검색 문서 수가 일치하지 않습니다."
                )

            print("[캐시 로드]", self.cache_path)

        else:
            # 최초 실행 시 2,501개 문서 임베딩 생성
            print(f"[임베딩 생성] {len(texts)}개 문서")

            passages = [
                "passage: " + text
                for text in texts
            ]

            embeddings = self.model.encode(
                passages,
                batch_size=batch_size,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=True,
            )

            np.save(self.cache_path, embeddings)
            print("[캐시 저장]", self.cache_path)

        self.embeddings = np.asarray(
            embeddings,
            dtype=np.float32,
        )

    def search(self, query, top_k=5):
        """문장 유사도 기준 상위 K개 검색."""

        if top_k < 1:
            raise ValueError("top_k는 1 이상이어야 합니다.")

        if not str(query).strip():
            return []

        # 사용자 입력을 벡터로 변환
        query_vector = self.model.encode(
            ["query: " + str(query).strip()],
            normalize_embeddings=True,
            convert_to_numpy=True,
        )[0]

        # 정규화된 벡터의 내적 = 코사인 유사도
        scores = self.embeddings @ np.asarray(
            query_vector,
            dtype=np.float32,
        )

        # 점수 내림차순, 동점은 기존 문서 순서
        ranked_indices = np.argsort(
            -scores,
            kind="stable",
        )[:top_k]

        results = []

        for idx in ranked_indices:
            doc = self.documents[int(idx)]

            results.append({
                "document_id": doc["document_id"],
                "score": float(scores[idx]),
                "metadata": doc["metadata"],
                "source_ids": doc["source_ids"],
            })

        return results


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--data",
        type=Path,
        default=DEFAULT_DATA,
    )
    parser.add_argument(
        "--mode",
        choices=["A", "B"],
        default="B",
    )
    parser.add_argument(
        "--query",
        required=True,
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=5,
    )

    args = parser.parse_args()

    documents = load_documents(args.data)

    retriever = DenseRetriever(
        documents=documents,
        mode=args.mode,
    )

    results = retriever.search(
        query=args.query,
        top_k=args.top_k,
    )

    print(f"\n검색 문서 수: {len(documents)}")
    print(f"검색 방식: Dense-{args.mode}")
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
