#!/usr/bin/env python3
"""Benchmark the fp32 and INT8 ONNX encoders on CPU.

Measures `Session.run` latency only: tokenization is excluded, so the numbers
reflect inference cost. fp32 (`model.onnx`) is optional - the deploy image ships
only `model_int8.onnx`, in which case the INT8 rows are printed without a
speedup column.

Examples:
    python scripts/bench_onnx.py
    python scripts/bench_onnx.py --threads 1,2 --max-length 16,32,128
    python scripts/bench_onnx.py --pad longest --runs 20
    docker compose exec api python scripts/bench_onnx.py --skip-fp32 --threads 2
"""

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import onnxruntime as ort  # noqa: E402
from transformers import AutoTokenizer  # noqa: E402

from app.config import DATA_PATH, ONNX_MODEL_DIR  # noqa: E402
from app.text import build_index_text  # noqa: E402

FP32_NAME = "model.onnx"
INT8_NAME = "model_int8.onnx"

QUERIES = ["开心", "删除", "加载中", "咖啡", "警告", "搜索", "点赞", "时间"]


def parse_values(value: str) -> list[int]:
    return [int(part) for part in value.split(",") if part.strip()]


def cpu_name() -> str:
    try:
        if sys.platform == "darwin":
            result = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True,
                text=True,
                check=True,
            )
            return result.stdout.strip()
        if sys.platform.startswith("linux"):
            for line in Path("/proc/cpuinfo").read_text().splitlines():
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except Exception:  # noqa: BLE001 - cosmetic only
        pass
    return platform.processor() or "unknown"


def size_mb(path: Path) -> str:
    return f"{path.name} {path.stat().st_size / 1024 / 1024:.1f} MB"


def make_feed(tokenizer, texts: list[str], max_length: int, pad: str) -> dict:
    encoded = tokenizer(
        texts,
        padding="max_length" if pad == "fixed" else "longest",
        truncation=True,
        max_length=max_length,
        return_tensors="np",
    )
    return {name: value.astype(np.int64) for name, value in encoded.items()}


def load_session(path: Path, threads: int) -> tuple:
    options = ort.SessionOptions()
    if threads:
        options.intra_op_num_threads = threads

    started = time.perf_counter()
    session = ort.InferenceSession(
        str(path), sess_options=options, providers=["CPUExecutionProvider"]
    )
    load_ms = (time.perf_counter() - started) * 1000
    return session, load_ms


def timed_runs(session, feed: dict, runs: int, warmup: int) -> tuple:
    names = {item.name for item in session.get_inputs()}
    inputs = {name: value for name, value in feed.items() if name in names}
    for _ in range(warmup):
        output = session.run(None, inputs)[0]

    latencies = []
    for _ in range(runs):
        started = time.perf_counter()
        output = session.run(None, inputs)[0]
        latencies.append((time.perf_counter() - started) * 1000)
    return output[:, 0, :], latencies


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    index = min(int(round(q / 100 * (len(ordered) - 1))), len(ordered) - 1)
    return ordered[index]


