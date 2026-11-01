#!/usr/bin/env python3
"""Build the Qdrant index from processed emoji data."""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qdrant_client import QdrantClient  # noqa: E402

from app.config import (  # noqa: E402
    COLLECTION,
    DATA_PATH,
    DENSE_MODEL,
    INDEX_META_PATH,
    QDRANT_PATH,
)
from app.encoder import load_encoder  # noqa: E402
from app.indexer import build_index  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--collection", default=COLLECTION)
    parser.add_argument("--model", default=DENSE_MODEL)
    parser.add_argument("--backend", default=None, help="torch or onnx")
    parser.add_argument(
        "--if-empty",
        action="store_true",
        help="skip when the collection already contains all emoji",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=int(os.getenv("BUILD_BATCH_SIZE", "64")),
        help="encoder batch size, lower uses less memory",
    )
    args = parser.parse_args()

    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    emojis = data["emojis"]
    if args.limit:
        emojis = emojis[: args.limit]

    qdrant_url = os.getenv("QDRANT_URL")
    client = QdrantClient(url=qdrant_url) if qdrant_url else QdrantClient(
        path=str(QDRANT_PATH))
    if args.if_empty and client.collection_exists(args.collection):
        count = client.count(args.collection).count
        if count == len(emojis):
            print(
                f"collection '{args.collection}' already has {count} points, skipping")
            client.close()
            return
        if count > 0:
            # 上次建库可能中断（如内存不足），点数不完整时重建
            print(
                f"collection '{args.collection}' has {count} points but "
                f"{len(emojis)} emoji expected, rebuilding"
            )

    missing = sum(1 for emoji in emojis if not emoji.get("description"))
    print(
        f"building index for {len(emojis)} emoji ({missing} without description)")

    encoder = load_encoder(args.model, backend=args.backend)
    meta = build_index(
        client,
        encoder,
        emojis,
        collection=args.collection,
        encode_batch=args.batch_size,
    )
    client.close()

    meta["dense_model"] = args.model
    meta["encoder_backend"] = args.backend or os.getenv(
        "ENCODER_BACKEND", "torch")
    meta["built_at"] = datetime.now(timezone.utc).isoformat()
    INDEX_META_PATH.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(meta, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
