#!/usr/bin/env python3
"""Evaluate retrieval quality with a small hand-written query set."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qdrant_client import QdrantClient  # noqa: E402

from app.config import (  # noqa: E402
    COLLECTION,
    DENSE_MODEL,
    QDRANT_PATH,
    VOCAB_PATH,
)
from app.encoder import load_encoder  # noqa: E402
from app.retrieval import EmojiSearch  # noqa: E402

QUERIES = [
    ("开心", ["笑", "开心", "高兴", "庆祝"]),
    ("难过", ["哭", "难过", "伤心", "失望"]),
    ("确认", ["对勾", "确认", "勾选", "完成"]),
    ("报错", ["错误", "警告", "叉", "禁止"]),
    ("删除", ["删除", "垃圾桶", "叉"]),
    ("搜索", ["放大镜", "搜索"]),
    ("钱", ["钱", "钞票", "美元", "日元", "发财"]),
    ("睡觉", ["睡", "床", "zzz"]),
    ("咖啡", ["咖啡"]),
    ("跑步", ["跑", "马拉松"]),
    ("庆祝", ["庆祝", "礼花", "彩带", "派对"]),
    ("警告", ["警告", "警示", "警报"]),
    ("爱心", ["心", "爱"]),
    ("星星", ["星", "闪"]),
    ("中国", ["中国", "旗"]),
    ("失败", ["叉", "失败", "难过", "心碎"]),
    ("加载中", ["沙漏", "加载", "等待"]),
    ("点赞", ["赞", "拇指"]),
    ("火", ["火"]),
    ("时间", ["钟", "表", "时间"]),
]


def matches(payload: dict, keywords: list[str]) -> bool:
    text = f"{payload.get('label', '')} {payload.get('description', '')}"
    return any(keyword in text for keyword in keywords)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--model", default=DENSE_MODEL)
    parser.add_argument("--backend", default=None, help="torch or onnx")
    parser.add_argument("--collection", default=COLLECTION)
    args = parser.parse_args()

    vocab = json.loads(VOCAB_PATH.read_text(encoding="utf-8"))
    encoder = load_encoder(args.model, backend=args.backend)
    client = QdrantClient(path=str(QDRANT_PATH))
    search = EmojiSearch(client, encoder, vocab, args.collection)

    hits = 0
    for query, keywords in QUERIES:
        results = search.search(query, limit=args.limit)
        top = results[0]["payload"]["label"] if results else "-"
        ok = any(matches(result["payload"], keywords) for result in results)
        hits += ok
        labels = [
            f"{result['payload']['emoji']}{result['payload']['label']}"
            for result in results
        ]
        print(f"[{'OK' if ok else 'MISS'}] {query} -> {', '.join(labels)}")
        if not ok:
            print(f"       top1={top}, expected~{keywords}")

    print(f"hit@{args.limit}: {hits}/{len(QUERIES)}")
    client.close()


if __name__ == "__main__":
    main()