def cosine(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    def unit(vectors: np.ndarray) -> np.ndarray:
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.clip(norms, 1e-12, None)

    return (unit(first) * unit(second)).sum(axis=1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", default=str(ONNX_MODEL_DIR))
    parser.add_argument("--threads", default="0", help="intra-op threads, 0 = auto")
    parser.add_argument("--max-length", default="128")
    parser.add_argument(
        "--pad",
        default="fixed",
        choices=["fixed", "longest"],
        help="fixed pads every batch to --max-length, longest pads per batch",
    )
    parser.add_argument("--runs", type=int, default=15)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--doc-runs", type=int, default=3)
    parser.add_argument("--doc-batch", type=int, default=64)
    parser.add_argument("--query-batch", type=int, default=8)
    parser.add_argument("--docs", type=int, default=64, help="documents to sample")
    parser.add_argument("--skip-fp32", action="store_true")
    parser.add_argument("--json", default=None, help="write raw results to this path")
    args = parser.parse_args()

    model_dir = Path(args.model_dir)
    fp32_path = model_dir / FP32_NAME
    int8_path = model_dir / INT8_NAME
    use_fp32 = fp32_path.exists() and not args.skip_fp32
    if not int8_path.exists():
        raise SystemExit(f"missing INT8 model: {int8_path}")

    tokenizer = AutoTokenizer.from_pretrained(str(model_dir))
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    documents = [build_index_text(item) for item in data["emojis"][: max(1, args.docs)]]
    queries = QUERIES[: args.query_batch]

    feeds = [("query b=1", queries[:1], args.runs)]
    if len(queries) > 1:
        feeds.append((f"query b={len(queries)}", queries, args.runs))
    feeds.append(
        (
            f"docs b={min(args.doc_batch, len(documents))}",
            documents[: args.doc_batch],
            args.doc_runs,
        )
    )

    print(
        f"onnxruntime {ort.__version__} | cpu: {cpu_name()} "
        f"({platform.machine()}, {os.cpu_count()} cores)"
    )
    print(f"model dir: {model_dir}")
    sizes = [size_mb(int8_path)]
    if use_fp32:
        sizes.insert(0, size_mb(fp32_path))
    print(f"models: {' | '.join(sizes)}")
    if not use_fp32 and fp32_path.exists():
        print("fp32 model skipped via --skip-fp32")
    elif not use_fp32:
        print(f"fp32 model not found ({fp32_path}), INT8 measurements only")

    results = []
    for threads in parse_values(args.threads):
        sessions = {}
        loads = {}
        if use_fp32:
            sessions["fp32"], loads["fp32"] = load_session(fp32_path, threads)
        sessions["int8"], loads["int8"] = load_session(int8_path, threads)

        for max_length in parse_values(args.max_length):
            group = f"threads={threads or 'auto'} max_length={max_length} pad={args.pad}"
            loads_text = "  ".join(
                f"{name}={value:.0f}ms" for name, value in loads.items()
            )
            print(f"\n[{group}]  load: {loads_text}")
            header = (
                f"{'case':<13}{'model':<7}{'mean ms':>9}{'p50 ms':>9}"
                f"{'p95 ms':>9}{'speedup':>9}{'cos mean/min':>15}"
            )
            print(header)
            print("-" * len(header))

            for case, texts, runs in feeds:
                feed = make_feed(tokenizer, texts, max_length, args.pad)
                baseline = None
                case_rows = {}
                for label in ("fp32", "int8"):
                    if label not in sessions:
                        continue
                    vectors, latencies = timed_runs(
                        sessions[label], feed, runs, args.warmup
                    )
                    mean = statistics.mean(latencies)
                    if label == "fp32":
                        baseline = mean
                    case_rows[label] = (vectors, latencies, mean)

                reference = case_rows["fp32"][0] if "fp32" in case_rows else None
                for label, (vectors, latencies, mean) in case_rows.items():
                    if reference is not None and label != "fp32":
                        scores = cosine(reference, vectors)
                        cos_text = f"{scores.mean():.4f}/{scores.min():.4f}"
                    else:
                        cos_text = "-"
                    speedup = baseline / mean if baseline else None
                    print(
                        f"{case:<13}{label:<7}{mean:>9.1f}"
                        f"{statistics.median(latencies):>9.1f}"
                        f"{percentile(latencies, 95):>9.1f}"
                        f"{(f'{speedup:.2f}x' if speedup else '-'):>9}"
                        f"{cos_text:>15}"
                    )
                    results.append(
                        {
                            "threads": threads,
                            "max_length": max_length,
                            "pad": args.pad,
                            "case": case,
                            "model": label,
                            "load_ms": round(loads[label], 1),
                            "mean_ms": round(mean, 2),
                            "p50_ms": round(statistics.median(latencies), 2),
                            "p95_ms": round(percentile(latencies, 95), 2),
                            "speedup": round(speedup, 3) if speedup else None,
                            "cos": cos_text,
                        }
                    )

    if args.json:
        payload = {
            "env": {
                "onnxruntime": ort.__version__,
                "providers": ort.get_available_providers(),
                "cpu": cpu_name(),
                "arch": platform.machine(),
            },
            "results": results,
        }
        Path(args.json).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"\nwrote {args.json}")


if __name__ == "__main__":
    main()
