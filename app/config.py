import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_PATH = ROOT / "data" / "processed" / "emojis.json"
VOCAB_PATH = ROOT / "data" / "processed" / "vocab.json"
INDEX_META_PATH = ROOT / "data" / "processed" / "index_meta.json"

QDRANT_PATH = Path(os.getenv("QDRANT_PATH", str(ROOT / "qdrant_storage")))
COLLECTION = os.getenv("COLLECTION_NAME", "emoji")

BAIDU_TONGJI_ID = os.getenv("BAIDU_TONGJI_ID", "").strip()

DENSE_MODEL = os.getenv("DENSE_MODEL", "thenlper/gte-base-zh")
ONNX_MODEL_DIR = Path(
    os.getenv("ONNX_MODEL_DIR", str(ROOT / "models" / "gte-base-zh-int8"))
)
DENSE_VECTOR_NAME = "dense"
SPARSE_VECTOR_NAME = "sparse"

BM25_K1 = 1.5
BM25_B = 0.75

DEFAULT_LIMIT = 20
CANDIDATE_K = 50
RRF_K = 8
DENSE_WEIGHT = 1.0
SPARSE_WEIGHT = 1.0
