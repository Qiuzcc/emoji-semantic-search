#!/bin/sh
set -e

QDRANT_URL="${QDRANT_URL:-http://qdrant:6333}"

echo "waiting for qdrant at ${QDRANT_URL}..."
until python -c "import sys, urllib.request; urllib.request.urlopen('${QDRANT_URL}/healthz', timeout=2)" 2>/dev/null; do
  sleep 2
done

echo "ensuring index..."
python scripts/build_index.py --backend onnx --if-empty --batch-size "${BUILD_BATCH_SIZE:-16}"

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
