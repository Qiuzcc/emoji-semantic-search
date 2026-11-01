from qdrant_client import models

from app.config import (
    CANDIDATE_K,
    DEFAULT_LIMIT,
    DENSE_VECTOR_NAME,
    RRF_K,
    SPARSE_VECTOR_NAME,
)
from app.text import tokenize


def rrf_fuse(ranked_lists, weights, k=RRF_K, limit=DEFAULT_LIMIT):
    scores: dict[int, float] = {}
    payloads: dict[int, dict] = {}
    for hits, weight in zip(ranked_lists, weights):
        for rank, hit in enumerate(hits, start=1):
            scores[hit.id] = scores.get(hit.id, 0.0) + weight / (k + rank)
            payloads[hit.id] = hit.payload

    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)[:limit]
    return [
        {"id": point_id, "score": score, "payload": payloads[point_id]}
        for point_id, score in ranked
    ]


class EmojiSearch:
    def __init__(
        self,
        client,
        encoder,
        vocab: dict,
        collection: str,
        dense_weight: float = 1.0,
        sparse_weight: float = 1.0,
        rrf_k: int = RRF_K,
    ):
        self.client = client
        self.encoder = encoder
        self.token_to_index = vocab["token_to_index"]
        self.collection = collection
        self.dense_weight = dense_weight
        self.sparse_weight = sparse_weight
        self.rrf_k = rrf_k

    def _dense_hits(self, query: str, limit: int):
        vector = self.encoder.encode_query(query)
        return self.client.query_points(
            collection_name=self.collection,
            query=vector.tolist(),
            using=DENSE_VECTOR_NAME,
            limit=limit,
            with_payload=True,
        ).points

    def _query_sparse(self, query: str):
        indices, values = [], []
        for token in dict.fromkeys(tokenize(query)):
            index = self.token_to_index.get(token)
            if index is not None:
                indices.append(index)
                values.append(1.0)

        order = sorted(range(len(indices)), key=indices.__getitem__)
        return [indices[i] for i in order], [values[i] for i in order]

    def _sparse_hits(self, query: str, limit: int):
        indices, values = self._query_sparse(query)
        if not indices:
            return []
        return self.client.query_points(
            collection_name=self.collection,
            query=models.SparseVector(indices=indices, values=values),
            using=SPARSE_VECTOR_NAME,
            limit=limit,
            with_payload=True,
        ).points

    def search(
        self, query: str, limit: int = DEFAULT_LIMIT, candidate_k: int = CANDIDATE_K
    ):
        dense_hits = self._dense_hits(query, candidate_k)
        sparse_hits = self._sparse_hits(query, candidate_k)
        return rrf_fuse(
            [dense_hits, sparse_hits],
            [self.dense_weight, self.sparse_weight],
            k=self.rrf_k,
            limit=limit,
        )
