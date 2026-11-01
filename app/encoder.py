import os

from app.config import DENSE_MODEL, ONNX_MODEL_DIR


def load_encoder(model_name: str | None = None, backend: str | None = None):
    backend = backend or os.getenv("ENCODER_BACKEND", "torch")
    if backend == "onnx":
        from app.onnx_encoder import OnnxEncoder

        return OnnxEncoder(str(ONNX_MODEL_DIR))

    from app.dense_encoder import DenseEncoder

    return DenseEncoder(model_name or DENSE_MODEL)
