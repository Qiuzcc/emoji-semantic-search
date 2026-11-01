FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    ENCODER_BACKEND=onnx \
    HF_HUB_OFFLINE=1

# 国内构建可用 --build-arg PIP_INDEX_URL=... 指定 pip 镜像源
ARG PIP_INDEX_URL=
COPY requirements-onnx.txt .
RUN if [ -n "$PIP_INDEX_URL" ]; then \
    pip install --no-cache-dir -i "$PIP_INDEX_URL" -r requirements-onnx.txt; \
    else \
    pip install --no-cache-dir -r requirements-onnx.txt; \
    fi

COPY app ./app
COPY scripts ./scripts
COPY data/processed/emojis.json data/processed/vocab.json data/processed/index_meta.json ./data/processed/
COPY models/gte-base-zh-int8 ./models/gte-base-zh-int8

# 上游数据（Emojibase / Unicode CLDR）要求分发物保留版权与许可声明
COPY docs/DATA_SOURCES.md /app/DATA_SOURCES.md
COPY deploy/entrypoint.sh /app/entrypoint.sh

RUN chmod +x /app/entrypoint.sh

EXPOSE 8000

CMD ["/app/entrypoint.sh"]
