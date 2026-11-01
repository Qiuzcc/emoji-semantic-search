import json
import math
from collections import Counter

from qdrant_client import QdrantClient, models

from app.config import (
    BM25_B,
    BM25_K1,
    COLLECTION,
    DENSE_VECTOR_NAME,
    SPARSE_VECTOR_NAME,
    VOCAB_PATH,
)
from app.text import build_index_text, tokenize


def compute_bm25_stats(tokenized_docs: list[list[str]]):
    doc_freq = Counter()
    for tokens in tokenized_docs:
        doc_freq.update(set(tokens))

    vocab = {token: index for index, token in enumerate(sorted(doc_freq))}
    doc_count = len(tokenized_docs)
    avgdl = sum(len(tokens) for tokens in tokenized_docs) / max(doc_count, 1)
    idf = {
        token: math.log(1 + (doc_count - df + 0.5) / (df + 0.5))
        for token, df in doc_freq.items()
    }
    return vocab, idf, avgdl


def bm25_document_vector(tokens, vocab, idf, avgdl, k1=BM25_K1, b=BM25_B):
    counts = Counter(tokens)
    length = len(tokens)
    norm = k1 * (1 - b + b * length / avgdl)

    indices, values = [], []
    for token, tf in counts.items():
        weight = idf[token] * tf * (k1 + 1) / (tf + norm)
        if weight > 0:
            indices.append(vocab[token])
            values.append(weight)

    order = sorted(range(len(indices)), key=indices.__getitem__)
    return [indices[i] for i in order], [values[i] for i in order]


def payload_for(emoji: dict) -> dict:
    return {
        "hexcode": emoji["hexcode"],
        "emoji": emoji["emoji"],
        "label": emoji["label"],
        "tags": emoji["tags"],
        "description": emoji.get("description", ""),
        "group": emoji.get("group"),
        "group_name": emoji.get("group_name"),
        "emoticon": emoji.get("emoticon"),
        "variants": emoji.get("variants", []),
    }


def build_index(
    client: QdrantClient,
    encoder,
    emojis: list[dict],
    collection: str = COLLECTION,
    upsert_batch: int = 128,
    encode_batch: int = 64,
) -> dict:
    texts = [build_index_text(emoji) for emoji in emojis]
    tokenized_docs = [tokenize(text) for text in texts]
    vocab, idf, avgdl = compute_bm25_stats(tokenized_docs)
    dense_vectors = encoder.encode_documents(texts, batch_size=encode_batch)

    if client.collection_exists(collection):
        client.delete_collection(collection)
    client.create_collection(
        collection_name=collection,
        vectors_config={
            DENSE_VECTOR_NAME: models.VectorParams(
                size=encoder.dim, distance=models.Distance.COSINE
            )
        },
        sparse_vectors_config={
            SPARSE_VECTOR_NAME: models.SparseVectorParams()},
    )

    points = []
    for index, emoji in enumerate(emojis):
        indices, values = bm25_document_vector(
            tokenized_docs[index], vocab, idf, avgdl
        )
        points.append(
            models.PointStruct(
                id=index + 1,
                vector={
                    DENSE_VECTOR_NAME: dense_vectors[index].tolist(),
                    SPARSE_VECTOR_NAME: models.SparseVector(
                        indices=indices, values=values
                    ),
                },
                payload=payload_for(emoji),
            )
        )
        if len(points) >= upsert_batch:
            client.upsert(collection, points=points, wait=True)
            points = []
    if points:
        client.upsert(collection, points=points, wait=True)

    vocab_data = {
        "token_to_index": vocab,
        "k1": BM25_K1,
        "b": BM25_B,
        "avgdl": avgdl,
        "doc_count": len(emojis),
    }
    VOCAB_PATH.parent.mkdir(parents=True, exist_ok=True)
    VOCAB_PATH.write_text(
        json.dumps(vocab_data, ensure_ascii=False), encoding="utf-8"
    )

    return {
        "collection": collection,
        "doc_count": len(emojis),
        "dense_dim": encoder.dim,
        "vocab_size": len(vocab),
        "bm25_k1": BM25_K1,
        "bm25_b": BM25_B,
        "avgdl": round(avgdl, 3),
        "emojis_with_description": sum(
            1 for emoji in emojis if emoji.get("description")
        ),
    }
