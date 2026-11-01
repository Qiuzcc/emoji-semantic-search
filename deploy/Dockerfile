FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    ENCODER_BACKEND=onnx \
    HF_HUB_OFFLINE=1

COPY requirements-onnx.txt .
RUN pip install --no-cache-dir -r requirements-onnx.txt

COPY app ./app
COPY scripts ./scripts
COPY data/processed/emojis.json data/processed/vocab.json data/processed/index_meta.json ./data/processed/
COPY models/gte-base-zh-int8 ./models/gte-base-zh-int8
COPY deploy/entrypoint.sh /app/entrypoint.sh

RUN chmod +x /app/entrypoint.sh

EXPOSE 8000

CMD ["/app/entrypoint.sh"]
